"""Interactive terminal chat: the surface behind ``assistant chat``.

Conversations persist to SQLite and resume across restarts: by default the
latest session is picked up where it left off (``--new`` starts fresh).
Every turn is stored immediately; when the context window overflows its
token budget, old turns are folded into a rolling summary.

This module deliberately uses ``print()``: the terminal *is* the product
surface here, not diagnostics. Logs still flow through the Loguru sinks.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading
from collections.abc import Sequence

from loguru import logger

from assistant.core.config import AppSettings
from assistant.core.container import Container
from assistant.llm.errors import ProviderError
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec
from assistant.memory.consolidator import Consolidator, llm_extractor
from assistant.memory.long_term import LongTermMemory
from assistant.memory.short_term import ShortTermMemory, Summarizer
from assistant.memory.summarizer import llm_summarizer
from assistant.plugins.events import TimerFired
from assistant.plugins.registry import PluginRegistry
from assistant.security.confirm import ConfirmationRequest

_INTRO_COMMANDS = "Type /exit to quit, /new for a fresh conversation."

_SYSTEM_PROMPT_TEMPLATE = (
    "You are {app_name}, a helpful desktop assistant for {display_name}. "
    "You run on their Windows machine. Be concise and direct; use plain "
    "text (no markdown tables) since replies render in a terminal. "
    "Earlier parts of long conversations may be provided as a summary. "
    "Use your tools whenever they apply instead of guessing."
)

_TITLE_MAX_CHARS = 48


async def run_console_chat(
    container: Container,
    *,
    provider: str | None = None,
    new_session: bool = False,
) -> None:
    """Run the REPL until the user exits (``/exit``, EOF, or Ctrl+C)."""
    settings = container.settings
    router = container.llm
    # Resolve eagerly so config/key problems surface before the first prompt.
    selected = router.provider(provider)

    await container.profile.set("display_name", settings.user.display_name)
    await container.profile.set("locale", settings.user.locale)

    summarizer: Summarizer | None = None
    if settings.memory.summarize_on_overflow:
        summarizer = llm_summarizer(
            router, provider=provider, max_tokens=settings.memory.summary_max_tokens
        )

    session = None if new_session else await container.sessions.latest()
    if session is None:
        session = await container.sessions.create(provider=selected.name)
    memory = await ShortTermMemory.load(
        session=session,
        sessions=container.sessions,
        messages=container.messages,
        settings=settings.memory,
        summarizer=summarizer,
    )

    system_prompt = _SYSTEM_PROMPT_TEMPLATE.format(
        app_name=settings.app_name, display_name=settings.user.display_name
    )

    # Background maintenance: condense idle sessions into long-term memories
    # and prune stale ones. Never blocks the REPL.
    maintenance: asyncio.Task[None] | None = None
    if container.long_term is not None and settings.memory.long_term.consolidate_on_start:
        consolidator = Consolidator(
            sessions=container.sessions,
            messages=container.messages,
            long_term=container.long_term,
            settings=settings.memory.long_term,
            extractor=llm_extractor(router, provider=provider),
        )
        maintenance = asyncio.create_task(
            _run_maintenance(consolidator, container.long_term, exclude_ids={session.id}),
            name="memory-maintenance",
        )

    async def _announce_timer(event: TimerFired) -> None:
        print(f"\n[timer] '{event.label}' finished ({event.seconds:g}s)")

    container.bus.subscribe(TimerFired, _announce_timer, name="console-timer-banner")
    container.plugins.set_confirmer(ConsoleConfirmer())
    container.plugins.set_confirmer(ConsoleConfirmer())

    print(f"{settings.app_name} chat | provider '{selected.name}' | model '{selected.model}'")
    if container.plugins.names:
        print(f"tools: {', '.join(container.plugins.names)}")
    if memory.has_history:
        label = session.title or session.id[:8]
        print(f"(resumed conversation '{label}' - {memory.message_count} recent turns in context)")
    print(f"{_INTRO_COMMANDS}\n")

    needs_title = not session.title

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
        if text in ("/new", "/clear"):
            session = await container.sessions.create(provider=selected.name)
            memory = await ShortTermMemory.load(
                session=session,
                sessions=container.sessions,
                messages=container.messages,
                settings=settings.memory,
                summarizer=summarizer,
            )
            needs_title = True
            print("(started a new conversation - the previous one is saved)\n")
            continue

        if needs_title:
            await container.sessions.rename(session.id, text[:_TITLE_MAX_CHARS])
            needs_title = False

        turn_started_at = memory.message_count
        await memory.remember(ChatMessage.user(text))
        await memory.compact()
        recall_block = await _recall_memories(container.long_term, text)

        try:
            result = await _run_turn(
                router=router,
                registry=container.plugins,
                memory=memory,
                system_prompt=system_prompt,
                recall_block=recall_block,
                provider=provider,
                settings=settings,
            )
        except ProviderError as exc:
            # Roll the whole turn back so the stored transcript matches
            # exactly what the model successfully saw.
            while memory.message_count > turn_started_at:
                await memory.forget_last()
            print(f"\n[error] {exc}\n")
            continue
        await memory.remember(result.message)
        if result.finish_reason == "max_tokens":
            print("\n[note] reply truncated by the max_tokens limit", end="")
        print("\n")

    if maintenance is not None and not maintenance.done():
        maintenance.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await maintenance
    print("Bye.")


async def _recall_memories(
    long_term: LongTermMemory | None, query: str
) -> ChatMessage | None:
    """Relevant long-term memories as a context block; None if unavailable.

    Retrieval failures degrade to no recall - they must never block a turn.
    """
    if long_term is None:
        return None
    try:
        recalled = await long_term.recall(query)
    except Exception:
        logger.opt(exception=True).warning("Long-term memory recall failed; continuing without")
        return None
    if not recalled:
        return None
    lines = "\n".join(f"- [{r.item.kind}] {r.item.text}" for r in recalled)
    return ChatMessage.system(
        "Relevant long-term memories about the user (from prior conversations):\n" + lines
    )


async def _run_maintenance(
    consolidator: Consolidator, long_term: LongTermMemory, *, exclude_ids: set[str]
) -> None:
    """Consolidate idle sessions, then prune decayed memories. Best-effort."""
    try:
        stored = await consolidator.run_once(exclude_ids=exclude_ids)
        pruned = await long_term.decay()
        if stored or pruned:
            logger.info("Memory maintenance: {} memories stored, {} pruned", stored, pruned)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.opt(exception=True).warning("Memory maintenance failed; will retry next start")


class ConsoleConfirmer:
    """CLI y/n approval for risky actions. Anything but 'y'/'yes' denies."""

    async def confirm(self, request: ConfirmationRequest) -> bool:
        print(
            f"\n[confirm] {request.risk.upper()} action '{request.action}' "
            f"wants to run with: {request.params_preview}"
        )
        answer = (await _ainput("    approve? [y/N] ")).strip().lower()
        approved = answer in ("y", "yes")
        print("    approved." if approved else "    denied.")
        return approved


async def _run_turn(
    *,
    router: ModelRouter,
    registry: PluginRegistry,
    memory: ShortTermMemory,
    system_prompt: str,
    recall_block: ChatMessage | None,
    provider: str | None,
    settings: AppSettings,
) -> ChatResult:
    """One user turn: stream replies, executing tool rounds until text.

    Intermediate tool-call turns and tool results are persisted as they
    happen; the caller persists the final text message (and rolls the whole
    turn back on ProviderError).
    """
    tools: Sequence[ToolSpec] = registry.tool_specs()
    rounds = 0
    while True:
        request = memory.context(system_prompt)
        if recall_block is not None:
            request.insert(1, recall_block)  # right after the system prompt

        print("assistant> ", end="", flush=True)
        result = await _stream_reply(router, request, provider, tools=tools)
        if result.finish_reason != "tool_calls" or not result.message.tool_calls:
            return result

        print()  # end the (possibly empty) assistant line
        await memory.remember(result.message)
        for call in result.message.tool_calls:
            print(f"[tool] {call.name} {json.dumps(dict(call.arguments))[:120]}")
            tool_message = await registry.execute(call)
            print(f"[tool] -> {tool_message.content[:160]}")
            await memory.remember(tool_message)

        rounds += 1
        if rounds >= settings.plugins.max_tool_rounds:
            # Force a plain-text answer instead of looping forever.
            logger.warning("Tool-round limit reached ({}); disabling tools", rounds)
            tools = ()


async def _stream_reply(
    router: ModelRouter,
    request: list[ChatMessage],
    provider: str | None,
    *,
    tools: Sequence[ToolSpec] = (),
) -> ChatResult:
    """Stream one reply to stdout and return the final result."""
    result: ChatResult | None = None
    async for chunk in router.stream(request, provider=provider, tools=tools):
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
