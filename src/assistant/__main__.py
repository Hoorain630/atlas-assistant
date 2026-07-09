"""Entry point: ``python -m assistant`` (or the ``assistant`` script).

Subcommands:

- ``run`` (default): boot, print the banner, and run until interrupted.
- ``chat``: interactive terminal chat streaming replies from the configured
  LLM provider (``--provider`` overrides ``llm.default`` per session).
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
from assistant.ui.agent_console import run_agent_chat
from assistant.ui.console import run_console_chat
from assistant.voice.errors import VoiceError

_BANNER = r"""
    ___   __  __
   /   | / /_/ /___ _______
  / /| |/ __/ / __ `/ ___/
 / ___ / /_/ / /_/ (__  )
/_/  |_|\__/_/\__,_/____/
"""

_MAIN_PARSER_ONLY = frozenset({"-h", "--help", "--version"})


def main(argv: Sequence[str] | None = None) -> int:
    """Console entry point. Returns a process exit code."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    # `run` is the default subcommand: `assistant -p dev` == `assistant run -p dev`.
    if not arguments or (
        arguments[0].startswith("-") and arguments[0] not in _MAIN_PARSER_ONLY
    ):
        arguments = ["run", *arguments]

    args = _parse_args(arguments)
    try:
        if args.command == "chat":
            asyncio.run(
                _run_chat(
                    profile=args.profile,
                    debug=args.debug,
                    provider=args.provider,
                    new_session=args.new,
                    simple=args.simple,
                )
            )
        elif args.command == "desktop":
            _run_desktop(profile=args.profile, debug=args.debug, provider=args.provider)
        elif args.command == "listen":
            asyncio.run(
                _run_listen(
                    profile=args.profile,
                    debug=args.debug,
                    provider=args.provider,
                    new_session=args.new,
                )
            )
        elif args.command == "mic-test":
            asyncio.run(_run_mic_test(profile=args.profile, debug=args.debug, seconds=args.seconds))
        elif args.command == "spotify-login":
            return _run_spotify_login(profile=args.profile)
        elif args.command == "gcal-login":
            return _run_gcal_login(profile=args.profile)
        elif args.command == "secrets":
            return _run_secrets(args)
        else:
            asyncio.run(_run_service(profile=args.profile, debug=args.debug))
    except ConfigurationError as exc:
        # Logging may not be configured yet when this is raised - use stderr.
        print(f"assistant: configuration error: {exc}", file=sys.stderr)
        return 2
    except VoiceError as exc:
        print(f"assistant: voice error: {exc}", file=sys.stderr)
        if exc.kind == "backend_missing":
            print("  install voice support with: poetry install --extras voice", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        # Ctrl+C before signal handlers are installed, or during chat input;
        # treated as a normal, user-requested exit.
        return 0
    return 0


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "-p",
        "--profile",
        default=None,
        help="named profile from config/config.yaml (default: active_profile or 'default')",
    )
    common.add_argument(
        "--debug",
        action="store_true",
        default=None,
        help="force debug mode: verbose logging and exception diagnostics",
    )

    parser = argparse.ArgumentParser(
        prog="assistant",
        description="Atlas - a modular, local-first Windows AI assistant.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subcommands = parser.add_subparsers(dest="command", required=True)

    subcommands.add_parser(
        "run", parents=[common], help="run the assistant service (default subcommand)"
    )
    chat = subcommands.add_parser(
        "chat", parents=[common], help="interactive terminal chat with streaming replies"
    )
    chat.add_argument(
        "--provider",
        default=None,
        help="LLM provider name from llm.providers in config (default: llm.default)",
    )
    chat.add_argument(
        "--new",
        action="store_true",
        help="start a fresh conversation instead of resuming the latest one",
    )
    chat.add_argument(
        "--simple",
        action="store_true",
        help="use the single-LLM streaming loop instead of the agent pipeline (debug)",
    )

    desktop = subcommands.add_parser(
        "desktop", parents=[common], help="PySide6 desktop shell: floating bubble + chat window"
    )
    desktop.add_argument(
        "--provider", default=None, help="LLM provider name (default: llm.default)"
    )

    listen = subcommands.add_parser(
        "listen", parents=[common], help="push-to-talk voice loop (local Whisper + Cartesia TTS)"
    )
    listen.add_argument(
        "--provider",
        default=None,
        help="LLM provider name (default: voice.provider or llm.default)",
    )
    listen.add_argument(
        "--new",
        action="store_true",
        help="start a fresh conversation instead of resuming the latest one",
    )

    mic_test = subcommands.add_parser(
        "mic-test", parents=[common], help="check the microphone, STT, and speaker end to end"
    )
    mic_test.add_argument(
        "--seconds", type=float, default=5.0, help="recording length in seconds (default: 5)"
    )

    subcommands.add_parser(
        "spotify-login", parents=[common],
        help="one-time Spotify OAuth login (stores a refresh token in the secret store)",
    )
    subcommands.add_parser(
        "gcal-login", parents=[common],
        help="one-time Google Calendar OAuth login (stores a refresh token in the secret store)",
    )

    secrets = subcommands.add_parser(
        "secrets", parents=[common], help="manage encrypted API keys and other secrets"
    )
    secrets_actions = secrets.add_subparsers(dest="secrets_action", required=True)
    secrets_actions.add_parser("list", parents=[common], help="list stored secret names")
    set_secret = secrets_actions.add_parser(
        "set", parents=[common], help="store a secret (value read from a hidden prompt)"
    )
    set_secret.add_argument("name", help="secret name, e.g. ANTHROPIC_API_KEY")
    delete_secret = secrets_actions.add_parser(
        "delete", parents=[common], help="remove a stored secret"
    )
    delete_secret.add_argument("name", help="secret name to remove")
    return parser.parse_args(argv)


async def _run_service(*, profile: str | None, debug: bool | None) -> None:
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


async def _run_chat(
    *,
    profile: str | None,
    debug: bool | None,
    provider: str | None,
    new_session: bool,
    simple: bool = False,
) -> None:
    """Boot the container and hand the terminal to the chat REPL.

    Default routes through the agent pipeline; ``--simple`` uses the Phase-10
    single-LLM streaming loop for debugging.
    """
    container = await Container.create(profile=profile, debug=debug, quiet_console=True)
    try:
        if simple:
            await run_console_chat(container, provider=provider, new_session=new_session)
        else:
            await run_agent_chat(container, provider=provider, new_session=new_session)
    finally:
        # Suppressed: a hard Ctrl+C cancels this task; the process is exiting
        # anyway, so an interrupted close must not mask the real cause.
        with contextlib.suppress(asyncio.CancelledError):
            await container.aclose()


async def _run_listen(
    *,
    profile: str | None,
    debug: bool | None,
    provider: str | None,
    new_session: bool,
) -> None:
    """Boot the container and run the push-to-talk voice loop."""
    from assistant.voice.pipeline import run_voice_session

    container = await Container.create(profile=profile, debug=debug, quiet_console=True)
    try:
        await run_voice_session(container, provider=provider, new_session=new_session)
    finally:
        with contextlib.suppress(asyncio.CancelledError):
            await container.aclose()


async def _run_mic_test(*, profile: str | None, debug: bool | None, seconds: float) -> None:
    """Boot the container and run the one-shot microphone/STT/speaker check."""
    from assistant.voice.mic_test import run_mic_test

    container = await Container.create(profile=profile, debug=debug, quiet_console=True)
    try:
        await run_mic_test(container, seconds=seconds)
    finally:
        with contextlib.suppress(asyncio.CancelledError):
            await container.aclose()


def _run_desktop(*, profile: str | None, debug: bool | None, provider: str | None) -> None:
    """Launch the PySide6 desktop shell (manages its own Qt+asyncio loop)."""
    try:
        from assistant.desktop.app import run_desktop
    except ImportError as exc:
        print(
            f"assistant: desktop UI unavailable ({exc}).\n"
            "  install it with: poetry install --extras desktop",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc
    run_desktop(profile=profile, debug=debug, provider=provider)


def _run_spotify_login(*, profile: str | None) -> int:
    """Run the one-time Spotify OAuth loopback flow."""
    from assistant.core.config import load_settings
    from assistant.plugins.spotify.login import run_login
    from assistant.security.secrets import configure_default_store, create_secret_store

    settings = load_settings(profile=profile)
    store = create_secret_store(
        backend=settings.security.secrets_backend, directory=settings.data_dir / "secrets"
    )
    configure_default_store(store)  # so resolve_api_key() sees stored credentials
    return run_login(settings.integrations.spotify, store)


def _run_gcal_login(*, profile: str | None) -> int:
    """Run the one-time Google Calendar OAuth loopback flow."""
    from assistant.core.config import load_settings
    from assistant.plugins.google_calendar.login import run_login
    from assistant.security.secrets import configure_default_store, create_secret_store

    settings = load_settings(profile=profile)
    store = create_secret_store(
        backend=settings.security.secrets_backend, directory=settings.data_dir / "secrets"
    )
    configure_default_store(store)
    return run_login(settings.integrations.google_calendar, store)


def _run_secrets(args: argparse.Namespace) -> int:
    """Manage the encrypted secret store without booting the full app."""
    import getpass

    from assistant.core.config import load_settings
    from assistant.security.secrets import SecretStoreError, create_secret_store

    settings = load_settings(profile=args.profile)
    store = create_secret_store(
        backend=settings.security.secrets_backend,
        directory=settings.data_dir / "secrets",
    )
    known = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "XAI_API_KEY")
    try:
        if args.secrets_action == "list":
            present = [name for name in known if store.get_secret(name)]
            print(f"secret store backend: {store.name}")
            print("stored secrets: " + (", ".join(present) if present else "(none of the known)"))
            print("(values are never displayed)")
            return 0
        if args.secrets_action == "set":
            value = getpass.getpass(f"value for {args.name} (input hidden): ").strip()
            if not value:
                print("assistant: empty value; nothing stored", file=sys.stderr)
                return 2
            store.set_secret(args.name, value)
            print(f"stored '{args.name}' in the {store.name} secret store.")
            print("you can now remove it from .env - the secret store is the encrypted copy.")
            return 0
        if args.secrets_action == "delete":
            store.delete_secret(args.name)
            print(f"removed '{args.name}' from the {store.name} secret store (if it existed).")
            return 0
    except SecretStoreError as exc:
        print(f"assistant: secret store error: {exc}", file=sys.stderr)
        return 2
    return 0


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
