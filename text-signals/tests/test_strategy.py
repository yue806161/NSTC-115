import httpx
import pytest
import respx

from crawl.sites import SiteStrategy
from crawl.strategy import (
    REFERER_GOOGLE,
    UA_BINGBOT,
    UA_FACEBOOKBOT,
    UA_GOOGLEBOT,
    UA_NORMAL,
    build_fallback_headers,
    build_headers,
    fetch_page,
    fetch_with_retries,
)

LONG_ARTICLE_HTML = (
    "<html><body><article>" + "<p>Paragraph with plenty of real words in it.</p>" * 10 + "</article></body></html>"
)


def test_build_headers_googlebot():
    s = SiteStrategy(domain="x.com", useragent="googlebot")
    headers = build_headers(s)
    assert headers["User-Agent"] == UA_GOOGLEBOT
    # No explicit referer strategy and a useragent is set -> no Referer added.
    assert "Referer" not in headers


def test_build_headers_bingbot():
    s = SiteStrategy(domain="x.com", useragent="bingbot")
    assert build_headers(s)["User-Agent"] == UA_BINGBOT


def test_build_headers_facebookbot():
    s = SiteStrategy(domain="x.com", useragent="facebook")
    assert build_headers(s)["User-Agent"] == UA_FACEBOOKBOT


def test_build_headers_custom_ua_wins():
    s = SiteStrategy(domain="x.com", useragent="googlebot", useragent_custom="MyBot/1.0")
    assert build_headers(s)["User-Agent"] == "MyBot/1.0"


def test_build_headers_default_ua_and_referer():
    s = SiteStrategy(domain="x.com")
    headers = build_headers(s)
    assert headers["User-Agent"] == UA_NORMAL
    assert headers["Referer"] == REFERER_GOOGLE


def test_build_headers_referer_twitter():
    s = SiteStrategy(domain="x.com", useragent="googlebot", referer="twitter")
    assert build_headers(s)["Referer"] == "https://t.co/"


def test_build_headers_random_ip_sets_xff():
    s = SiteStrategy(domain="x.com", random_ip="1")
    headers = build_headers(s)
    assert "X-Forwarded-For" in headers
    parts = headers["X-Forwarded-For"].split(".")
    assert len(parts) == 4


def test_build_fallback_headers():
    headers = build_fallback_headers()
    assert headers["User-Agent"] == UA_GOOGLEBOT
    assert headers["Referer"] == REFERER_GOOGLE


@pytest.mark.asyncio
@respx.mock
async def test_fetch_page_sends_strategy_headers():
    route = respx.get("https://example.com/a").mock(
        return_value=httpx.Response(200, text="hello")
    )
    strategy = SiteStrategy(domain="example.com", useragent="googlebot")
    html, status = await fetch_page("https://example.com/a", strategy)
    assert status == 200
    assert html == "hello"
    assert route.calls[0].request.headers["user-agent"] == UA_GOOGLEBOT


@pytest.mark.asyncio
@respx.mock
async def test_fetch_with_retries_succeeds_on_first_try():
    respx.get("https://example.com/a").mock(
        return_value=httpx.Response(200, text=LONG_ARTICLE_HTML)
    )
    html, status, dom_result = await fetch_with_retries(
        "https://example.com/a", SiteStrategy(domain="example.com"), use_browser=False
    )
    assert status == 200
    assert dom_result is None
    assert "Paragraph" in html


@pytest.mark.asyncio
@respx.mock
async def test_fetch_with_retries_falls_back_to_googlebot():
    calls = {"n": 0}

    def responder(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if request.headers.get("user-agent") == UA_GOOGLEBOT:
            return httpx.Response(200, text=LONG_ARTICLE_HTML)
        return httpx.Response(200, text="<html>Subscribe to continue reading</html>")

    respx.get("https://example.com/a").mock(side_effect=responder)
    strategy = SiteStrategy(domain="example.com", useragent="custom-ua")
    html, status, dom_result = await fetch_with_retries(
        "https://example.com/a", strategy, use_browser=False
    )
    assert status == 200
    assert "Paragraph" in html
    assert calls["n"] >= 2


@pytest.mark.asyncio
@respx.mock
async def test_fetch_with_retries_falls_back_to_archive_org():
    respx.get("https://example.com/a").mock(return_value=httpx.Response(403))
    respx.get(url__regex=r"https://web\.archive\.org/.*").mock(
        return_value=httpx.Response(200, text=LONG_ARTICLE_HTML)
    )
    html, status, dom_result = await fetch_with_retries(
        "https://example.com/a", SiteStrategy(domain="example.com"), use_browser=False
    )
    assert status == 200
    assert "Paragraph" in html


@pytest.mark.asyncio
@respx.mock
async def test_fetch_with_retries_returns_last_response_when_all_fail():
    respx.get("https://example.com/a").mock(return_value=httpx.Response(403, text="blocked"))
    respx.get(url__regex=r"https://web\.archive\.org/.*").mock(return_value=httpx.Response(404))
    html, status, dom_result = await fetch_with_retries(
        "https://example.com/a", SiteStrategy(domain="example.com"), use_browser=False
    )
    assert status == 403
    assert dom_result is None


@pytest.mark.asyncio
@respx.mock
async def test_fetch_with_retries_uses_browser_for_block_js_sites(monkeypatch, fake_browser_factory):
    import crawl.browser as browser_mod

    respx.get("https://example.com/a").mock(
        return_value=httpx.Response(200, text="<html>Subscribe to continue reading</html>")
    )
    respx.get(url__regex=r"https://web\.archive\.org/.*").mock(return_value=httpx.Response(404))

    factory, pw, browser = fake_browser_factory()
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    strategy = SiteStrategy(domain="example.com", block_regex="piano\\.io")
    assert strategy.bypass_type() == "block_js"

    html, status, dom_result = await fetch_with_retries("https://example.com/a", strategy)
    assert status == 200
    assert "xxxx" in html  # came from the fake browser page, not the httpx mock
    assert browser.closed is True
    assert pw.stopped is True


@pytest.mark.asyncio
@respx.mock
async def test_fetch_with_retries_does_not_pair_browser_status_with_stale_html(monkeypatch, fake_browser_factory):
    # Regression test: the browser fallback used to reassign the same `status`
    # variable shared with the httpx attempts to the *browser's* navigation
    # status (resp.status), while `html` stayed whatever the last httpx
    # response was. If the browser's own content then failed every quality
    # check (falling through to the final fallback), the function returned
    # the ORIGINAL blocked httpx html paired with the BROWSER's 200 status --
    # a fake success a caller would treat as "got a real article".
    import conftest
    import crawl.browser as browser_mod

    respx.get("https://example.com/a").mock(return_value=httpx.Response(403, text="blocked"))
    respx.get(url__regex=r"https://web\.archive\.org/.*").mock(return_value=httpx.Response(404))

    class FakeGotoResponse:
        status = 200

    async def fake_goto(self, *a, **k):
        return FakeGotoResponse()

    async def thin_content(self):
        return "<html>too short to pass has_content</html>"

    monkeypatch.setattr(conftest.FakePage, "goto", fake_goto)
    monkeypatch.setattr(conftest.FakePage, "content", thin_content)

    factory, pw, browser = fake_browser_factory()
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    html, status, dom_result = await fetch_with_retries(
        "https://example.com/a", SiteStrategy(domain="example.com")
    )
    assert status == 403
    assert html == "blocked"
