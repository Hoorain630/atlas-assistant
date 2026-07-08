"""Playwright-backed browser automation for multi-step tasks.

A single headless Chromium/context/page is launched lazily and reused across
actions, then torn down on close. It runs in a fresh, ephemeral context (no
access to the user's real browser profile or logged-in sessions), which keeps
the blast radius small. Missing library or un-installed browser binaries
surface as clean :class:`WebError`s.
"""

from __future__ import annotations

import contextlib
from typing import Any

from assistant.web.errors import WebError


class BrowserService:
    """Lazily-launched shared browser page with high-level actions."""

    def __init__(self, *, headless: bool = True) -> None:
        self._headless = headless
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None

    async def _page_ready(self) -> Any:
        if self._page is not None:
            return self._page
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise WebError(
                "browser automation needs playwright (the 'web' extra)", kind="backend_missing"
            ) from exc
        self._pw = await async_playwright().start()
        try:
            self._browser = await self._pw.chromium.launch(headless=self._headless)
        except Exception as exc:
            await self._teardown()
            raise WebError(
                f"could not launch Chromium ({exc}); run 'playwright install chromium'",
                kind="backend_missing",
            ) from exc
        self._context = await self._browser.new_context()
        self._page = await self._context.new_page()
        return self._page

    async def navigate(self, url: str) -> str:
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        page = await self._page_ready()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception as exc:
            raise WebError(f"could not open {url}: {exc}", kind="network") from exc
        return str(await page.title())

    async def read(self, *, max_chars: int = 6000) -> str:
        page = await self._require_page()
        text = await page.inner_text("body")
        return str(text)[:max_chars]

    async def click(self, target: str) -> str:
        page = await self._require_page()
        try:
            if _looks_like_selector(target):
                locator = page.locator(target)
            else:
                locator = page.get_by_text(target, exact=False)
            await locator.first.click(timeout=10000)
        except Exception as exc:
            raise WebError(f"could not click {target!r}: {exc}", kind="backend_error") from exc
        return f"clicked {target!r}"

    async def type_text(self, selector: str, text: str) -> str:
        page = await self._require_page()
        try:
            await page.fill(selector, text, timeout=10000)
        except Exception as exc:
            raise WebError(
                f"could not type into {selector!r}: {exc}", kind="backend_error"
            ) from exc
        return f"typed into {selector!r}"

    async def current_url(self) -> str:
        page = await self._require_page()
        return str(page.url)

    async def _require_page(self) -> Any:
        if self._page is None:
            raise WebError("no page open yet - navigate to a URL first", kind="invalid_input")
        return self._page

    async def aclose(self) -> None:
        await self._teardown()

    async def _teardown(self) -> None:
        for closer in (
            getattr(self._context, "close", None),
            getattr(self._browser, "close", None),
            getattr(self._pw, "stop", None),
        ):
            if closer is not None:
                with contextlib.suppress(Exception):
                    await closer()
        self._pw = self._browser = self._context = self._page = None


def _looks_like_selector(target: str) -> bool:
    return target.startswith((".", "#", "[")) or "=" in target or ">" in target
