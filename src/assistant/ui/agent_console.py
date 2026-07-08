"""Interactive terminal chat driven by the agent pipeline.

This is the default ``assistant chat`` surface: each line is routed through
the coordinator to a specialist instead of a single LLM call. The Phase-10
single-LLM streaming loop is still available via ``assistant chat --simple``.
"""

from __future__ import annotations

import contextlib

from assistant.agents.events import IntentClassified
from assistant.agents.pipeline import build_pipeline
from assistant.core.container import Container
from assistant.ui.console import ConsoleConfirmer, _ainput

_INTRO = "Type /exit to quit. Each message is routed to a specialist agent."


async def run_agent_chat(
    container: Container,
    *,
    provider: str | None = None,
    new_session: bool = False,
) -> None:
    """Run the agent-pipeline REPL until the user exits."""
    settings = container.settings
    selected = container.llm.provider(provider)  # resolve eagerly to surface key errors
    container.plugins.set_confirmer(ConsoleConfirmer())

    pipeline = build_pipeline(container, provider=provider)
    pipeline.start()

    async def _show_route(event: IntentClassified) -> None:
        note = f" ({event.reason})" if event.reason else ""
        print(f"  [-> {event.agent}]{note}")

    route_sub = container.bus.subscribe(
        IntentClassified, _show_route, name="agent-console-route"
    )

    print(
        f"{settings.app_name} chat (agents) | provider '{selected.name}' "
        f"| model '{selected.model}'"
    )
    if container.plugins.names:
        print(f"tools: {', '.join(container.plugins.names)}")
    print(f"{_INTRO}\n")

    try:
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
            response = await pipeline.run(text)
            print(f"assistant> {response}\n")
    finally:
        container.bus.unsubscribe(route_sub)
        with contextlib.suppress(Exception):
            pipeline.stop()
    print("Bye.")
