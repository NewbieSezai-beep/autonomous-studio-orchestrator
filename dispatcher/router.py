from __future__ import annotations


def next_action(state: str, job: dict) -> str:
    if state == "incoming":
        return "move_to_pending"
    if state == "pending":
        return "run_manager_or_process"
    if state == "generated":
        return "run_safety_check"
    if state == "safety_check":
        return "run_caption_or_ready"
    if state == "ready":
        approval = job.get("approval", {})
        if job.get("requires_human_approval") and approval.get("status") != "approved_by_operator":
            return "await_approval"
        return "schedule_or_post"
    return "no_op"
