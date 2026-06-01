from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .approval import requires_approval_for_public_action, verify_approval
from .config import KernelConfig
from .fingerprint import compute_fingerprint
from .locks import atomic_write_json, file_lock, move_atomic
from .logger import AuditLogger, now_iso
from .resource_guard import ResourceStatus, check_resources
from .router import next_action
from .state_machine import assert_transition
from .validators import validate_job


class DispatcherKernel:
    """MVP Dispatcher Kernel.

    This first version enforces safe filesystem movement, validation,
    fingerprinting, quarantine, resource-aware generation blocking, and audit logs.
    It intentionally does not call external agents or publish anything.
    """

    def __init__(self, config: KernelConfig | None = None):
        self.config = config or KernelConfig()
        self.audit = AuditLogger(self.config.audit_dir)

    def ensure_dirs(self) -> None:
        for state in self.config.queue_states:
            (self.config.queue_dir / state).mkdir(parents=True, exist_ok=True)
        self.config.audit_dir.mkdir(parents=True, exist_ok=True)
        self.config.runtime_dir.mkdir(parents=True, exist_ok=True)

    def tick(self) -> int:
        """Process a small batch of jobs. Returns number of handled jobs."""
        self.ensure_dirs()
        handled = 0
        for state in ("incoming", "retry", "pending"):
            for path in sorted((self.config.queue_dir / state).glob("*.json")):
                if handled >= self.config.tick_limit:
                    return handled
                self.handle_job_file(path, state)
                handled += 1
        return handled

    def handle_job_file(self, path: Path, state: str) -> None:
        with file_lock(path):
            try:
                job = self._read_json(path)
            except Exception as exc:
                self.audit.event("validation", path=str(path), ok=False, error=f"json_read_error:{exc}")
                self._move_raw(path, "quarantine", reason="json_read_error")
                return

            job_id = str(job.get("job_id") or job.get("id") or path.stem)
            validation = validate_job(job)
            self.audit.event(
                "validation",
                job_id=job_id,
                state=state,
                ok=validation.ok,
                quarantine=validation.quarantine,
                errors=validation.errors,
                warnings=validation.warnings,
            )

            if validation.quarantine:
                self._transition(path, job, state, "quarantine", "validation_quarantine")
                return
            if not validation.ok:
                self._transition(path, job, state, "needs_review", "validation_failed")
                return

            if state == "retry":
                if not self._retry_due(job):
                    atomic_write_json(path, job)
                    self.audit.event("agent_dispatch", job_id=job_id, state=state, action="retry_wait")
                    return
                self._transition(path, job, "retry", "pending", "retry_delay_elapsed")
                return

            fingerprint = compute_fingerprint(job)
            job.setdefault("dispatcher", {})["fingerprint"] = {"algo": "sha256", "value": fingerprint}
            self.audit.event("fingerprint", job_id=job_id, fingerprint=fingerprint)

            if self._fingerprint_exists_elsewhere(fingerprint, current_path=path):
                self.audit.event("duplicate_detected", job_id=job_id, fingerprint=fingerprint)
                self._transition(path, job, state, "archived", "duplicate_fingerprint")
                return

            action = next_action(state, job)
            job["dispatcher"]["next_action"] = action
            job["updated_at"] = now_iso()

            intended_action = job.get("intended_action") or (job.get("payload", {}).get("intended_action") if isinstance(job.get("payload"), dict) else None)
            if state == "incoming" and intended_action == "quarantine":
                self._transition(path, job, "incoming", "needs_review", "quarantine_intended_action")
                return

            if requires_approval_for_public_action(job, state=state, action=action):
                approval_check = verify_approval(job)
                self.audit.event(
                    "approval_signature_check",
                    job_id=job_id,
                    state=state,
                    action=action,
                    ok=approval_check.ok,
                    errors=approval_check.errors,
                    warnings=approval_check.warnings,
                )
                if not approval_check.ok:
                    if state == "pending":
                        self._transition(path, job, "pending", "needs_approval", "approval_required_or_invalid")
                    else:
                        atomic_write_json(path, job)
                    return

            if state == "incoming":
                self._transition(path, job, "incoming", "pending", "accepted_incoming")
                return

            if state == "pending" and self._is_generation_candidate(job):
                report = check_resources(self.config)
                job["dispatcher"]["resource_guard"] = {
                    "status": report.status.value,
                    "reason": report.reason,
                    "vram_free_mb": report.vram_free_mb,
                    "vram_used_mb": report.vram_used_mb,
                    "ram_available_mb": report.ram_available_mb,
                    "cpu_percent": report.cpu_percent,
                    "heavy_processes": report.heavy_processes,
                }
                self.audit.event("resource_guard", job_id=job_id, **job["dispatcher"]["resource_guard"])
                transient_block_reasons = {"ram_available_below_min", "vram_free_below_min"}
                if report.status == ResourceStatus.UNKNOWN:
                    self._transition(path, job, "pending", "needs_review", "resource_guard_unknown")
                    return
                if report.status == ResourceStatus.BLOCKED and report.reason not in transient_block_reasons:
                    self._transition(path, job, "pending", "needs_review", "resource_guard_blocked")
                    return
                if report.status in {ResourceStatus.THROTTLED, ResourceStatus.BLOCKED}:
                    atomic_write_json(path, job)
                    self.audit.event("agent_dispatch", job_id=job_id, action="defer_generation", reason=report.reason)
                    return

            atomic_write_json(path, job)
            self.audit.event("agent_dispatch", job_id=job_id, state=state, action=action)

    def _read_json(self, path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("job_json_not_object")
        return data

    def _transition(self, path: Path, job: dict[str, Any], src: str, dst: str, reason: str) -> None:
        job_id = job.get("job_id") or job.get("id") or path.stem
        try:
            assert_transition(src, dst)
        except Exception as exc:
            self.audit.event(
                "state_transition_failed",
                job_id=job_id,
                from_state=src,
                to_state=dst,
                reason=reason,
                error=str(exc),
            )
            fallback = "quarantine" if src != "quarantine" else "failed"
            job["status"] = fallback
            job["updated_at"] = now_iso()
            job.setdefault("dispatcher", {})["last_transition"] = {
                "from": src,
                "to": fallback,
                "reason": "state_transition_failed",
                "requested_to": dst,
                "requested_reason": reason,
                "error": str(exc),
                "by": "dispatcher",
            }
            atomic_write_json(path, job)
            dst_path = self.config.queue_dir / fallback / path.name
            move_atomic(path, dst_path)
            return

        job["status"] = dst
        job["updated_at"] = now_iso()
        job.setdefault("dispatcher", {})["last_transition"] = {"from": src, "to": dst, "reason": reason, "by": "dispatcher"}
        tmp_path = path
        atomic_write_json(tmp_path, job)
        dst_path = self.config.queue_dir / dst / path.name
        move_atomic(tmp_path, dst_path)
        self.audit.event("state_transition", job_id=job_id, from_state=src, to_state=dst, reason=reason)

    def _move_raw(self, path: Path, dst: str, reason: str) -> None:
        dst_path = self.config.queue_dir / dst / path.name
        move_atomic(path, dst_path)
        self.audit.event("quarantine", path=str(dst_path), reason=reason)

    def _fingerprint_exists_elsewhere(self, fingerprint: str, current_path: Path) -> bool:
        for state in ("pending", "retry", "processing", "generated", "ready", "posted", "archived", "quarantine"):
            for path in (self.config.queue_dir / state).glob("*.json"):
                if path.resolve() == current_path.resolve():
                    continue
                try:
                    other = self._read_json(path)
                except Exception:
                    continue
                existing = other.get("dispatcher", {}).get("fingerprint", {}).get("value")
                if existing == fingerprint:
                    return True
                try:
                    if compute_fingerprint(other) == fingerprint:
                        return True
                except Exception:
                    continue
        return False

    def _is_generation_candidate(self, job: dict[str, Any]) -> bool:
        action = job.get("dispatcher", {}).get("next_action") or next_action(str(job.get("status", "pending")), job)
        intended = job.get("intended_action") or job.get("payload", {}).get("intended_action") if isinstance(job.get("payload"), dict) else None
        return action in {"run_manager_or_process"} and intended in {"generate", "production", "production_candidate"}

    def _retry_due(self, job: dict[str, Any]) -> bool:
        retry = job.get("retry", {}) if isinstance(job.get("retry"), dict) else {}
        next_retry_at = retry.get("next_retry_at")
        if not next_retry_at:
            return True
        try:
            due_at = datetime.fromisoformat(str(next_retry_at))
        except ValueError:
            return True
        now = datetime.now(due_at.tzinfo) if due_at.tzinfo else datetime.now()
        return now >= due_at
