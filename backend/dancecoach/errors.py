"""Pipeline error type carrying a catalogue code (mapped to HTTP/API payloads by ``app``)."""

from __future__ import annotations


class PipelineError(Exception):
    """A user-facing pipeline failure with a stable code (e.g. NO_PERSON_DETECTED)."""

    def __init__(self, code: str, details: dict | None = None, stage: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details or {}
        self.stage = stage
