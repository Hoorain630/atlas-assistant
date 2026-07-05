"""Centralized logging for Atlas.

All Atlas code obtains loggers through :func:`get_logger`; nothing configures
handlers on its own. Console output stays human-readable; file output is
single-line JSON (structured) with size-based rotation.

Dedicated streams (security, conversation, plugin, performance) each get
their own rotating file so later phases can write to them via
:func:`get_stream_logger` without further setup.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atlas.config.settings import LoggingSettings

_ROOT_NAME = "atlas"
_CONSOLE_FORMAT = "%(asctime)s %(levelname)-8s %(name)s :: %(message)s"


class LogStream(StrEnum):
    """Dedicated log streams with their own rotating files."""

    SECURITY = "security"
    CONVERSATION = "conversation"
    PLUGIN = "plugin"
    PERFORMANCE = "performance"


class StructuredFormatter(logging.Formatter):
    """Format records as single-line JSON for machine-readable log files."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize the record to a JSON line."""
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(settings: LoggingSettings) -> None:
    """Install console/file handlers on the Atlas root logger.

    Idempotent: existing Atlas handlers are replaced, so tests and restarts
    can reconfigure freely.
    """
    root = logging.getLogger(_ROOT_NAME)
    root.setLevel(settings.level)
    root.propagate = False
    _close_handlers(root)

    if settings.console:
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter(_CONSOLE_FORMAT))
        root.addHandler(console)

    if settings.file:
        settings.directory.mkdir(parents=True, exist_ok=True)
        root.addHandler(_file_handler(settings, "atlas.log"))
        for stream in LogStream:
            stream_logger = logging.getLogger(f"{_ROOT_NAME}.stream.{stream.value}")
            _close_handlers(stream_logger)
            stream_logger.addHandler(_file_handler(settings, f"{stream.value}.log"))
            # Stream records also propagate to the root handlers (console + atlas.log).
            stream_logger.propagate = True


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced Atlas logger (``atlas.<name>``)."""
    if name == _ROOT_NAME or name.startswith(f"{_ROOT_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{_ROOT_NAME}.{name}")


def get_stream_logger(stream: LogStream) -> logging.Logger:
    """Return the logger for a dedicated stream (security, conversation, ...)."""
    return logging.getLogger(f"{_ROOT_NAME}.stream.{stream.value}")


def _file_handler(settings: LoggingSettings, filename: str) -> logging.handlers.RotatingFileHandler:
    handler = logging.handlers.RotatingFileHandler(
        settings.directory / filename,
        maxBytes=settings.max_bytes,
        backupCount=settings.backup_count,
        encoding="utf-8",
    )
    if settings.structured_file:
        handler.setFormatter(StructuredFormatter())
    else:
        handler.setFormatter(logging.Formatter(_CONSOLE_FORMAT))
    return handler


def _close_handlers(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
