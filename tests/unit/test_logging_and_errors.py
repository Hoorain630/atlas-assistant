"""Tests for centralized logging and the exception hierarchy."""

import json
import logging
from pathlib import Path

from atlas.config.settings import LoggingSettings
from atlas.core.errors import (
    AtlasError,
    ConfigurationError,
    PluginError,
    install_global_exception_handlers,
    user_message_for,
)
from atlas.core.logging import (
    LogStream,
    StructuredFormatter,
    configure_logging,
    get_logger,
    get_stream_logger,
)


def test_error_hierarchy_and_user_messages() -> None:
    assert issubclass(ConfigurationError, AtlasError)
    assert issubclass(PluginError, AtlasError)
    err = ConfigurationError("bad yaml at line 3")
    assert str(err) == "bad yaml at line 3"
    assert "config" in err.user_message.lower()
    custom = AtlasError("technical", user_message="Friendly words.")
    assert user_message_for(custom) == "Friendly words."
    assert user_message_for(ValueError("x")) == AtlasError.user_message


def test_get_logger_namespacing() -> None:
    assert get_logger("events.bus").name == "atlas.events.bus"
    assert get_logger("atlas.core").name == "atlas.core"
    assert get_stream_logger(LogStream.SECURITY).name == "atlas.stream.security"


def test_structured_formatter_emits_json() -> None:
    record = logging.LogRecord("atlas.test", logging.INFO, __file__, 1, "hello %s", ("x",), None)
    payload = json.loads(StructuredFormatter().format(record))
    assert payload["message"] == "hello x"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "atlas.test"


def test_configure_logging_writes_rotating_files(tmp_path: Path) -> None:
    settings = LoggingSettings(directory=tmp_path, console=False, level="DEBUG")
    configure_logging(settings)
    get_logger("smoke").info("main stream message")
    get_stream_logger(LogStream.SECURITY).warning("security stream message")
    logging.shutdown()

    main_log = (tmp_path / "atlas.log").read_text(encoding="utf-8")
    security_log = (tmp_path / "security.log").read_text(encoding="utf-8")
    assert "main stream message" in main_log
    assert "security stream message" in security_log
    assert "security stream message" in main_log  # streams propagate to the main log
    assert json.loads(main_log.splitlines()[0])  # structured = one JSON object per line

    # Reconfiguration is idempotent (no duplicate handlers -> no duplicate lines).
    configure_logging(settings)
    get_logger("smoke").info("second pass")
    logging.shutdown()
    lines = (tmp_path / "atlas.log").read_text(encoding="utf-8").splitlines()
    assert sum("second pass" in line for line in lines) == 1


def test_global_exception_hook_logs_critical(tmp_path: Path) -> None:
    import sys

    settings = LoggingSettings(directory=tmp_path, console=False)
    configure_logging(settings)
    logger = get_logger("hooktest")
    install_global_exception_handlers(logger)
    try:
        raise RuntimeError("unhandled!")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    logging.shutdown()
    assert "unhandled!" in (tmp_path / "atlas.log").read_text(encoding="utf-8")
    sys.excepthook = sys.__excepthook__
