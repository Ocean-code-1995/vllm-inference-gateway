"""Structured gateway diagnostics shared by the API and terminal viewer."""

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger("inference_gateway.events")
FIELDS = frozenset(
    {
        "target",
        "model",
        "request_id",
        "route",
        "status",
        "outcome",
        "reason",
        "duration_ms",
        "first_text_ms",
        "output_tokens",
        "stream",
        "stack",
    }
)


def configure_events() -> None:
    """Install a plain JSON stream handler on the dedicated gateway logger.

    Returns:
        None after configuring a single independent handler.
    """
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler())
    logger.setLevel(logging.INFO)
    logger.propagate = False


def emit(event: str, level: int, **fields: object) -> None:
    """Write one allowlisted event without request bodies or exception messages.

    Args:
        event: Stable event name.
        level: Python logging severity.
        **fields: Safe scalar diagnostic values.
    Returns:
        None after submitting the record.
    """
    if logger.isEnabledFor(level):
        record = {
            "service": "inference_gateway",
            "time": datetime.now(timezone.utc).isoformat(),
            "level": logging.getLevelName(level),
            "event": event,
        }
        logger.log(
            level,
            json.dumps(
                {
                    **record,
                    **{
                        k: v
                        for k, v in fields.items()
                        if k in FIELDS and isinstance(v, (str, bool, int, float))
                    },
                },
                separators=(",", ":"),
            ),
        )
