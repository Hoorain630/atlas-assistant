"""Loguru configuration and global crash handlers.

One colorized console sink, one rotating JSON file sink, stdlib ``logging``
interception (so third-party libraries share our sinks), and handlers that
log *uncaught* exceptions from the main thread, worker threads, and the
asyncio event loop with full tracebacks before the process dies.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from types import TracebackType
from typing import Any

from loguru import logger

from assistant.core.config import AppSettings

_CONSOLE_FORMAT = (
    "<green>{time:HH:mm:ss.SSS}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
    "<level>{message}</level>"
)


class InterceptHandler(logging.Handler):
    """Forward stdlib ``logging`` records to Loguru, preserving level and origin."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # Walk back to the frame that actually issued the log call so the
        # message is attributed to the caller, not to the logging module.
        frame: Any = logging.currentframe()
        depth = 2
        while frame is not None and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def configure_logging(settings: AppSettings, *, console_level: str | None = None) -> None:
    """Replace all Loguru sinks according to *settings*. Idempotent.

    Args:
        settings: Source of levels, paths, and rotation policy.
        console_level: Overrides the console sink level only (the file sink
            always captures DEBUG). Used by surfaces that own the terminal,
            e.g. the chat REPL keeps the console at WARNING.
    """
    if console_level is None:
        console_level = "DEBUG" if settings.debug else settings.logging.level

    logger.remove()
    logger.add(
        sys.stderr,
        level=console_level,
        format=_CONSOLE_FORMAT,
        colorize=True,
        backtrace=settings.debug,
        diagnose=settings.debug,  # variable-value introspection: debug builds only
        enqueue=True,
    )

    log_dir = settings.logging.directory
    log_dir.mkdir(parents=True, exist_ok=True)
    logger.add(
        log_dir / "assistant_{time:YYYY-MM-DD}.log",
        level="DEBUG",  # the file always captures everything
        rotation=settings.logging.rotation,
        retention=settings.logging.retention,
        serialize=True,  # one JSON object per line - machine-parseable
        backtrace=True,
        diagnose=settings.debug,
        enqueue=True,
    )

    # Route stdlib logging (and thus most third-party libraries) through
    # Loguru. Below-INFO third-party records are firehose noise (RealtimeSTT's
    # pipe reader alone emits thousands of DEBUG lines per minute - 100+ MB of
    # logs a day); our own code logs via Loguru directly, so this floor never
    # hides app DEBUG. Debug builds keep everything.
    stdlib_floor = logging.DEBUG if settings.debug else logging.INFO
    logging.basicConfig(handlers=[InterceptHandler()], level=stdlib_floor, force=True)


def install_crash_handlers() -> None:
    """Log uncaught exceptions from the main thread and worker threads."""

    def _handle_uncaught(
        exc_type: type[BaseException],
        exc: BaseException,
        tb: TracebackType | None,
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            # A plain Ctrl+C is not a crash; keep the default terse behavior.
            sys.__excepthook__(exc_type, exc, tb)
            return
        logger.opt(exception=(exc_type, exc, tb)).critical("Uncaught exception - process crashing")

    def _handle_thread_uncaught(args: threading.ExceptHookArgs) -> None:
        thread_name = args.thread.name if args.thread is not None else "<unknown>"
        logger.opt(exception=(args.exc_type, args.exc_value, args.exc_traceback)).critical(
            "Uncaught exception in thread {}", thread_name
        )

    sys.excepthook = _handle_uncaught
    threading.excepthook = _handle_thread_uncaught


def install_asyncio_exception_handler(loop: asyncio.AbstractEventLoop) -> None:
    """Log exceptions from tasks nobody awaited instead of losing them."""

    def _handle(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        exception = context.get("exception")
        message = context.get("message") or "Unhandled error in asyncio task"
        if exception is not None:
            logger.opt(exception=exception).critical("{}", message)
        else:
            logger.critical("{} | context={}", message, context)

    loop.set_exception_handler(_handle)
