from datetime import datetime, timedelta, timezone

import httpx
import respx

from crawl.search import _freshness_range, filter_urls, search_brave, search_sites


def test_freshness_range_today():
    result = _freshness_range("today")
    today = datetime.now(timezone.utc).date().isoformat()
    assert result == f"{today}to{today}"


def test_freshness_range_days():
    result = _freshness_range("7d")
    start, end = result.split("to")
    expected_start = (datetime.now(timezone.utc) - timedelta(days=7)).date().isoformat()
    assert start == expected_start


def test_filter_urls_keeps_only_supported_domains_and_dedupes():
    supported = {"ft.com", "wsj.com"}
    urls = [
        "https://www.ft.com/a",
        "https://www.ft.com/a",  # duplicate
        "https://www.example.com/b",
        "https://www.wsj.com/c",
    ]
    results = filter_urls(urls, supported)
    assert len(results) == 2
    domains = {r["domain"] for r in results}
    assert domains == {"ft.com", "wsj.com"}


def test_search_brave_returns_empty_without_api_key(no_brave_key):
    results = search_brave("inflation", {"ft.com"})
    assert results == []


@respx.mock
def test_search_brave_sends_site_and_freshness_params(brave_key):
    route = respx.get("https://api.search.brave.com/res/v1/web/search").mock(
        return_value=httpx.Response(200, json={"web": {"results": []}})
    )
    search_brave("inflation", {"ft.com"}, site_filter="ft.com", since="7d")
    params = httpx.QueryParams(route.calls[0].request.url.query)
    assert params["q"] == "site:ft.com inflation"
    assert "freshness" in params


@respx.mock
def test_search_brave_filters_to_supported_domains(brave_key):
    respx.get("https://api.search.brave.com/res/v1/web/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {"url": "https://www.ft.com/a", "title": "FT story", "description": "d"},
                        {"url": "https://www.unsupported.com/b", "title": "Nope", "description": "d"},
                    ]
                }
            },
        )
    )
    results = search_brave("inflation", {"ft.com"})
    assert len(results) == 1
    assert results[0]["domain"] == "ft.com"


@respx.mock
def test_search_brave_site_filter_restricts_results(brave_key):
    respx.get("https://api.search.brave.com/res/v1/web/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {"url": "https://www.ft.com/a", "title": "FT", "description": "d"},
                        {"url": "https://www.wsj.com/b", "title": "WSJ", "description": "d"},
                    ]
                }
            },
        )
    )
    results = search_brave("inflation", {"ft.com", "wsj.com"}, site_filter="ft.com")
    assert len(results) == 1
    assert results[0]["domain"] == "ft.com"


@respx.mock
def test_search_brave_handles_request_exception_gracefully(brave_key):
    respx.get("https://api.search.brave.com/res/v1/web/search").mock(
        side_effect=httpx.ConnectError("boom")
    )
    results = search_brave("inflation", {"ft.com"})
    assert results == []


def test_search_sites_delegates_to_brave(no_brave_key):
    assert search_sites("q", {"ft.com"}) == []
