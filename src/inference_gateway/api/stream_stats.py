"""Observe vLLM SSE data without modifying the bytes relayed to the client."""

import json
import re
from .request_diagnostics import RequestDiagnostics


FRAME_END = re.compile(rb"\r?\n\r?\n")
MAX_FRAME = 256 * 1024


class StreamStats:
    """Track complete SSE events across arbitrary transport chunk boundaries."""

    def __init__(self, diagnostics: RequestDiagnostics) -> None:
        """Attach metrics to the current request.

        Args:
            diagnostics: Observations owned by this request.
        Returns:
            None after initializing the bounded observation buffer.
        """
        self.diagnostics = diagnostics
        self.pending = bytearray()
        self.skip = False

    def feed(self, chunk: bytes) -> None:
        """Observe complete LF or CRLF events, skipping oversized frames.

        Args:
            chunk: Unmodified bytes received from the upstream.
        Returns:
            None after updating metrics for any complete frames.
        """
        for offset in range(0, len(chunk), 65536):
            search_from = max(0, len(self.pending) - 3)
            self.pending.extend(chunk[offset : offset + 65536])
            consumed = 0
            for boundary in FRAME_END.finditer(self.pending, search_from):
                if not self.skip and boundary.start() - consumed <= MAX_FRAME:
                    frame = self.pending[consumed : boundary.start()]
                    data = b"\n".join(
                        line[5:].lstrip(b" ")
                        for line in frame.splitlines()
                        if line.startswith(b"data:")
                    )
                    self.observe(data)
                self.skip = False
                consumed = boundary.end()
            del self.pending[:consumed]
            if self.skip or len(self.pending) > MAX_FRAME:
                self.skip = True
                del self.pending[:-3]

    def observe(self, data: bytes) -> None:
        """Extract only the terminal marker, first text time and reported usage.

        Args:
            data: Joined SSE data fields from one event.
        Returns:
            None after updating the request summary.
        """
        if data.strip() == b"[DONE]":
            if self.diagnostics.outcome is None:
                self.diagnostics.outcome = "completed"
            return
        try:
            event = json.loads(data)
        except (ValueError, UnicodeError, RecursionError):
            return
        if not isinstance(event, dict):
            return
        if "error" in event:
            self.diagnostics.outcome = "upstream_interrupted"
        usage = event.get("usage")
        count = usage.get("completion_tokens") if isinstance(usage, dict) else None
        if type(count) is int and count >= 0:
            self.diagnostics.output_tokens = count
        choices = event.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            delta = choices[0].get("delta")
            if (
                isinstance(delta, dict)
                and isinstance(delta.get("content"), str)
                and delta["content"]
                and self.diagnostics.first_text_ms is None
            ):
                self.diagnostics.first_text_ms = self.diagnostics.elapsed_ms()
