"""Redacted local trace records with opt-in Langfuse export."""

from __future__ import annotations

from contextlib import contextmanager
import os


def langfuse_enabled(*, synthetic: bool) -> bool:
    enabled = os.getenv("ASSISTANT_LANGFUSE_ENABLED", "false").lower() == "true"
    synthetic_only = os.getenv("ASSISTANT_LANGFUSE_SYNTHETIC_ONLY", "true").lower() == "true"
    return enabled and (synthetic or not synthetic_only)


@contextmanager
def assistant_trace(run_id, *, synthetic: bool = False):
    """Export only redacted identifiers/metrics when explicitly enabled."""
    if not langfuse_enabled(synthetic=synthetic):
        yield None
        return
    from langfuse import Langfuse
    client = Langfuse()
    with client.start_as_current_observation(
        name="planning-assistant", as_type="agent",
        input={"run_id": str(run_id), "synthetic": synthetic},
        metadata={"personal_content_exported": False},
    ) as observation:
        yield observation
    client.flush()


__all__ = ["assistant_trace", "langfuse_enabled"]
