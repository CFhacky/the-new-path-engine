"""Report the installed continuity binding for an authorized clock mismatch."""

from functools import wraps
from inspect import signature


def with_continuity_binding_guidance(preview, scope, continuity):
    """Keep the existing preview signature and require its exact configured clock."""
    if not continuity or not isinstance(continuity.get("clock"), str):
        return preview
    arguments = signature(preview)
    clock = continuity["clock"]
    interval = continuity.get("checkpoint")

    @wraps(preview)
    def check(*args, **kwargs):
        bound = arguments.bind(*args, **kwargs).arguments
        if bound["scope"] == scope and bound["clock"] != clock:
            result = {"status": "binding_mismatch", "clock": clock, "writes": 0,
                      "reason": "Use the exact clock recorded for the authorized continuity model."}
            if interval is not None:
                result["checkpoint_interval"] = list(interval)
            return result
        return preview(*args, **kwargs)

    return check
