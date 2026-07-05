"""Atlas entry point — ``python -m atlas`` or the ``atlas`` console script."""

from __future__ import annotations

import asyncio
import signal
import sys
from contextlib import suppress

from atlas.config.loader import load_settings
from atlas.core.application import AtlasApplication
from atlas.core.errors import AtlasError, user_message_for


def main() -> int:
    """Run Atlas until shutdown; returns the process exit code."""
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        return 0
    except AtlasError as exc:
        print(f"Atlas failed to start: {user_message_for(exc)}", file=sys.stderr)
        print(f"  Details: {exc}", file=sys.stderr)
        return 1
    return 0


async def _run() -> None:
    settings = load_settings()
    app = AtlasApplication(settings)
    loop = asyncio.get_running_loop()

    def _request_shutdown(_signum: int, _frame: object) -> None:
        loop.call_soon_threadsafe(app.request_shutdown)

    # signal.signal works on Windows for SIGINT (Ctrl+C); SIGTERM is best-effort.
    signal.signal(signal.SIGINT, _request_shutdown)
    with suppress(AttributeError, ValueError):
        signal.signal(signal.SIGTERM, _request_shutdown)

    await app.start()
    try:
        await app.wait_for_shutdown()
    finally:
        await app.stop()


if __name__ == "__main__":
    sys.exit(main())
