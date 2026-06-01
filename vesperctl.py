#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys

from dispatcher.approval_gate import approve_job, find_job, list_pending_approvals, list_pending_reviews, reject_job, render_job_for_review


def _print_item(item, *, approval: bool) -> None:
    print(f"- {item.job_id}")
    print(f"  state: {item.status}")
    print(f"  title: {item.title}")
    print(f"  risk: {item.risk}")
    if item.next_action:
        print(f"  next: {item.next_action}")
    if item.reason:
        print(f"  reason: {item.reason}")
    print(f"  show:    python3 vesperctl.py show {item.job_id}")
    if approval:
        print(f"  approve: python3 vesperctl.py approve {item.job_id}")
        print(f"  reject:  python3 vesperctl.py reject {item.job_id} --reason '...'")


def cmd_approvals(args: argparse.Namespace) -> int:
    approvals = list_pending_approvals()
    reviews = list_pending_reviews()
    if args.json:
        payload = {
            "approvals": [item.__dict__ | {"path": str(item.path), "kind": "approval"} for item in approvals],
            "reviews": [item.__dict__ | {"path": str(item.path), "kind": "review"} for item in reviews],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if not approvals and not reviews:
        print("No jobs waiting for operator approval or manual review.")
        return 0
    if approvals:
        print(f"{len(approvals)} job(s) waiting for operator approval:\n")
        for item in approvals:
            _print_item(item, approval=True)
    else:
        print("No jobs waiting for operator approval.")
    if reviews:
        if approvals:
            print()
        print(f"{len(reviews)} job(s) waiting for manual review/repair:\n")
        for item in reviews:
            _print_item(item, approval=False)
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    path, job = find_job(args.job_id)
    print(render_job_for_review(job, path))
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    dst = approve_job(args.job_id, scope=args.scope, reason=args.reason, expires_at=args.expires_at)
    print(f"Approved and moved to pending: {dst}")
    return 0


def cmd_reject(args: argparse.Namespace) -> int:
    dst = reject_job(args.job_id, reason=args.reason)
    print(f"Rejected and moved to needs_review: {dst}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vesperctl", description="Vesper OS operator console for Instagram Studio")
    sub = parser.add_subparsers(dest="command", required=True)

    approvals = sub.add_parser("approvals", aliases=["inbox"], help="List jobs waiting for operator approval")
    approvals.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    approvals.set_defaults(func=cmd_approvals)

    show = sub.add_parser("show", help="Show one approval job in review format")
    show.add_argument("job_id")
    show.set_defaults(func=cmd_show)

    approve = sub.add_parser("approve", help="Sign approval for a job and return it to pending")
    approve.add_argument("job_id")
    approve.add_argument("--scope", default="one_job", help="Approval scope, default: one_job")
    approve.add_argument("--reason", default="operator approval", help="Human-readable approval reason")
    approve.add_argument("--expires-at", default=None, help="Optional ISO timestamp expiry")
    approve.set_defaults(func=cmd_approve)

    reject = sub.add_parser("reject", help="Reject a job and move it to needs_review")
    reject.add_argument("job_id")
    reject.add_argument("--reason", default="Operator rejected", help="Human-readable rejection reason")
    reject.set_defaults(func=cmd_reject)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"vesperctl error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
