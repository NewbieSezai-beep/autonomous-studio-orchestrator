"""Executor package for external Instagram actions.

The product path is full autonomy. Export package is safe-mode/fallback only.
"""

from .interface import ExecutorAdapter, ExecutorResult, ExternalAction, ExternalActionType

__all__ = ["ExecutorAdapter", "ExecutorResult", "ExternalAction", "ExternalActionType"]
