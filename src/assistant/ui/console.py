"""Interactive terminal chat: the surface behind ``assistant chat``.

This module deliberately uses ``print()``: the terminal *is* the product
surface here, not diagnostics. Logs still flow through the Loguru sinks.
"""

from __future__ import annotations

import asyncio
import threading

from assistant.core.container import Container
from assistant.llm.errors import ProviderError
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage, ChatResult

_INTRO_COMMANDS = "Type /exit to quit, /clear to reset the conversation."

_SYSTEM_PROMPT_TEMPLATE = (
    "You are {app_name}, a helpful desktop assistant for {display_name}. "
    "You run on their Windows machine. Be concise and direct; use plain "
    "text (no markdown tables) since replies render in a terminal."
)


async def run_console_chat(container: Container, *, provider: str | None = None) -> None:
    """Run the REPL until the user exits (``/exit``, EOF, or Ctrl+C)."""
    settings = container.settings
    router = container.llm
    # Resolve eagerly so config/key problems surface before the first prompt.
    selected = router.provider(provider)

    system_prompt = _SYSTEM_PROMPT_TEMPLATE.format(
        app_name=settings.app_name, display_name=settings.user.display_name
    )
    history: list[ChatMessage] = [ChatMessage.system(system_prompt)]

    print(f"{settings.app_name} chat | provider '{selected.name}' | model '{selected.model}'")
    print(f"{_INTRO_COMMANDS}\n")

    while True:
        try:
            line = await _ainput("you> ")
        except EOFError:
            print()
            break

        text = line.strip()
        if not text:
            continue
        if text in ("/exit", "/quit"):
            break
        if text == "/clear":
            history = history[:1]
            print("(conversation cleared)\n")
            continue

        history.append(ChatMessage.user(text))
        print("assistant> ", end="", flush=True)
        try:
            result = await _stream_reply(router, history, provider)
        except ProviderError as exc:
            history.pop()  # keep history consistent with what the model saw
            print(f"\n[error] {exc}\n")
            continue
        history.append(result.message)
        if result.finish_reason == "max_tokens":
            print("\n[note] reply truncated by the max_tokens limit", end="")
        print("\n")

    print("Bye.")


async def _stream_reply(
    router: ModelRouter, history: list[ChatMessage], provider: str | None
) -> ChatResult:
    """Stream one reply to stdout and return the final result."""
    result: ChatResult | None = None
    async for chunk in router.stream(history, provider=provider):
        if chunk.text:
            print(chunk.text, end="", flush=True)
        if chunk.result is not None:
            result = chunk.result
    if result is None:
        raise ProviderError(
            "stream ended without a final result",
            provider=provider or router.default_provider,
            retryable=True,
        )
    return result


async def _ainput(prompt: str) -> str:
    """``input()`` on a daemon thread.

    A daemon thread (rather than ``asyncio.to_thread``) means a reader still
    blocked on stdin can never prevent interpreter exit after Ctrl+C.
    """
    loop = asyncio.get_running_loop()
    future: asyncio.Future[str] = loop.create_future()

    def _resolve(value: str | None, error: BaseException | None) -> None:
        if future.done():
            return
        if error is not None:
            future.set_exception(error)
        else:
            assert value is not None
            future.set_result(value)

    def _read() -> None:
        try:
            line = input(prompt)
        except BaseException as exc:  # noqa: BLE001 - EOFError/KeyboardInterrupt from stdin
            loop.call_soon_threadsafe(_resolve, None, exc)
        else:
            loop.call_soon_threadsafe(_resolve, line, None)

    threading.Thread(target=_read, name="stdin-reader", daemon=True).start()
    return await future
