"""Entry point: ``python -m assistant`` (or the ``assistant`` script).

Boots the container, prints a startup banner, publishes ``AppStarted``, and
runs until interrupted (Ctrl+C / SIGTERM / SIGBREAK), then shuts down cleanly.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import platform
import signal
import sys
from collections.abc import Sequence
from types import FrameType

from loguru import logger

from assistant import __version__
from assistant.core.container import Container
from assistant.core.errors import ConfigurationError, EventBusError
from assistant.core.events import AppStarted, AppStopping

_BANNER = r"""
    ___   __  __
   /   | / /_/ /___ _______
  / /| |/ __/ / __ `/ ___/
 / ___ / /_/ / /_/ (__  )
/_/  |_|\__/_/\__,_/____/
"""


def main(argv: Sequence[str] | None = None) -> int:
    """Console entry point. Returns a process exit code."""
    args = _parse_args(argv)
    try:
        asyncio.run(_run(profile=args.profile, debug=args.debug))
    except ConfigurationError as exc:
        # Logging may not be configured yet when this is raised - use stderr.
        print(f"assistant: configuration error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        # Raised only if the interrupt lands before our signal handler is in
        # place; treated as a normal, user-requested exit.
        return 0
    return 0


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="assistant",
        description="Atlas - a modular, local-first Windows AI assistant.",
    )
    parser.add_argument(
        "-p",
        "--profile",
        default=None,
        help="named profile from config/config.yaml (default: active_profile or 'default')",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        default=None,
        help="force debug mode: verbose logging and exception diagnostics",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


async def _run(*, profile: str | None, debug: bool | None) -> None:
    """Boot, announce readiness, wait for a stop signal, shut down."""
    container = await Container.create(profile=profile, debug=debug)
    settings = container.settings

    for line in _BANNER.strip("\n").splitlines():
        logger.opt(colors=False).info(line)
    logger.info(
        "{} v{} | profile '{}' | debug={} | Python {} on {}",
        settings.app_name,
        __version__,
        settings.profile,
        settings.debug,
        platform.python_version(),
        platform.system(),
    )

    await container.bus.publish(
        AppStarted(profile=settings.profile, version=__version__, debug=settings.debug)
    )

    stop = asyncio.Event()
    _install_signal_handlers(stop)
    logger.info("Ready. Press Ctrl+C to exit.")

    try:
        await stop.wait()
    finally:
        logger.info("Shutting down...")
        # Suppressed: the bus may already be closed by a competing shutdown path.
        with contextlib.suppress(EventBusError):
            await container.bus.publish(AppStopping(reason="signal"))
        await container.aclose()
        logger.info("Goodbye.")


def _install_signal_handlers(stop: asyncio.Event) -> None:
    """Convert Ctrl+C / termination signals into a clean shutdown request.

    Windows does not support ``loop.add_signal_handler``, so this uses
    ``signal.signal``; the handler only schedules ``stop.set()`` on the loop,
    which is the only operation safe from a signal context.
    """
    loop = asyncio.get_running_loop()

    def _request_stop(signum: int, frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(stop.set)

    for signal_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, signal_name, None)
        if sig is None:
            continue  # SIGBREAK is Windows-only; SIGTERM is POSIX-flavored
        try:
            signal.signal(sig, _request_stop)
        except (ValueError, OSError):
            # Not the main thread, or the platform rejects this signal:
            # fall back to KeyboardInterrupt handling in main().
            logger.debug("Could not install handler for {}", signal_name)


if __name__ == "__main__":
    raise SystemExit(main())
