"""Interactive screen-region picker (tkinter, stdlib - no extra dependency).

Shows a full-screen translucent overlay; the user drags a rectangle and
releases to select, or presses Esc to cancel. Returns
``(left, top, width, height)`` or ``None`` if cancelled. The tk mainloop
owns its thread, so callers run this via ``asyncio.to_thread``.
"""

from __future__ import annotations

from typing import Any

from assistant.automation.errors import AutomationError

_MIN_SIZE = 4  # ignore stray clicks smaller than this


def normalize_region(
    x0: int, y0: int, x1: int, y1: int
) -> tuple[int, int, int, int] | None:
    """Turn two drag corners into ``(left, top, width, height)``; None if tiny."""
    left, top = min(x0, x1), min(y0, y1)
    width, height = abs(x1 - x0), abs(y1 - y0)
    if width < _MIN_SIZE or height < _MIN_SIZE:
        return None
    return (left, top, width, height)


def pick_region() -> tuple[int, int, int, int] | None:
    """Run the overlay and return the selected region, or None if cancelled."""
    try:
        import tkinter as tk
    except ImportError as exc:  # pragma: no cover - tkinter is stdlib but optional in some builds
        raise AutomationError("the region picker requires tkinter", kind="backend_missing") from exc

    selection: dict[str, int] = {}
    start: dict[str, int] = {}

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise AutomationError(
            "no display available for the region picker", kind="unsupported"
        ) from exc

    root.attributes("-fullscreen", True)
    root.attributes("-alpha", 0.25)
    root.attributes("-topmost", True)
    root.configure(bg="black", cursor="crosshair")
    canvas = tk.Canvas(root, highlightthickness=0, bg="black")
    canvas.pack(fill="both", expand=True)
    rect: list[int] = []

    def on_press(event: tk.Event[Any]) -> None:
        start["x"], start["y"] = event.x_root, event.y_root
        rect.append(
            canvas.create_rectangle(
                event.x, event.y, event.x, event.y, outline="red", width=2
            )
        )

    def on_drag(event: tk.Event[Any]) -> None:
        if rect:
            canvas.coords(rect[0], start["x"], start["y"], event.x_root, event.y_root)

    def on_release(event: tk.Event[Any]) -> None:
        selection["x0"], selection["y0"] = start.get("x", 0), start.get("y", 0)
        selection["x1"], selection["y1"] = event.x_root, event.y_root
        root.destroy()

    def on_cancel(_event: tk.Event[Any]) -> None:
        root.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", on_cancel)
    root.mainloop()

    if not selection:
        return None
    return normalize_region(
        selection["x0"], selection["y0"], selection["x1"], selection["y1"]
    )
