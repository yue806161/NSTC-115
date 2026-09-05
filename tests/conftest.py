from pathlib import Path

import pytest

SITES_JS_SAMPLE = """
var defaultSites = {
    "Financial Times": {
        "domain": "ft.com",
        "useragent": "googlebot",
        "allow_cookies": true,
        "block_regex": /piano\\.io|tinypass/
    },
    "Reuters": {
        "domain": "reuters.com",
        "block_regex": /piano\\.io/
    },
    "Custom UA Site": {
        "domain": "customua.com",
        "useragent_custom": "MyCustomBot/1.0"
    },
    "Archive Site": {
        "domain": "archivesite.com",
        "cs_dompurify": true
    },
    "Cookie Site": {
        "domain": "cookiesite.com",
        "allow_cookies": true
    },
    "###News Group": {
        "domain": "###newsgroup",
        "group": ["nytimes.com", "wsj.com"],
        "referer": "google"
    }
};
"""


@pytest.fixture
def sites_js_file(tmp_path: Path) -> Path:
    p = tmp_path / "sites.js"
    p.write_text(SITES_JS_SAMPLE, encoding="utf-8")
    return p


@pytest.fixture
def mongo_collection():
    """In-memory fake MongoDB collection (mongomock) -- never touches a real
    MongoDB server, mirroring the project's existing rule that tests don't
    hit real network or shared state."""
    import mongomock

    client = mongomock.MongoClient()
    collection = client["test_db"]["fetched_articles"]
    collection.create_index("url", unique=True)
    return collection


@pytest.fixture
def no_brave_key(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)


@pytest.fixture
def brave_key(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "test-key-123")
    return "test-key-123"


def make_rss(items: list[tuple[str, str]]) -> str:
    """Build a minimal RSS 2.0 document from (title, link) pairs."""
    entries = "".join(f"<item><title>{t}</title><link>{link}</link></item>" for t, link in items)
    return f"<?xml version='1.0'?><rss version='2.0'><channel>{entries}</channel></rss>"


def make_sitemap(locs: list[str]) -> str:
    entries = "".join(f"<url><loc>{loc}</loc></url>" for loc in locs)
    return f"<?xml version='1.0'?><urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>{entries}</urlset>"


# --- Fake Playwright test doubles (no real browser is ever launched in tests) ---


class FakePage:
    def __init__(self, fail_goto: bool = False):
        self.closed = False
        self._fail_goto = fail_goto

    async def close(self):
        self.closed = True

    async def route(self, pattern, handler):
        pass

    async def set_extra_http_headers(self, headers):
        pass

    async def goto(self, *a, **k):
        if self._fail_goto:
            raise RuntimeError("goto failed")
        return None

    async def wait_for_timeout(self, ms):
        pass

    async def wait_for_selector(self, *a, **k):
        pass

    async def evaluate(self, *a, **k):
        return []

    async def content(self):
        return "<html><article><p>" + "x" * 600 + "</p></article></html>"


class FakeContext:
    def __init__(self, fail_new_page: bool = False, page_kwargs: dict | None = None):
        self.closed = False
        self._fail_new_page = fail_new_page
        self._page_kwargs = page_kwargs or {}

    async def new_page(self):
        if self._fail_new_page:
            raise RuntimeError("new_page failed")
        return FakePage(**self._page_kwargs)

    async def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self, fail_new_page: bool = False, page_kwargs: dict | None = None):
        self.closed = False
        self.contexts: list[FakeContext] = []
        self._fail_new_page = fail_new_page
        self._page_kwargs = page_kwargs or {}

    async def new_context(self, **kwargs):
        ctx = FakeContext(fail_new_page=self._fail_new_page, page_kwargs=self._page_kwargs)
        self.contexts.append(ctx)
        return ctx

    async def close(self):
        self.closed = True


class _FakeChromium:
    def __init__(self, browser: FakeBrowser):
        self._browser = browser

    async def launch(self, headless=True):
        return self._browser


class FakePlaywright:
    def __init__(self, browser: FakeBrowser):
        self.chromium = _FakeChromium(browser)
        self.stopped = False

    async def stop(self):
        self.stopped = True


class FakeAsyncPlaywrightFactory:
    """Drop-in replacement for playwright.async_api.async_playwright()."""

    def __init__(self, pw: FakePlaywright):
        self._pw = pw

    def __call__(self):
        return self

    async def start(self):
        return self._pw


@pytest.fixture
def fake_browser_factory():
    def _make(fail_new_page: bool = False, fail_goto: bool = False):
        browser = FakeBrowser(fail_new_page=fail_new_page, page_kwargs={"fail_goto": fail_goto})
        pw = FakePlaywright(browser)
        factory = FakeAsyncPlaywrightFactory(pw)
        return factory, pw, browser

    return _make
