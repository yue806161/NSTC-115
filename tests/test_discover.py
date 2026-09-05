from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx

from crawl.discover import (
    _belongs_to_domain,
    _is_article_url,
    _parse_date,
    _parse_rss,
    _parse_sitemap,
    discover,
    parse_since,
    strip_tracking_params,
)
from conftest import make_rss, make_sitemap


def test_parse_since_today():
    dt = parse_since("today")
    now = datetime.now(timezone.utc)
    assert dt.date() == now.date()
    assert dt.hour == 0 and dt.minute == 0


def test_parse_since_days():
    dt = parse_since("7d")
    expected = datetime.now(timezone.utc) - timedelta(days=7)
    assert abs((dt - expected).total_seconds()) < 5


def test_parse_since_explicit_date():
    dt = parse_since("2024-01-15")
    assert dt.year == 2024 and dt.month == 1 and dt.day == 15


def test_parse_since_invalid_falls_back_to_7d():
    dt = parse_since("garbage")
    expected = datetime.now(timezone.utc) - timedelta(days=7)
    assert abs((dt - expected).total_seconds()) < 5


def test_belongs_to_domain_true():
    assert _belongs_to_domain("https://www.ft.com/content/x", "ft.com")


def test_belongs_to_domain_false_for_offsite_link():
    assert not _belongs_to_domain("https://www.youtube.com/watch?v=x", "ft.com")


def test_belongs_to_domain_no_hostname():
    assert not _belongs_to_domain("not-a-url", "ft.com")


def test_is_article_url_date_path():
    assert _is_article_url("https://example.com/2024/01/some-story")


def test_is_article_url_keyword_path():
    assert _is_article_url("https://example.com/world/asia/some-story")


def test_is_article_url_rejects_bare_section_pages():
    # Regression test: wsj.com's sitemap lists bare section/topic pages like
    # /world/africa that must not be mistaken for individual articles.
    assert not _is_article_url("https://www.wsj.com/world/africa")


def test_is_article_url_rejects_short_paths():
    assert not _is_article_url("https://example.com/")
    assert not _is_article_url("https://example.com/about")


def test_is_article_url_accepts_two_segment_uuid_slug():
    # Regression test: ft.com/investorschronicle.co.uk's flat /content/{uuid}
    # article URLs have only 2 path segments, too shallow for the generic
    # depth-based checks, but the UUID slug itself is a reliable tell.
    assert _is_article_url(
        "https://www.investorschronicle.co.uk/content/03090a15-710a-4af4-b4e6-08ad42733668"
    )


def test_is_article_url_accepts_two_segment_long_headline_slug():
    # Regression test: americanbanker.com's /news/{long-headline-slug} article
    # URLs are also only 2 segments deep; a long multi-word slug as the last
    # segment is a reliable tell that's still short of the depth-3 rule.
    assert _is_article_url(
        "https://www.americanbanker.com/news/bank-id-vendor-traced-to-a-dark-web-license-sale"
    )


def test_is_article_url_rejects_two_segment_short_tag_page():
    # A short tag/topic slug shouldn't be swept in by the long-slug rule above.
    assert not _is_article_url("https://www.americanbanker.com/tag/community-banking")


@pytest.mark.parametrize(
    "date_str,expected",
    [
        ("2024-01-15T10:00:00Z", (2024, 1, 15)),
        ("2024-01-15", (2024, 1, 15)),
        ("Mon, 15 Jan 2024 10:00:00 GMT", (2024, 1, 15)),
        (None, None),
        ("not a date", None),
    ],
)
def test_parse_date(date_str, expected):
    result = _parse_date(date_str)
    if expected is None:
        assert result is None
    else:
        assert (result.year, result.month, result.day) == expected


def test_parse_rss_drops_off_domain_links():
    since = datetime.now(timezone.utc) - timedelta(days=30)
    xml = make_rss([
        ("On-domain story", "https://www.ft.com/content/a"),
        ("Off-domain video", "https://www.youtube.com/watch?v=x"),
    ])
    articles = _parse_rss(xml, since, "ft.com")
    urls = [a["url"] for a in articles]
    assert "https://www.ft.com/content/a" in urls
    assert not any("youtube" in u for u in urls)


def test_parse_rss_filters_by_since():
    since = datetime.now(timezone.utc) - timedelta(days=1)
    xml = (
        "<?xml version='1.0'?><rss version='2.0'><channel>"
        "<item><title>Old</title><link>https://www.ft.com/old</link>"
        "<pubDate>Mon, 01 Jan 2000 00:00:00 GMT</pubDate></item>"
        "<item><title>New</title><link>https://www.ft.com/new</link>"
        f"<pubDate>{datetime.now(timezone.utc).strftime('%a, %d %b %Y %H:%M:%S GMT')}</pubDate></item>"
        "</channel></rss>"
    )
    articles = _parse_rss(xml, since, "ft.com")
    titles = [a["title"] for a in articles]
    assert "New" in titles
    assert "Old" not in titles


def test_parse_sitemap_drops_off_domain_and_non_article_urls():
    since = datetime.now(timezone.utc) - timedelta(days=30)
    xml = make_sitemap([
        "https://www.ft.com/content/2024/01/a-real-story-here",
        "https://www.evil.com/content/2024/01/not-ft",
        "https://www.ft.com/",
    ])
    articles = _parse_sitemap(xml, since, "ft.com")
    urls = [a["url"] for a in articles]
    assert "https://www.ft.com/content/2024/01/a-real-story-here" in urls
    assert not any("evil.com" in u for u in urls)
    assert "https://www.ft.com/" not in urls


@pytest.mark.asyncio
@respx.mock
async def test_discover_prefers_rss_over_sitemap():
    rss_xml = make_rss([("Story", "https://www.example.com/2024/01/story")])
    respx.get("https://www.example.com/feed").mock(
        return_value=httpx.Response(200, text=rss_xml)
    )
    respx.get(url__regex=r"https://www\.example\.com/.*").mock(
        return_value=httpx.Response(404)
    )

    result = await discover("example.com", since="30d", limit=10)
    assert result["ok"] is True
    assert result["source"] == "rss"
    assert result["count"] == 1


@pytest.mark.asyncio
@respx.mock
async def test_discover_falls_back_to_sitemap_when_no_rss():
    sitemap_xml = make_sitemap(["https://www.example.com/2024/01/a-story"])
    respx.get(url__regex=r"https://www\.example\.com/(feed|rss.*|atom\.xml|feeds/all|index\.xml)").mock(
        return_value=httpx.Response(404)
    )
    respx.get("https://www.example.com/sitemap.xml").mock(
        return_value=httpx.Response(200, text=sitemap_xml)
    )
    respx.get(url__regex=r"https://www\.example\.com/.*").mock(
        return_value=httpx.Response(404)
    )

    result = await discover("example.com", since="30d", limit=10)
    assert result["ok"] is True
    assert result["source"] == "sitemap"
    assert result["count"] == 1


@pytest.mark.asyncio
async def test_discover_rejects_unknown_category():
    result = await discover("example.com", category="not-a-real-category")
    assert result["ok"] is False
    assert "unknown category" in result["error"]


@pytest.mark.asyncio
async def test_discover_reports_missing_category_mapping(monkeypatch):
    import crawl.categories as categories_mod

    monkeypatch.setattr(categories_mod, "is_valid_category", lambda c: True)
    monkeypatch.setattr(categories_mod, "get_category_path", lambda d, c: None)

    result = await discover("example.com", category="markets")
    assert result["ok"] is False
    assert "example.com" in result["error"]


@pytest.mark.asyncio
@respx.mock
async def test_discover_targets_category_path_and_tags_articles(monkeypatch):
    import crawl.categories as categories_mod

    monkeypatch.setattr(categories_mod, "is_valid_category", lambda c: c == "markets")
    monkeypatch.setattr(
        categories_mod, "get_category_path",
        lambda d, c: "/markets/" if (d, c) == ("example.com", "markets") else None,
    )

    html = "<html><body><a href='/markets/stocks/a-real-headline-goes-here-today'>A real headline goes here today</a></body></html>"
    respx.get("https://www.example.com/markets/").mock(return_value=httpx.Response(200, text=html))

    result = await discover("example.com", since="30d", limit=10, category="markets")
    assert result["ok"] is True
    assert result["source"] == "category_page"
    assert result["count"] == 1
    assert result["articles"][0]["category"] == "markets"
    assert result["articles"][0]["url"].endswith("/markets/stocks/a-real-headline-goes-here-today")


@pytest.mark.asyncio
@respx.mock
async def test_discover_respects_limit():
    rss_xml = make_rss([(f"Story {i}", f"https://www.example.com/2024/01/s{i}") for i in range(10)])
    respx.get("https://www.example.com/feed").mock(return_value=httpx.Response(200, text=rss_xml))
    respx.get(url__regex=r"https://www\.example\.com/.*").mock(return_value=httpx.Response(404))

    result = await discover("example.com", since="30d", limit=3)
    assert result["count"] == 3


@pytest.mark.asyncio
async def test_try_browser_homepage_success(monkeypatch, fake_browser_factory):
    import conftest
    import crawl.browser as browser_mod
    from crawl.discover import _try_browser_homepage

    factory, pw, browser = fake_browser_factory()
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    async def fake_evaluate(self, script, domain=None):
        return [{"url": f"https://www.{domain}/2024/01/a-story", "title": "A pretty long headline here"}]

    monkeypatch.setattr(conftest.FakePage, "evaluate", fake_evaluate)

    since = datetime.now(timezone.utc) - timedelta(days=30)
    articles = await _try_browser_homepage("example.com", since)
    assert browser.closed is True
    assert pw.stopped is True
    assert len(articles) == 1
    assert "example.com" in articles[0]["url"]


@pytest.mark.asyncio
async def test_try_browser_homepage_closes_pool_even_if_goto_fails(monkeypatch, fake_browser_factory):
    """Regression test for the Chromium-process leak fix: pool.stop() must run
    even when page.goto() raises inside the browser homepage scan."""
    import crawl.browser as browser_mod
    from crawl.discover import _try_browser_homepage

    factory, pw, browser = fake_browser_factory(fail_goto=True)
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    since = datetime.now(timezone.utc) - timedelta(days=30)
    articles = await _try_browser_homepage("example.com", since)

    assert articles == []
    assert browser.closed is True
    assert pw.stopped is True


def test_parse_rss_atom_format():
    since = datetime.now(timezone.utc) - timedelta(days=30)
    xml = (
        "<?xml version='1.0'?>"
        "<feed xmlns='http://www.w3.org/2005/Atom'>"
        "<entry><title>Atom Story</title><link href='https://www.ft.com/atom-story'/>"
        f"<updated>{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}</updated></entry>"
        "</feed>"
    )
    articles = _parse_rss(xml, since, "ft.com")
    assert len(articles) == 1
    assert articles[0]["url"] == "https://www.ft.com/atom-story"


def test_parse_rss_malformed_xml_returns_empty():
    since = datetime.now(timezone.utc) - timedelta(days=30)
    assert _parse_rss("not xml at all <<<", since, "ft.com") == []


def test_parse_sitemap_malformed_xml_returns_empty():
    since = datetime.now(timezone.utc) - timedelta(days=30)
    assert _parse_sitemap("not xml", since, "ft.com") == []


@pytest.mark.asyncio
@respx.mock
async def test_parse_sitemap_index_fetches_last_sub_sitemap():
    from crawl.discover import _parse_sitemap_index

    sub_sitemap_xml = make_sitemap(["https://www.ft.com/2024/01/story-from-sub-sitemap"])
    respx.get("https://www.ft.com/sitemap-2024.xml").mock(
        return_value=httpx.Response(200, text=sub_sitemap_xml)
    )
    index_xml = (
        "<?xml version='1.0'?><sitemapindex xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"
        "<sitemap><loc>https://www.ft.com/sitemap-2023.xml</loc></sitemap>"
        "<sitemap><loc>https://www.ft.com/sitemap-2024.xml</loc></sitemap>"
        "</sitemapindex>"
    )
    since = datetime.now(timezone.utc) - timedelta(days=365)
    async with httpx.AsyncClient() as client:
        articles = await _parse_sitemap_index(client, index_xml, since, "ft.com")
    assert len(articles) == 1
    assert "sub-sitemap" in articles[0]["url"]


@pytest.mark.asyncio
@respx.mock
async def test_try_homepage_extracts_matching_links():
    from crawl.discover import _try_homepage

    html = (
        "<html><body>"
        "<a href='/world/asia/a-real-news-story-today'>A real news story today</a>"
        "<a href='/world/africa'>Africa section</a>"
        "<a href='/about'>About us</a>"
        "</body></html>"
    )
    respx.get("https://www.example.com").mock(return_value=httpx.Response(200, text=html))
    since = datetime.now(timezone.utc) - timedelta(days=30)
    async with httpx.AsyncClient() as client:
        articles = await _try_homepage(client, "example.com", since)
    assert len(articles) == 1
    assert articles[0]["url"].endswith("/world/asia/a-real-news-story-today")


def test_strip_tracking_params_drops_query_and_fragment():
    assert (
        strip_tracking_params("https://www.ft.com/content/abc-123?syn-25a6b1a6=1")
        == "https://www.ft.com/content/abc-123"
    )
    assert strip_tracking_params("https://example.com/a#section") == "https://example.com/a"
    assert strip_tracking_params("https://example.com/a") == "https://example.com/a"


@pytest.mark.asyncio
@respx.mock
async def test_try_homepage_dedupes_same_article_with_different_tracking_params():
    # Regression test: ft.com lists the same article twice on one page --
    # once as a bare /content/{uuid} link and once with a tracking query
    # string (?syn-25a6b1a6=1) attached -- and both must collapse to one.
    from crawl.discover import _try_homepage

    html = (
        "<html><body>"
        "<a href='/content/6bde3e74-9a7c-4528-9b9c-42a14eec0414'>Jefferies fund caught with $500mn exposure</a>"
        "<a href='/content/6bde3e74-9a7c-4528-9b9c-42a14eec0414?syn-25a6b1a6=1'>Jefferies fund caught with $500mn exposure</a>"
        "</body></html>"
    )
    respx.get("https://www.example.com").mock(return_value=httpx.Response(200, text=html))
    since = datetime.now(timezone.utc) - timedelta(days=30)
    async with httpx.AsyncClient() as client:
        articles = await _try_homepage(client, "example.com", since)
    assert len(articles) == 1
    assert "?" not in articles[0]["url"]


@pytest.mark.asyncio
@respx.mock
async def test_discover_falls_back_to_homepage_then_browser(monkeypatch, fake_browser_factory):
    import crawl.browser as browser_mod

    respx.get(url__regex=r"https://www\.example\.com/(feed|rss.*|atom\.xml|feeds/all|index\.xml)").mock(
        return_value=httpx.Response(404)
    )
    respx.get(url__regex=r"https://www\.example\.com/sitemap.*").mock(return_value=httpx.Response(404))
    respx.get("https://www.example.com").mock(return_value=httpx.Response(200, text="<html><body>no links</body></html>"))

    factory, pw, browser = fake_browser_factory()
    monkeypatch.setattr(browser_mod, "async_playwright", factory)

    result = await discover("example.com", since="30d", limit=5)
    assert result["ok"] is True
    assert result["source"] in ("none", "browser")
    assert browser.closed is True
