"""SystemExecutor tests: runs on its own thread, propagates results/errors."""

from __future__ import annotations

import threading

import pytest

from assistant.automation.executor import (
    SystemExecutor,
    get_system_executor,
    shutdown_system_executor,
)


def _raise() -> None:
    raise ValueError("boom")


async def test_runs_callable_on_a_separate_thread() -> None:
    executor = SystemExecutor()
    try:
        main_thread = threading.get_ident()
        worker_thread = await executor.run(threading.get_ident)
        assert worker_thread != main_thread
        assert await executor.run(lambda: 2 + 3) == 5
    finally:
        executor.shutdown()


async def test_serializes_on_one_thread() -> None:
    executor = SystemExecutor()
    try:
        first = await executor.run(threading.get_ident)
        second = await executor.run(threading.get_ident)
        assert first == second  # the same single worker thread every time
    finally:
        executor.shutdown()


async def test_propagates_exceptions_to_caller() -> None:
    executor = SystemExecutor()
    try:
        with pytest.raises(ValueError, match="boom"):
            await executor.run(_raise)
        # Executor survives a failed task and keeps working.
        assert await executor.run(lambda: "ok") == "ok"
    finally:
        executor.shutdown()


def test_shutdown_is_idempotent_even_if_never_started() -> None:
    executor = SystemExecutor()
    executor.shutdown()
    executor.shutdown()  # must not raise


async def test_run_after_shutdown_raises() -> None:
    executor = SystemExecutor()
    executor.shutdown()
    with pytest.raises(RuntimeError, match="closed"):
        await executor.run(lambda: 1)


def test_singleton_is_shared_and_replaced_after_shutdown() -> None:
    first = get_system_executor()
    assert get_system_executor() is first
    shutdown_system_executor()
    second = get_system_executor()
    assert second is not first
    shutdown_system_executor()
