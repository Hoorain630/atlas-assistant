"""Vision plugin: OCR the screen and describe it with a vision model."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from assistant.automation import system_ops
from assistant.automation.errors import AutomationError
from assistant.automation.executor import CommandRunner, get_system_executor
from assistant.llm.errors import ProviderError
from assistant.llm.router import ModelRouter
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin
from assistant.vision.describe import describe_screen
from assistant.vision.ocr import OcrEngine, create_ocr_engine
from assistant.vision.region import pick_region

_REGION_KEYS = ("left", "top", "width", "height")


class VisionPlugin(AutomationPlugin):
    """Read text off the screen and answer 'what's on my screen?'."""

    metadata = PluginMetadata(
        name="vision",
        description=(
            "See the user's screen. action='describe' captures the screen "
            "and describes it using a vision model (pass 'instruction' to "
            "ask something specific); action='ocr' returns the text on "
            "screen. Target the whole screen (default), a region "
            "(left/top/width/height), pick=true to let the user drag-select "
            "a region, or, for 'ocr', an image file 'path'."
        ),
        permissions=("system.screen",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["describe", "ocr"]},
            "instruction": {
                "type": "string",
                "description": "What to focus on when describing ('describe').",
            },
            "path": {"type": "string", "description": "Image file to OCR ('ocr')."},
            "pick": {"type": "boolean", "description": "Let the user drag-select a region."},
            "left": {"type": "integer", "description": "Region left."},
            "top": {"type": "integer", "description": "Region top."},
            "width": {"type": "integer", "description": "Region width."},
            "height": {"type": "integer", "description": "Region height."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(
        self,
        runner: CommandRunner,
        *,
        ocr_engine: OcrEngine,
        router: ModelRouter,
        provider: str | None,
    ) -> None:
        super().__init__(runner)
        self._ocr = ocr_engine
        self._router = router
        self._provider = provider

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "describe":
            return await self._describe(arguments)
        if action == "ocr":
            return await self._ocr_action(arguments)
        return "ERROR: action must be 'describe' or 'ocr'"

    async def _describe(self, arguments: Mapping[str, Any]) -> str:
        region = await self._resolve_region(arguments)
        image = await self._runner.run(lambda: system_ops.capture_screenshot_bytes(region))
        ocr = await self._ocr.extract(image)
        instruction = str(arguments.get("instruction") or "Describe what is on my screen.")
        try:
            result = await describe_screen(
                self._router,
                image_png=image,
                ocr_text=ocr.text,
                instruction=instruction,
                provider=self._provider,
            )
        except ProviderError as exc:
            return f"ERROR: the vision model call failed: {exc}"
        return result.message.content

    async def _ocr_action(self, arguments: Mapping[str, Any]) -> str:
        path = arguments.get("path")
        if isinstance(path, str) and path.strip():
            image = _read_image_file(path.strip())
        else:
            region = await self._resolve_region(arguments)
            image = await self._runner.run(lambda: system_ops.capture_screenshot_bytes(region))
        ocr = await self._ocr.extract(image)
        if not ocr.text.strip():
            return "No text detected."
        return f"OCR text ({ocr.line_count} lines):\n{ocr.text}"

    async def _resolve_region(
        self, arguments: Mapping[str, Any]
    ) -> tuple[int, int, int, int] | None:
        if arguments.get("pick"):
            region = await asyncio.to_thread(pick_region)
            if region is None:
                raise AutomationError("region selection was cancelled", kind="invalid_input")
            return region
        present = [key for key in _REGION_KEYS if arguments.get(key) is not None]
        if not present:
            return None
        if len(present) != len(_REGION_KEYS):
            raise AutomationError(
                "a region needs all of left, top, width, height", kind="invalid_input"
            )
        return tuple(int(arguments[key]) for key in _REGION_KEYS)  # type: ignore[return-value]


def _read_image_file(path: str) -> bytes:
    image_path = Path(path).expanduser()
    if not image_path.exists():
        raise AutomationError(f"image not found: {path}", kind="not_found")
    try:
        return image_path.read_bytes()
    except OSError as exc:
        raise AutomationError(f"could not read {path}: {exc}") from exc


def create_plugin(services: PluginServices) -> Plugin:
    vision = services.settings.vision
    return VisionPlugin(
        get_system_executor(),
        ocr_engine=create_ocr_engine(vision.ocr_backend),
        router=services.llm,
        provider=vision.provider,
    )
