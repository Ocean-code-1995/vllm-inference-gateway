"""Human-readable terminal rendering of structured gateway events."""

import json

from .events import FIELDS


def render(line: str, color: bool) -> str:
    """Format a gateway record or pass a native diagnostic through.

    Args:
        line: A single input line without its final newline.
        color: Whether to highlight readiness and severity.
    Returns:
        A human-readable terminal line.
    """
    try:
        record = json.loads(line)
    except (ValueError, RecursionError):
        return line
    if not isinstance(record, dict) or record.get("service") != "inference_gateway":
        return line
    severity = str(record.get("level", "INFO"))
    event = str(record.get("event", ""))
    stamp = str(record.get("time", ""))[11:19]
    heading = f"{severity:7} {event}"
    tint = {"ERROR": "31", "WARNING": "33"}.get(severity)
    if event == "model_ready":
        tint = "32"
    if color and tint:
        heading = f"\033[{tint}m{heading}\033[0m"
    details = " ".join(
        f"{key}={value}" for key, value in record.items() if key in FIELDS
    )
    return f"{stamp}Z  {heading}  {details}"
