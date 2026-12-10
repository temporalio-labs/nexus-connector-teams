"""The Outbound Connector's log format: `LOG_FORMAT` text (key=value, like Go's slog) or json, one
line per record. Fields passed with `extra=` are written after the message."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from temporalio import activity

LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}
FORMATS = ["text", "json"]

# Every attribute a LogRecord has without `extra=`, so the rest are the caller's fields.
_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


def _level_name(record: logging.LogRecord) -> str:
    return "WARN" if record.levelno == logging.WARNING else record.levelname


def _fields(record: logging.LogRecord) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
        "level": _level_name(record),
        "logger": record.name,
        "msg": record.getMessage(),
    }
    fields.update((k, v) for k, v in vars(record).items() if k not in _STANDARD)
    return fields


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        fields = _fields(record)
        if record.exc_info:
            fields["exc"] = self.formatException(record.exc_info)
        return json.dumps(fields, default=str)


def _text_value(value: Any) -> str:
    s = value if isinstance(value, str) else json.dumps(value, default=str)
    if s == "" or any(c in s for c in ' ="\n\t'):
        return json.dumps(s)
    return s


def _text_pairs(prefix: str, value: Any) -> list[str]:
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _text_pairs(f"{prefix}.{k}", v)]
    return [f"{prefix}={_text_value(value)}"]


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = " ".join(p for k, v in _fields(record).items() for p in _text_pairs(k, v))
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def configure(level: int, format: str) -> None:
    """Send every log record at `level` or above to stderr in `format` (`text` or `json`)."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter() if format == "json" else TextFormatter())
    root = logging.getLogger()
    # Keep any other handler, such as pytest's; replace only one an earlier call added.
    root.handlers = [h for h in root.handlers if not isinstance(h.formatter, JsonFormatter | TextFormatter)]
    root.addHandler(handler)
    root.setLevel(level)
    # The activity's details are already a field (temporal_activity); don't repeat them in the message.
    activity.logger.activity_info_on_message = False
