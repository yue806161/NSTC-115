import pytest

import crawl.browser as browser_mod
from crawl.browser import BrowserPool, _build_route_patterns, _regex_to_glob
from crawl.sites import SiteStrategy


def test_build_route_patterns_from_block_regex():
    strategy = SiteStrategy(domain="ft.com", block_regex="piano\\.io|tinypass\\.com")
    patterns = _build_route_patterns(strategy)
    assert any("piano.io" in p for p in patterns)
    assert any("tinypass.com" in p for p in patterns)


def test_build_route_patterns_falls_back_when_no_usable_glob():
    strategy = SiteStrategy(domain="ft.com", block_regex="")
    assert _build_route_patterns(strategy) == []


def test_build_route_patterns_default_pattern_when_regex_yields_nothing():
    strategy = SiteStrategy(domain="ft.com", block_regex="^$")
    patterns = _build_route_patterns(strategy)
    assert patterns == ["**/*ft.com*paywall*"]


def test_regex_to_glob_converts_dot_and_wildcards():
    assert _regex_to_glob("piano\\.io") == "**/piano.io*"


def test_regex_to_glob_handles_groups_and_charclasses():
    # Group -> "*", char class -> "?"; result already starts with "*" so no
    # "**/" prefix is added, but a trailing "*" is appended.
    assert _regex_to_glob("(ads|tracking)[0-9]+") == "*?+*"


def test_regex_to_glob_empty_for_pure_wildcard():
    assert _regex_to_glob(".*") == ""


@pytest.mark.asyncio
async def test_browser_pool_start_and_stop(monkeypatch, fake_browser_factory):
    factory, pw, browser = fake_browser_factory()
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    pool = BrowserPool(max_contexts=2)
    await pool.start()
    assert pool._browser is browser
    await pool.stop()
    assert browser.closed is True
    assert pw.stopped is True


@pytest.mark.asyncio
async def test_browser_pool_page_closes_page_and_context_normally(monkeypatch, fake_browser_factory):
    factory, pw, browser = fake_browser_factory()
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    pool = BrowserPool(max_contexts=1)
    await pool.start()
    async with pool.page() as page:
        assert page.closed is False
    assert page.closed is True
    assert browser.contexts[0].closed is True
    await pool.stop()


@pytest.mark.asyncio
async def test_browser_pool_page_closes_context_even_if_new_page_fails(monkeypatch, fake_browser_factory):
    """Regression test for the context-leak fix: if new_page() raises, the
    already-created context must still be closed."""
    factory, pw, browser = fake_browser_factory(fail_new_page=True)
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    pool = BrowserPool(max_contexts=1)
    await pool.start()
    with pytest.raises(RuntimeError):
        async with pool.page():
            pass
    assert browser.contexts[0].closed is True
    await pool.stop()


@pytest.mark.asyncio
async def test_browser_pool_as_async_context_manager(monkeypatch, fake_browser_factory):
    factory, pw, browser = fake_browser_factory()
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    async with BrowserPool(max_contexts=1) as pool:
        assert pool._browser is browser
    assert browser.closed is True
