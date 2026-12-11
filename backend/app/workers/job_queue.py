"""Single-worker in-process job queue (one active analysis at a time, Phase 2 B9).

3A uses one daemon thread: MediaPipe and OpenCV release the GIL during native work, and a
thread avoids Windows ``spawn`` pickling issues. The interface (submit/stop) lets 3B swap in
a process pool without touching the API layer.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)


class JobQueue:
    """FIFO of session ids processed by ``handler`` on one background thread."""

    def __init__(self, handler: Callable[[str], None]) -> None:
        self._q: queue.Queue[str | None] = queue.Queue()
        self._handler = handler
        self._thread = threading.Thread(target=self._loop, name="analysis-worker", daemon=True)
        self._idle = threading.Event()
        self._idle.set()

    def start(self) -> None:
        self._thread.start()

    def submit(self, session_id: str) -> None:
        self._idle.clear()
        self._q.put(session_id)

    def stop(self, timeout: float = 5.0) -> None:
        self._q.put(None)
        self._thread.join(timeout)

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def wait_idle(self, timeout: float = 120.0) -> bool:
        """Block until the queue is empty and no job is running (used by tests)."""
        return self._idle.wait(timeout)

    def _loop(self) -> None:
        while True:
            sid = self._q.get()
            if sid is None:
                break
            try:
                self._handler(sid)
            except Exception:  # handler already records failures; never kill the worker
                log.exception("worker_handler_crashed", extra={"session_id": sid})
            finally:
                if self._q.empty():
                    self._idle.set()
