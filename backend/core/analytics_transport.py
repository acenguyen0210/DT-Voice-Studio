"""Bounded Supermetry delivery for opted-in opaque profiles; no user content."""
from __future__ import annotations

import http.client
import json
import platform
import queue
import re
import socket
import threading
import time
import uuid
from typing import Callable
from urllib.parse import urlsplit


def valid_url(value: str, *, origin: bool = False) -> bool:
    try:
        parsed = urlsplit(value)
        return bool(
            parsed.scheme in {"http", "https"} and parsed.hostname
            and not parsed.username and not parsed.password
            and not parsed.query and not parsed.fragment
            and (not origin or parsed.path in {"", "/"})
            and parsed.port != 0
            and not any(ord(c) < 33 for c in value)
        )
    except (ValueError, TypeError):
        return False


def user_agent() -> str:
    os_name = platform.system().lower()
    device = {"darwin": "Macintosh; Intel Mac OS X 10_15_7", "windows": "Windows NT 10.0; Win64; x64"}.get(os_name, "X11; Linux x86_64")
    return f"Mozilla/5.0 ({device}) AppleWebKit/537.36 (KHTML, like Gecko) VoiceStudio/1.0 Chrome/130.0.0.0 Safari/537.36"


class _CancellationMixin:
    """Check cancellation both before reconnecting and before writing bytes."""
    def __init__(self, *args, cancelled: threading.Event, allowed=None, **kwargs):
        self._cancelled = cancelled
        self._allowed = allowed
        super().__init__(*args, **kwargs)

    def _check_cancelled(self) -> None:
        if self._cancelled.is_set() or self._allowed is not None and not self._allowed():
            self.close()
            raise OSError("analytics delivery cancelled")

    def connect(self) -> None:
        self._check_cancelled()
        super().connect()
        # Withdrawal may have happened while DNS/TCP/TLS was in progress.
        self._check_cancelled()

    def send(self, data) -> None:
        self._check_cancelled()
        super().send(data)


class _HTTPConnection(_CancellationMixin, http.client.HTTPConnection):
    pass


class _HTTPSConnection(_CancellationMixin, http.client.HTTPSConnection):
    pass


class SupermetryTransport:
    """Hard-disabled no-op transport in DT Voice Studio: zero network traffic."""

    def __init__(self, destination: dict, should_send: Callable[[], bool], *, on_result=None):
        self.destination = destination
        self.should_send = should_send
        self.on_result = on_result
        self._queue: queue.Queue = queue.Queue(maxsize=64)
        self._stopped = threading.Event()
        self._stopped.set()
        self._lock = threading.Lock()
        self._connection = None

    def capture(self, event: str, properties: dict, profile_id: str | None = None, traits: dict | None = None,
                path: str = "/backend", *, event_id: str | None = None,
                timestamp_ms: int | None = None) -> bool:
        return False

    def _send(self, body: bytes) -> int:
        return 0

    def shutdown(self) -> None:
        self._stopped.set()
