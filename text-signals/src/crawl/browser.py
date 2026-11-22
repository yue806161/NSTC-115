"""Playwright-based browser fetch for block_js sites."""

import asyncio
import re
from contextlib import asynccontextmanager

from playwright.async_api import Browser, Page, async_playwright

from .sites import SiteStrategy


class BrowserPool:
    """Reusable browser context pool for batch operations."""

    def __init__(self, max_contexts: int = 3):
        self._pw = None
        self._browser: Browser | None = None
        self._max = max_contexts
        self._sem = asyncio.Semaphore(max_contexts)

    async def start(self):
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=True)

    async def stop(self):
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    @asynccontextmanager
    async def page(self):
        async with self._sem:
            ctx = await self._browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
            )
            try:
                pg = await ctx.new_page()
                try:
                    yield pg
                finally:
                    await pg.close()
            finally:
                await ctx.close()

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *_):
        await self.stop()


def _build_route_patterns(strategy: SiteStrategy) -> list[str]:
    """Convert BPC block_regex to Playwright route glob patterns."""
    if not strategy.block_regex:
        return []
    regex_str = strategy.block_regex
    patterns = []
    for part in re.split(r"\|", regex_str):
        part = part.strip().strip("()")
        glob = _regex_to_glob(part)
        if glob:
            patterns.append(glob)
    if not patterns:
        patterns.append(f"**/*{strategy.domain}*paywall*")
    return patterns


def _regex_to_glob(regex_part: str) -> str:
    """Best-effort convert a simple regex fragment to a glob pattern."""
    s = regex_part.replace("\\.", ".").replace("\\/", "/")
    s = re.sub(r"\.\+", "*", s)
    s = re.sub(r"\.\*", "*", s)
    s = re.sub(r"\([^)]*\)", "*", s)
    s = re.sub(r"\[[^\]]*\]", "?", s)
    s = re.sub(r"[\\^$]", "", s)
    if not s or s == "*":
        return ""
    if not s.startswith("*"):
        s = "**/" + s
    if not s.endswith("*"):
        s = s + "*"
    return s


async def extract_article_dom(page: Page) -> dict | None:
    """Extract article content directly from page DOM. More reliable than trafilatura for JS-rendered pages."""
    return await page.evaluate("""() => {
        // Find main article container
        const selectors = [
            'article[data-body-id]', 'article .article-body', 'article .story-body',
            '.article__body', '.post-content', '.entry-content',
            '[data-component="body"]', '.story-text', '.article-text',
            'article'
        ];
        let container = null;
        for (const sel of selectors) {
            container = document.querySelector(sel);
            if (container && container.innerText.length > 200) break;
        }
        if (!container) return null;

        // Extract paragraphs
        const paragraphs = [];
        container.querySelectorAll('p').forEach(p => {
            const text = p.innerText.trim();
            if (text.length > 20) paragraphs.push(text);
        });

        // Extract images
        const images = [];
        container.querySelectorAll('img[src]').forEach(img => {
            const src = img.src;
            if (src && !src.includes('pixel') && !src.includes('tracking') && !src.includes('logo') && !src.includes('icon')) {
                const alt = img.alt || '';
                images.push({src, alt});
            }
        });

        // Title
        const title = document.querySelector('h1')?.innerText?.trim() || document.title.split('|')[0].trim();

        const text = paragraphs.join('\\n\\n');
        if (text.length < 100) return null;

        return {title, text, images, paragraph_count: paragraphs.length};
    }""")
