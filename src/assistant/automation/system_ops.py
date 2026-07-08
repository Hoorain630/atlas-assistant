"""Facade over the OS automation backends.

Every function is a synchronous, blocking call meant to run on the
:class:`~assistant.automation.executor.SystemExecutor` thread. Backends are
imported lazily so this module (and the plugins built on it) import cleanly
on any machine; a missing backend raises ``AutomationError(kind=
"backend_missing")`` with the pip name. Backend exceptions are mapped to
categorized :class:`AutomationError`s - callers never see a raw
``pywintypes.error`` or ``FileNotFoundError``.
"""

from __future__ import annotations

import importlib
import shutil
import subprocess
import webbrowser
from pathlib import Path
from types import ModuleType
from typing import Any

from assistant.automation.errors import AutomationError

# Characters that would let an app name reach through to a shell if a backend
# ever mishandled it. We never use shell=True, but reject them defensively.
_SHELL_METACHARACTERS = frozenset(";&|<>`$\n\r")


def _imp(module: str, pip: str) -> ModuleType:
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise AutomationError(
            f"the '{pip}' backend is not installed (pip install {pip})",
            kind="backend_missing",
        ) from exc


def _win32() -> tuple[Any, Any, Any]:
    """Return ``(win32gui, win32con, win32process)`` or a backend_missing error."""
    return (
        _imp("win32gui", "pywin32"),
        _imp("win32con", "pywin32"),
        _imp("win32process", "pywin32"),
    )


# -- applications -------------------------------------------------------------


def launch_app(name: str) -> str:
    """Launch an application by name, path, or file/URL association.

    Tries, in order: an existing filesystem path, a PATH executable
    (``name`` / ``name.exe``), then the shell file-association launcher
    (``os.startfile``) for registered apps, documents, and store/game URIs.
    """
    name = name.strip()
    if not name:
        raise AutomationError("no application name given", kind="invalid_input")
    if _SHELL_METACHARACTERS & set(name):
        raise AutomationError("application name contains illegal characters", kind="invalid_input")

    path = Path(name)
    if path.exists():
        _startfile(str(path))
        return f"launched '{path.name}'"

    for candidate in (name, f"{name}.exe"):
        resolved = shutil.which(candidate)
        if resolved:
            try:
                proc = subprocess.Popen([resolved])  # list form: no shell, no injection
            except OSError as exc:
                raise AutomationError(f"could not start '{name}': {exc}") from exc
            return f"launched '{candidate}' (pid {proc.pid})"

    # Last resort: file-association / app-protocol launcher.
    _startfile(name)
    return f"launched '{name}'"


def _startfile(target: str) -> None:
    import os

    startfile = getattr(os, "startfile", None)
    if startfile is None:
        raise AutomationError("launching by association requires Windows", kind="unsupported")
    try:
        startfile(target)
    except FileNotFoundError as exc:
        raise AutomationError(f"application '{target}' was not found", kind="not_found") from exc
    except OSError as exc:
        raise AutomationError(f"could not launch '{target}': {exc}") from exc


def close_app(query: str) -> int:
    """Gracefully close visible windows whose title matches *query* (WM_CLOSE).

    Returns the number of windows asked to close. Graceful (not force-kill):
    apps with unsaved work will prompt the user as usual.
    """
    win32gui, win32con, _ = _win32()
    matches = _matching_windows(win32gui, query)
    if not matches:
        raise AutomationError(f"no open window matches '{query}'", kind="not_found")
    for hwnd, _title in matches:
        try:
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        except Exception as exc:  # pragma: no cover - backend-specific
            raise AutomationError(f"could not close '{query}': {exc}") from exc
    return len(matches)


# -- windows ------------------------------------------------------------------


def list_windows() -> list[str]:
    """Titles of all visible top-level windows, in Z-order."""
    win32gui, _, _ = _win32()
    return [title for _hwnd, title in _visible_windows(win32gui)]


def focus_window(query: str) -> str:
    """Bring the first window matching *query* to the foreground."""
    win32gui, win32con, _ = _win32()
    hwnd, title = _first_match(win32gui, query)
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
    except Exception as exc:
        # SetForegroundWindow fails under Windows' foreground lock unless we
        # own the active window - report it as a permission problem, not a crash.
        raise AutomationError(
            f"the OS refused to focus '{title}': {exc}", kind="permission_denied"
        ) from exc
    return title


def set_window_state(query: str, state: str) -> str:
    """Minimize, maximize, or restore the first window matching *query*."""
    win32gui, win32con, _ = _win32()
    commands = {
        "minimize": win32con.SW_MINIMIZE,
        "maximize": win32con.SW_MAXIMIZE,
        "restore": win32con.SW_RESTORE,
    }
    if state not in commands:
        raise AutomationError(f"unknown window state '{state}'", kind="invalid_input")
    hwnd, title = _first_match(win32gui, query)
    try:
        win32gui.ShowWindow(hwnd, commands[state])
    except Exception as exc:  # pragma: no cover - backend-specific
        raise AutomationError(f"could not {state} '{title}': {exc}") from exc
    return title


def _visible_windows(win32gui: Any) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []

    def _collect(hwnd: int, _extra: object) -> bool:
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title:
                found.append((hwnd, title))
        return True

    win32gui.EnumWindows(_collect, None)
    return found


def _matching_windows(win32gui: Any, query: str) -> list[tuple[int, str]]:
    needle = query.strip().lower()
    if not needle:
        raise AutomationError("no window title given", kind="invalid_input")
    return [(h, t) for h, t in _visible_windows(win32gui) if needle in t.lower()]


def _first_match(win32gui: Any, query: str) -> tuple[int, str]:
    matches = _matching_windows(win32gui, query)
    if not matches:
        raise AutomationError(f"no open window matches '{query}'", kind="not_found")
    return matches[0]


# -- keyboard & mouse ---------------------------------------------------------


def type_text(text: str) -> None:
    """Type *text* character by character at the current focus."""
    pyautogui = _imp("pyautogui", "pyautogui")
    _guard_input(pyautogui, lambda: pyautogui.typewrite(text, interval=0.01))


def send_hotkey(keys: list[str]) -> None:
    """Press a key or key combination, e.g. ``["ctrl", "c"]`` or ``["enter"]``."""
    if not keys:
        raise AutomationError("no keys given", kind="invalid_input")
    pyautogui = _imp("pyautogui", "pyautogui")
    if len(keys) == 1:
        _guard_input(pyautogui, lambda: pyautogui.press(keys[0]))
    else:
        _guard_input(pyautogui, lambda: pyautogui.hotkey(*keys))


def click(x: int, y: int, button: str = "left", clicks: int = 1) -> None:
    """Click *clicks* times with *button* at screen coordinates ``(x, y)``."""
    if button not in ("left", "right", "middle"):
        raise AutomationError(f"unknown mouse button '{button}'", kind="invalid_input")
    pyautogui = _imp("pyautogui", "pyautogui")
    _guard_input(pyautogui, lambda: pyautogui.click(x=x, y=y, clicks=clicks, button=button))


def move_mouse(x: int, y: int) -> None:
    """Move the mouse to screen coordinates ``(x, y)``."""
    pyautogui = _imp("pyautogui", "pyautogui")
    _guard_input(pyautogui, lambda: pyautogui.moveTo(x, y))


def click_image(image_path: str, button: str = "left", confidence: float = 0.9) -> tuple[int, int]:
    """Locate an on-screen element from a template image and click its center.

    A basic form of "click on a detected element" via template matching
    (needs opencv for the confidence threshold). Raises ``not_found`` when
    the element is not on screen.
    """
    if not Path(image_path).exists():
        raise AutomationError(f"template image '{image_path}' not found", kind="invalid_input")
    pyautogui = _imp("pyautogui", "pyautogui")
    try:
        location = pyautogui.locateCenterOnScreen(image_path, confidence=confidence)
    except Exception as exc:  # opencv missing, or screen-grab failure
        raise AutomationError(f"could not search the screen: {exc}") from exc
    if location is None:
        raise AutomationError(
            f"'{Path(image_path).name}' is not visible on screen", kind="not_found"
        )
    point = (int(location[0]), int(location[1]))
    _guard_input(pyautogui, lambda: pyautogui.click(x=point[0], y=point[1], button=button))
    return point


def _guard_input(pyautogui: Any, action: Any) -> None:
    try:
        action()
    except Exception as exc:  # e.g. pyautogui FailSafeException
        if type(exc).__name__ == "FailSafeException":
            raise AutomationError(
                "input aborted by the fail-safe (mouse moved to a screen corner)",
                kind="permission_denied",
            ) from exc
        raise AutomationError(f"input synthesis failed: {exc}") from exc


# -- clipboard ----------------------------------------------------------------


def get_clipboard() -> str:
    pyperclip = _imp("pyperclip", "pyperclip")
    try:
        return str(pyperclip.paste())
    except Exception as exc:
        raise AutomationError(f"could not read the clipboard: {exc}") from exc


def set_clipboard(text: str) -> None:
    pyperclip = _imp("pyperclip", "pyperclip")
    try:
        pyperclip.copy(text)
    except Exception as exc:
        raise AutomationError(f"could not write the clipboard: {exc}") from exc


# -- volume -------------------------------------------------------------------


def _endpoint_volume() -> Any:
    pycaw = _imp("pycaw.pycaw", "pycaw")
    try:
        # pycaw's AudioDevice exposes the IAudioEndpointVolume interface directly.
        return pycaw.AudioUtilities.GetSpeakers().EndpointVolume
    except Exception as exc:
        raise AutomationError(f"could not access the audio device: {exc}") from exc


def get_volume() -> int:
    """Master output volume as a 0-100 percentage."""
    volume = _endpoint_volume()
    return round(float(volume.GetMasterVolumeLevelScalar()) * 100)


def set_volume(percent: int) -> None:
    if not 0 <= percent <= 100:
        raise AutomationError("volume must be between 0 and 100", kind="invalid_input")
    volume = _endpoint_volume()
    volume.SetMasterVolumeLevelScalar(percent / 100.0, None)


def set_mute(muted: bool) -> None:
    volume = _endpoint_volume()
    volume.SetMute(1 if muted else 0, None)


# -- brightness ---------------------------------------------------------------


def get_brightness() -> int:
    """Primary display brightness as a 0-100 percentage."""
    sbc = _imp("screen_brightness_control", "screen-brightness-control")
    try:
        values = sbc.get_brightness()
    except Exception as exc:
        raise AutomationError(f"could not read brightness: {exc}", kind="unsupported") from exc
    if not values:
        raise AutomationError("no display reported a brightness level", kind="unsupported")
    return int(values[0])


def set_brightness(percent: int) -> None:
    if not 0 <= percent <= 100:
        raise AutomationError("brightness must be between 0 and 100", kind="invalid_input")
    sbc = _imp("screen_brightness_control", "screen-brightness-control")
    try:
        sbc.set_brightness(percent)
    except Exception as exc:
        raise AutomationError(f"could not set brightness: {exc}", kind="unsupported") from exc


# -- notifications ------------------------------------------------------------


def show_notification(title: str, message: str) -> None:
    """Show a Windows toast notification."""
    toasts = _imp("windows_toasts", "windows-toasts")
    try:
        toaster = toasts.WindowsToaster("Atlas")
        toast = toasts.Toast()
        toast.text_fields = [title, message]
        toaster.show_toast(toast)
    except Exception as exc:
        raise AutomationError(f"could not show the notification: {exc}") from exc


# -- screenshots --------------------------------------------------------------


def capture_screenshot(path: str, region: tuple[int, int, int, int] | None = None) -> str:
    """Save a PNG of the full primary screen, or a ``(left, top, width, height)`` region."""
    mss = _imp("mss", "mss")
    tools = _imp("mss.tools", "mss")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    try:
        with mss.mss() as sct:
            if region is None:
                monitor = sct.monitors[1]  # [1] = primary; [0] = all monitors combined
            else:
                left, top, width, height = region
                if width <= 0 or height <= 0:
                    raise AutomationError(
                        "region width/height must be positive", kind="invalid_input"
                    )
                monitor = {"left": left, "top": top, "width": width, "height": height}
            shot = sct.grab(monitor)
            tools.to_png(shot.rgb, shot.size, output=path)
    except AutomationError:
        raise
    except Exception as exc:
        raise AutomationError(f"could not capture the screen: {exc}") from exc
    return path


def capture_screenshot_bytes(region: tuple[int, int, int, int] | None = None) -> bytes:
    """Capture the screen (or a region) and return PNG bytes, no temp file."""
    mss = _imp("mss", "mss")
    tools = _imp("mss.tools", "mss")
    try:
        with mss.mss() as sct:
            if region is None:
                monitor = sct.monitors[1]
            else:
                left, top, width, height = region
                if width <= 0 or height <= 0:
                    raise AutomationError(
                        "region width/height must be positive", kind="invalid_input"
                    )
                monitor = {"left": left, "top": top, "width": width, "height": height}
            shot = sct.grab(monitor)
            png: bytes = tools.to_png(shot.rgb, shot.size)  # output=None -> returns bytes
    except AutomationError:
        raise
    except Exception as exc:
        raise AutomationError(f"could not capture the screen: {exc}") from exc
    return png


# -- web ----------------------------------------------------------------------


def open_url(url: str) -> None:
    """Open *url* in the default browser (``http``/``https`` only)."""
    url = url.strip()
    lowered = url.lower()
    if not (lowered.startswith("http://") or lowered.startswith("https://")):
        raise AutomationError("only http(s) URLs may be opened", kind="invalid_input")
    try:
        opened = webbrowser.open(url)
    except Exception as exc:
        raise AutomationError(f"could not open the browser: {exc}") from exc
    if not opened:
        raise AutomationError("no default browser is available", kind="not_found")
