from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from artist.adapter import GenerationResult, generate_from_raw_prompt
from artist.worker import process_pending_job
from caption.agent import process_generated_job
from dispatcher.config import QUEUE_DIR, KernelConfig
from dispatcher.kernel import DispatcherKernel
from dispatcher.logger import AuditLogger
from executor.fake_adapter import FakeExecutorAdapter
from executor.browser_fallback import BrowserFallbackAdapter
from executor.interface import ExecutorAdapter
from executor.worker import prepare_pending_dm_reply_job, process_ready_job


@dataclass(frozen=True)
class PipelineResult:
    kernel_handled: int
    artist_handled: int
    caption_handled: int
    executor_handled: int
    dry_run: bool = True


def run_pipeline_once(
    *,
    queue_dir: Path = QUEUE_DIR,
    limit: int = 3,
    generator: Callable[[str], GenerationResult] = generate_from_raw_prompt,
    executor_adapter: ExecutorAdapter | None = None,
    dry_run: bool = True,
) -> PipelineResult:
    audit = AuditLogger(queue_dir.parent / "logs" / "audit")
    kernel = DispatcherKernel(KernelConfig(base_dir=queue_dir.parent, queue_dir=queue_dir, audit_dir=queue_dir.parent / "logs" / "audit", runtime_dir=queue_dir.parent / "logs" / "runtime", tick_limit=limit))
    kernel_handled = kernel.tick()

    artist_handled = 0
    for path in sorted((queue_dir / "pending").glob("*.json")):
        if artist_handled >= limit:
            break
        if process_pending_job(path, queue_dir=queue_dir, generator=generator, audit=audit) is not None:
            artist_handled += 1

    caption_handled = 0
    for path in sorted((queue_dir / "generated").glob("*.json")):
        if caption_handled >= limit:
            break
        if process_generated_job(path, queue_dir=queue_dir, audit=audit) is not None:
            caption_handled += 1

    executor_handled = 0
    adapter = executor_adapter or FakeExecutorAdapter()
    for path in sorted((queue_dir / "pending").glob("*.json")):
        if executor_handled >= limit:
            break
        if prepare_pending_dm_reply_job(path, queue_dir=queue_dir, audit=audit) is not None:
            executor_handled += 1

    for path in sorted((queue_dir / "ready").glob("*.json")):
        if executor_handled >= limit:
            break
        if process_ready_job(path, queue_dir=queue_dir, adapter=adapter, audit=audit, dry_run=dry_run) is not None:
            executor_handled += 1

    return PipelineResult(kernel_handled, artist_handled, caption_handled, executor_handled, dry_run=dry_run)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run one bounded Kernel→Artist→Caption→Executor pipeline pass")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--live-executor", action="store_true", help="disable executor dry-run; requires explicit adapter wiring in code")
    parser.add_argument("--browser-dm", action="store_true", help="use browser fallback adapter for DM image sends")
    parser.add_argument("--headless", action="store_true", help="run browser DM executor without opening a visible window")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.once:
        parser.print_help()
        return 0
    adapter = BrowserFallbackAdapter(headless=args.headless) if args.browser_dm else None
    result = run_pipeline_once(limit=args.limit, dry_run=not args.live_executor, executor_adapter=adapter)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
