"""The dedicated STA worker thread all automation runs on.

pywin32/pycaw COM objects require a COM-initialized thread, and running
every OS call on a *single* serialized thread prevents keyboard/mouse
actions from interleaving. Plugins submit blocking callables via
:meth:`SystemExecutor.run` and ``await`` the result on the event loop.

The executor is a lazily-started daemon thread exposed as a process-wide
singleton (:func:`get_system_executor`); the composition root shuts it
down (:func:`shutdown_system_executor`).
"""

from __future__ import annotations

import asyncio
import queue
import threading
from collections.abc import Callable
from typing import Protocol, TypeVar, runtime_checkable

from loguru import logger

T = TypeVar("T")

_Task = tuple[Callable[[], object], asyncio.AbstractEventLoop, "asyncio.Future[object]"]


@runtime_checkable
class CommandRunner(Protocol):
    """Runs a blocking callable somewhere safe and returns its result."""

    async def run(self, fn: Callable[[], T]) -> T: ...


class SystemExecutor:
    """Serializes blocking OS/COM calls onto one COM-initialized thread."""

    def __init__(self) -> None:
        self._tasks: queue.SimpleQueue[_Task | None] = queue.SimpleQueue()
        self._thread = threading.Thread(
            target=self._worker, name="system-automation", daemon=True
        )
        self._lock = threading.Lock()
        self._started = False
        self._closed = False

    async def run(self, fn: Callable[[], T]) -> T:
        """Execute *fn* on the STA thread and return its result.

        Exceptions raised by *fn* propagate to the caller unchanged.
        """
        self._ensure_started()
        loop = asyncio.get_running_loop()
        future: asyncio.Future[object] = loop.create_future()
        self._tasks.put((fn, loop, future))
        result = await future
        return result  # type: ignore[return-value]

    def shutdown(self) -> None:
        """Stop the worker thread, waiting briefly for in-flight work. Idempotent."""
        with self._lock:
            already = self._closed or not self._started
            self._closed = True
        if already:
            return
        self._tasks.put(None)
        self._thread.join(timeout=5)

    def _ensure_started(self) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("SystemExecutor is closed")
            if not self._started:
                self._thread.start()
                self._started = True

    def _worker(self) -> None:
        com_ready = _com_initialize()
        try:
            while True:
                task = self._tasks.get()
                if task is None:
                    return
                fn, loop, future = task
                try:
                    value = fn()
                except BaseException as exc:  # deliver *every* failure to the caller
                    loop.call_soon_threadsafe(_resolve, future, None, exc)
                else:
                    loop.call_soon_threadsafe(_resolve, future, value, None)
        finally:
            if com_ready:
                _com_uninitialize()


def _resolve(
    future: asyncio.Future[object], value: object, exc: BaseException | None
) -> None:
    if future.cancelled():  # caller gave up; nothing to deliver to
        return
    if exc is not None:
        future.set_exception(exc)
    else:
        future.set_result(value)


def _com_initialize() -> bool:
    try:
        import pythoncom
    except ImportError:
        return False  # not on Windows / pywin32 absent - callers that need COM will report it
    try:
        pythoncom.CoInitialize()  # single-threaded apartment
        return True
    except Exception:  # pragma: no cover - environment-dependent
        logger.debug("COM init failed on the automation thread", exc_info=True)
        return False


def _com_uninitialize() -> None:
    try:
        import pythoncom

        pythoncom.CoUninitialize()
    except Exception:  # pragma: no cover - best effort
        logger.debug("COM uninit failed on the automation thread", exc_info=True)


_executor: SystemExecutor | None = None
_executor_lock = threading.Lock()


def get_system_executor() -> SystemExecutor:
    """The shared automation executor (constructed on first use; no thread yet)."""
    global _executor
    with _executor_lock:
        if _executor is None:
            _executor = SystemExecutor()
        return _executor


def shutdown_system_executor() -> None:
    """Shut down and clear the shared executor. Idempotent; safe if never started."""
    global _executor
    with _executor_lock:
        executor, _executor = _executor, None
    if executor is not None:
        executor.shutdown()
