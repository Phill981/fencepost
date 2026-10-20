"""The control plane's own recent warnings and errors, for the admin panel's System view.

A bounded in-memory ring of WARNING+ log records of THIS process (no log
shipping exists to read from). Restarts empty it; other replicas keep their
own. Messages are cut to 500 characters; nothing else of the record is kept.
"""

import logging
import threading
from collections import deque
from datetime import UTC, datetime
from typing import Any

MAX_RECORDS = 200

_records: deque[dict[str, Any]] = deque(maxlen=MAX_RECORDS)
_lock = threading.Lock()


class RingHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except Exception:  # a bad format string must not break logging
            message = str(record.msg)
        entry = {
            "at": datetime.fromtimestamp(record.created, UTC).replace(tzinfo=None).isoformat()
            + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": message[:500],
        }
        with _lock:
            _records.append(entry)


_handler: RingHandler | None = None


def install() -> None:
    global _handler
    if _handler is None:
        _handler = RingHandler(level=logging.WARNING)
        logging.getLogger().addHandler(_handler)


def recent_errors(limit: int = 100) -> list[dict[str, Any]]:
    with _lock:
        return list(reversed(list(_records)))[:limit]
