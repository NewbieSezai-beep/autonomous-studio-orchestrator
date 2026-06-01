from __future__ import annotations

from .interface import ExecutorAdapter, ExecutorResult, ExternalAction


class FakeExecutorAdapter(ExecutorAdapter):
    """Deterministic test/dry-run adapter. It never contacts Instagram."""

    provider = "fake"

    def __init__(self, *, fail: bool = False, incident: str | None = None):
        self.fail = fail
        self.incident = incident
        self.actions: list[ExternalAction] = []

    def execute(self, action: ExternalAction) -> ExecutorResult:
        self.actions.append(action)
        if self.incident:
            return ExecutorResult(False, action.action_type, self.provider, incident=self.incident, error=self.incident)
        if self.fail:
            return ExecutorResult(False, action.action_type, self.provider, error="fake_adapter_failure")
        external_id = f"dryrun:{action.action_type.value}:{action.job_id}"
        return ExecutorResult(True, action.action_type, self.provider, external_id=external_id)
