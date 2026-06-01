from __future__ import annotations

from .interface import ExecutorResult, ExternalAction


class GraphAPIAdapter:
    """Optional low-risk channel placeholder, not the core autonomy boundary."""

    provider = "graph_api"

    def execute(self, action: ExternalAction) -> ExecutorResult:
        raise NotImplementedError("graph api adapter is optional and not configured")
