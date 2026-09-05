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
    _has_content,
    _has_full_article,
    _is_paywalled,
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


def test_has_content_rejects_short_html():
    assert not _has_content("<html></html>")


def test_has_content_accepts_article_tag():
    assert _has_content("<article>" + "x" * 500 + "</article>")


def test_has_full_article_counts_paragraph_text():
    assert _has_full_article(LONG_ARTICLE_HTML)


def test_has_full_article_rejects_thin_content():
    assert not _has_full_article("<p>short</p>")


@pytest.mark.parametrize("marker", [
    "Subscribe to continue reading",
    "This article is for subscribers",
    "Premium content",
])
def test_is_paywalled_detects_markers(marker):
    assert _is_paywalled(f"<html><body>{marker}</body></html>")


def test_is_paywalled_detects_akamai_access_denied_block_page():
    # Regression test: cnbc.com sometimes serves an Akamai edge "Access Denied"
    # page instead of the article. It was passing every existing check (200
    # status, >200 chars, no known paywall marker) and getting saved as if it
    # were real article content.
    html = (
        'Access Denied\n\nYou don\'t have permission to access '
        '"http://www.cnbc.com/2026/09/04/some-story.html" on this server.\n'
        "Reference #18.4e4aaf8b.1788608454.72639433\n"
        "https://errors.edgesuite.net/18.4e4aaf8b.1788608454.72639433"
    )
    assert _is_paywalled(html)


def test_is_paywalled_detects_akamai_reference_only_variant():
    # A shorter variant of the same block page that omits the "Access Denied"
    # header text but still names the Akamai error host.
    html = (
        "Reference #18.4e4aaf8b.1788608451.72638254\n"
        "https://errors.edgesuite.net/18.4e4aaf8b.1788608451.72638254"
    )
    assert _is_paywalled(html)


def test_is_paywalled_false_for_clean_html():
    assert not _is_paywalled(LONG_ARTICLE_HTML)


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
