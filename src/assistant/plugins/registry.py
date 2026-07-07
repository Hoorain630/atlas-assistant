"""The plugin registry: registration, tool-spec export, and safe dispatch.

LLM tool calls are routed here - this is the safety chokepoint. Dispatch
is a direct call (tool calls need answers; the bus contract forbids
request/response emulation); every execution publishes ``PluginExecution*``
events on the bus and lands in the audit log.

Enforcement, in order and fail-closed:

1. Permission policy - checked twice: plugins the policy forbids are never
   advertised as tools, and a call that arrives anyway is refused.
2. Confirmation - ``confirm``/``dangerous`` risk pauses for an explicit
   approval; no channel, a timeout, or an error all mean **deny**.
3. Execution timeout and exception isolation.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import Mapping
from time import perf_counter
from typing import Any

from loguru import logger

from assistant.core.bus import EventBus
from assistant.core.errors import EventBusError
from assistant.llm.types import ChatMessage, ToolCall, ToolSpec
from assistant.plugins.api import Plugin, Risk
from assistant.plugins.events import (
    PluginExecutionBlocked,
    PluginExecutionCompleted,
    PluginExecutionFailed,
    PluginExecutionStarted,
)
from assistant.security.audit import AuditLog
from assistant.security.confirm import ConfirmationProvider, ConfirmationRequest
from assistant.security.policy import PermissionPolicy

_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_PREVIEW_CHARS = 160

_EVENT = "plugin.execute"


class PluginRegistry:
    """Holds registered plugins and executes tool calls against them."""

    def __init__(
        self,
        *,
        bus: EventBus,
        timeout_seconds: float = 30.0,
        policy: PermissionPolicy | None = None,
        audit: AuditLog | None = None,
        confirm_timeout_seconds: float = 60.0,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._bus = bus
        self._timeout = timeout_seconds
        self._policy = policy if policy is not None else PermissionPolicy()
        self._audit = audit
        self._confirm_timeout = confirm_timeout_seconds
        self._confirmer: ConfirmationProvider | None = None
        self._plugins: dict[str, Plugin] = {}

    def set_confirmer(self, confirmer: ConfirmationProvider | None) -> None:
        """Attach the UI channel that approves risky actions.

        Without one, every ``confirm``/``dangerous`` action is denied.
        """
        self._confirmer = confirmer

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._plugins)

    def get(self, name: str) -> Plugin | None:
        return self._plugins.get(name)

    def register(self, plugin: Plugin) -> None:
        """Add a plugin, validating its metadata and schema.

        Raises:
            ValueError: Invalid name, duplicate name, or non-object schema.
        """
        metadata = plugin.metadata
        if not _NAME_PATTERN.match(metadata.name):
            raise ValueError(
                f"plugin name {metadata.name!r} must be snake_case ([a-z][a-z0-9_]*)"
            )
        if metadata.name in self._plugins:
            raise ValueError(f"a plugin named {metadata.name!r} is already registered")
        if not isinstance(plugin.parameters, Mapping) or plugin.parameters.get("type") != "object":
            raise ValueError(
                f"plugin {metadata.name!r} parameters must be a JSON Schema object"
            )
        self._plugins[metadata.name] = plugin
        logger.debug(
            "Registered plugin '{}' v{} (risk={}, permissions={})",
            metadata.name,
            metadata.version,
            metadata.risk,
            list(metadata.permissions) or "none",
        )

    def tool_specs(self) -> tuple[ToolSpec, ...]:
        """Registered plugins as LLM tool definitions.

        Least privilege: plugins the permission policy forbids are not
        advertised at all - the model never learns they exist.
        """
        return tuple(
            ToolSpec(
                name=plugin.metadata.name,
                description=plugin.metadata.description,
                parameters=plugin.parameters,
            )
            for plugin in self._plugins.values()
            if self._policy.check(plugin.metadata.permissions).allowed
        )

    async def execute(self, call: ToolCall) -> ChatMessage:
        """Run one tool call through the safety gauntlet.

        Always returns a tool-result message: policy blocks, denied
        confirmations, plugin exceptions, and timeouts all become
        ``"ERROR: ..."`` results the model can react to. Every attempt is
        audited, whether or not it ran.
        """
        plugin = self._plugins.get(call.name)
        # Per-action risk: a mixed-risk plugin (e.g. files: search is safe,
        # delete is dangerous) resolves the risk of *this* call. Fail-closed.
        risk = (
            self._effective_risk(plugin, call.arguments) if plugin is not None else "safe"
        )
        await self._publish(
            PluginExecutionStarted(
                plugin=call.name,
                call_id=call.id,
                risk=risk,
                arguments_preview=_preview(json.dumps(dict(call.arguments))),
            )
        )

        if plugin is None:
            known = ", ".join(sorted(self._plugins)) or "(none)"
            text = f"ERROR: unknown tool '{call.name}'; available tools: {known}"
            await self._report_failure(call, text, timed_out=False)
            await self._record(call, decision="unknown_tool", outcome="error", detail=text)
            return ChatMessage.tool_result(call.id, text)

        # Gate 1: permission policy (re-checked here even though forbidden
        # plugins are never advertised - the model may hallucinate a call).
        decision = self._policy.check(plugin.metadata.permissions)
        if not decision.allowed:
            text = (
                f"ERROR: tool '{call.name}' is blocked by the security policy "
                f"({decision.reason})"
            )
            logger.warning("Blocked tool call '{}': {}", call.name, decision.reason)
            await self._publish(
                PluginExecutionBlocked(plugin=call.name, call_id=call.id, reason=decision.reason)
            )
            await self._record(
                call, decision="blocked", outcome="blocked", detail=decision.reason
            )
            return ChatMessage.tool_result(call.id, text)

        # Gate 2: explicit confirmation for risky actions. Fail-closed.
        confirmed_by: str | None = None
        if risk in ("confirm", "dangerous"):
            approved, denial = await self._request_confirmation(call, risk)
            if not approved:
                text = (
                    f"ERROR: tool '{call.name}' requires user confirmation "
                    f"and was not approved ({denial.replace('_', ' ')})"
                )
                logger.warning("Unconfirmed tool call '{}': {}", call.name, denial)
                await self._publish(
                    PluginExecutionBlocked(plugin=call.name, call_id=call.id, reason=denial)
                )
                await self._record(call, decision=denial, outcome="blocked", detail=text)
                return ChatMessage.tool_result(call.id, text)
            confirmed_by = "user"

        # Gate 3: bounded, exception-isolated execution.
        started = perf_counter()
        try:
            text = await asyncio.wait_for(plugin.execute(call.arguments), self._timeout)
        except TimeoutError:
            text = f"ERROR: tool '{call.name}' timed out after {self._timeout:g}s"
            await self._report_failure(call, text, timed_out=True)
            await self._record(
                call, decision="allowed", outcome="timeout", confirmed_by=confirmed_by, detail=text
            )
            return ChatMessage.tool_result(call.id, text)
        except Exception as exc:
            logger.opt(exception=True).error("Plugin '{}' raised on execute", call.name)
            text = f"ERROR: tool '{call.name}' failed: {exc}"
            await self._report_failure(call, text, timed_out=False)
            await self._record(
                call, decision="allowed", outcome="error", confirmed_by=confirmed_by, detail=text
            )
            return ChatMessage.tool_result(call.id, text)

        duration_ms = int((perf_counter() - started) * 1000)
        await self._publish(
            PluginExecutionCompleted(
                plugin=call.name,
                call_id=call.id,
                duration_ms=duration_ms,
                result_preview=_preview(text),
            )
        )
        await self._record(
            call,
            decision="allowed",
            outcome="completed",
            confirmed_by=confirmed_by,
            duration_ms=duration_ms,
            detail=_preview(text),
        )
        logger.debug("Plugin '{}' completed in {}ms", call.name, duration_ms)
        return ChatMessage.tool_result(call.id, text)

    def _effective_risk(self, plugin: Plugin, arguments: Mapping[str, Any]) -> Risk:
        """Risk of one specific call.

        A plugin may expose ``risk_for(arguments) -> Risk`` for per-action
        risk; otherwise its ``metadata.risk`` applies. Fail-closed: anything
        unexpected (a raising or invalid ``risk_for``) is treated as
        ``dangerous`` so it can never silently skip confirmation.
        """
        risk_for = getattr(plugin, "risk_for", None)
        if not callable(risk_for):
            return plugin.metadata.risk
        try:
            resolved = risk_for(arguments)
        except Exception:
            logger.opt(exception=True).error(
                "risk_for() raised for '{}'; treating as dangerous", plugin.metadata.name
            )
            return "dangerous"
        if resolved in ("safe", "confirm", "dangerous"):
            return resolved  # type: ignore[no-any-return]
        logger.error(
            "risk_for() returned {!r} for '{}'; treating as dangerous",
            resolved,
            plugin.metadata.name,
        )
        return "dangerous"

    async def _request_confirmation(self, call: ToolCall, risk: str) -> tuple[bool, str]:
        """Ask the confirmation channel; every failure mode is a denial."""
        if self._confirmer is None:
            return False, "confirm_unavailable"
        request = ConfirmationRequest(
            action=call.name,
            risk=risk,  # type: ignore[arg-type]
            call_id=call.id,
            params_preview=_preview(json.dumps(dict(call.arguments))),
        )
        try:
            approved = await asyncio.wait_for(
                self._confirmer.confirm(request), self._confirm_timeout
            )
        except TimeoutError:
            return False, "confirm_timeout"
        except Exception:
            logger.opt(exception=True).warning("Confirmation channel failed; denying")
            return False, "confirm_channel_error"
        return (True, "") if approved else (False, "confirm_denied")

    async def _record(
        self,
        call: ToolCall,
        *,
        decision: str,
        outcome: str,
        confirmed_by: str | None = None,
        duration_ms: int | None = None,
        detail: str = "",
    ) -> None:
        if self._audit is None:
            return
        await self._audit.record(
            event=_EVENT,
            action=call.name,
            params=call.arguments,
            decision=decision,
            outcome=outcome,
            call_id=call.id,
            confirmed_by=confirmed_by,
            duration_ms=duration_ms,
            detail=detail,
        )

    async def aclose(self) -> None:
        """Release plugin resources (optional per-plugin ``aclose``). Idempotent."""
        plugins, self._plugins = dict(self._plugins), {}
        for name, plugin in plugins.items():
            closer = getattr(plugin, "aclose", None)
            if not callable(closer):
                continue
            try:
                await closer()
            except Exception:
                logger.opt(exception=True).warning("Plugin '{}' failed to close", name)

    async def _report_failure(self, call: ToolCall, error: str, *, timed_out: bool) -> None:
        logger.warning("Plugin call failed: {} ({})", call.name, error)
        await self._publish(
            PluginExecutionFailed(
                plugin=call.name, call_id=call.id, error=error, timed_out=timed_out
            )
        )

    async def _publish(self, event: Any) -> None:
        # Suppressed: shutdown may close the bus while a call is in flight.
        with contextlib.suppress(EventBusError):
            await self._bus.publish(event)


def _preview(text: str) -> str:
    text = text.replace("\n", " ")
    return text[:_PREVIEW_CHARS] + ("..." if len(text) > _PREVIEW_CHARS else "")
