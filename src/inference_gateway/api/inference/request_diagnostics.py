"""Observations for one gateway request, shared across its ASGI tasks."""

import time
from dataclasses import dataclass, field
from typing import Literal

Outcome = Literal[
    "completed",
    "interrupted",
    "failed",
    "rejected",
    "internal_error",
    "client_disconnected",
    "upstream_interrupted",
    "incomplete_stream",
]


@dataclass(slots=True)
class RequestDiagnostics:
    """Track a single request from admission through the final response."""

    request_id: str
    target: str
    model: str
    started: float = field(default_factory=time.monotonic)
    response_sent: bool = False
    stream: bool | None = None
    outcome: Outcome | None = None
    reason: str | None = None
    stack: str | None = None
    first_text_ms: int | None = None
    output_tokens: int | None = None

    def disconnected(self) -> None:
        """Record a disconnect only while the request outcome is unresolved.

        Returns:
            None after preserving any previous terminal outcome or delivered response.
        """
        if self.outcome is None and not self.response_sent:
            self.outcome = "client_disconnected"

    def elapsed_ms(self) -> int:
        """Measure time since ingress using the monotonic clock.

        Returns:
            Elapsed milliseconds rounded to the nearest integer.
        """
        return round((time.monotonic() - self.started) * 1000)
