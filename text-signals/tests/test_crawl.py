from pathlib import Path

import pytest

import crawl.crawl as crawl_mod
from crawl.crawl import _dedupe, _slugify, crawl_search, crawl_sites
from crawl.sites import SiteStrategy


def test_dedupe_removes_duplicate_urls_keeps_order():
    items = [
        {"url": "https://a.com/1"},
        {"url": "https://a.com/2"},
        {"url": "https://a.com/1"},
        {"url": ""},
    ]
    result = _dedupe(items)
    assert [i["url"] for i in result] == ["https://a.com/1", "https://a.com/2"]


def test_dedupe_ignores_tracking_params():
    items = [
        {"url": "https://ft.com/content/abc"},
        {"url": "https://ft.com/content/abc?syn-25a6b1a6=1"},
    ]
    result = _dedupe(items)
    assert len(result) == 1
    assert result[0]["url"] == "https://ft.com/content/abc"


def test_slugify_basic():
    assert _slugify("Hello, World!") == "hello-world"


def test_slugify_empty_falls_back_to_article():
    assert _slugify("???") == "article"


@pytest.mark.asyncio
async def test_crawl_sites_passes_through_free_text_category_unchanged(monkeypatch, tmp_path):
    """A category string that isn't one of the canonical taxonomy codes (e.g. an
    ad-hoc run label like "finance_test") must not engage category-targeted
    discovery -- discover() should see category=None, exactly as before this
    feature existed."""
    captured = {}

    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        captured["category"] = category
        return {"ok": True, "articles": []}

    async def fake_fetch_and_save(urls_to_fetch, out_dir, concurrency, progress, sites_map, category, label):
        return {"urls": urls_to_fetch, **label}

    monkeypatch.setattr(crawl_mod, "discover", fake_discover)
    monkeypatch.setattr(crawl_mod, "_fetch_and_save", fake_fetch_and_save)
    monkeypatch.setattr(crawl_mod, "get_sites_map", lambda path: {})

    await crawl_sites(["ft.com"], out_dir=tmp_path, category="finance_test")
    assert captured["category"] is None


@pytest.mark.asyncio
async def test_crawl_sites_targets_discovery_for_canonical_category(monkeypatch, tmp_path):
    """A canonical taxonomy code (from config/site_categories.json) IS forwarded
    to discover() so it can target that category's section on each site."""
    captured = {}

    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        captured["category"] = category
        return {"ok": True, "articles": []}

    async def fake_fetch_and_save(urls_to_fetch, out_dir, concurrency, progress, sites_map, category, label):
        return {"urls": urls_to_fetch, **label}

    monkeypatch.setattr(crawl_mod, "discover", fake_discover)
    monkeypatch.setattr(crawl_mod, "_fetch_and_save", fake_fetch_and_save)
    monkeypatch.setattr(crawl_mod, "get_sites_map", lambda path: {})

    await crawl_sites(["reuters.com"], out_dir=tmp_path, category="markets")
    assert captured["category"] == "markets"


@pytest.mark.asyncio
async def test_crawl_sites_reports_skipped_domains_without_progress_flag(monkeypatch, tmp_path):
    """Regression test: a domain with no category mapping used to be visible
    only via a stderr progress note gated on -p/--progress. It must now show
    up in the returned result itself, with progress left at its default
    (False), so a caller reading the JSON result alone can tell "skipped,
    no config" apart from "ran fine, nothing new today"."""

    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        if domain == "no-mapping.com":
            return {"ok": False, "domain": domain, "error": "no known 'markets' section for no-mapping.com"}
        return {"ok": True, "articles": []}

    async def fake_fetch_and_save(urls_to_fetch, out_dir, concurrency, progress, sites_map, category, label):
        return {"urls": urls_to_fetch, **label}

    monkeypatch.setattr(crawl_mod, "discover", fake_discover)
    monkeypatch.setattr(crawl_mod, "_fetch_and_save", fake_fetch_and_save)
    monkeypatch.setattr(crawl_mod, "get_sites_map", lambda path: {})

    result = await crawl_sites(
        ["reuters.com", "no-mapping.com"], out_dir=tmp_path, category="markets"
    )
    assert result["skipped_domains"] == [
        {"domain": "no-mapping.com", "error": "no known 'markets' section for no-mapping.com"}
    ]


@pytest.mark.asyncio
async def test_crawl_sites_limit_applies_per_site_not_globally(monkeypatch, tmp_path):
    """Regression test: each site should get up to `limit` articles, not the
    whole merged list capped at `limit` (which starved later sites)."""

    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        return {
            "ok": True,
            "articles": [
                {"url": f"https://{domain}/{i}", "title": f"{domain}-{i}"} for i in range(limit)
            ],
        }

    async def fake_fetch_and_save(urls_to_fetch, out_dir, concurrency, progress, sites_map, category, label):
        return {"urls": urls_to_fetch, **label}

    monkeypatch.setattr(crawl_mod, "discover", fake_discover)
    monkeypatch.setattr(crawl_mod, "_fetch_and_save", fake_fetch_and_save)
    monkeypatch.setattr(crawl_mod, "get_sites_map", lambda path: {})

    result = await crawl_sites(["ft.com", "wsj.com"], since="7d", limit=5, out_dir=tmp_path)
    domains = {u["url"].split("/")[2] for u in result["urls"]}
    assert domains == {"ft.com", "wsj.com"}
    ft_count = sum(1 for u in result["urls"] if "ft.com" in u["url"])
    wsj_count = sum(1 for u in result["urls"] if "wsj.com" in u["url"])
    assert ft_count == 5
    assert wsj_count == 5


@pytest.mark.asyncio
async def test_crawl_sites_dedupes_across_sites(monkeypatch, tmp_path):
    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        return {"ok": True, "articles": [{"url": "https://shared.com/x", "title": "dup"}]}

    async def fake_fetch_and_save(urls_to_fetch, out_dir, concurrency, progress, sites_map, category, label):
        return {"count": len(urls_to_fetch)}

    monkeypatch.setattr(crawl_mod, "discover", fake_discover)
    monkeypatch.setattr(crawl_mod, "_fetch_and_save", fake_fetch_and_save)
    monkeypatch.setattr(crawl_mod, "get_sites_map", lambda path: {})

    result = await crawl_sites(["a.com", "b.com"], out_dir=tmp_path)
    assert result["count"] == 1


@pytest.mark.asyncio
async def test_crawl_search_requires_brave_api_key(no_brave_key, tmp_path):
    result = await crawl_search("inflation", out_dir=tmp_path)
    assert result["ok"] is False
    assert "BRAVE_API_KEY" in result["error"]


@pytest.mark.asyncio
async def test_crawl_search_passes_site_and_since_through(monkeypatch, brave_key, tmp_path):
    captured = {}

    def fake_search_sites(query, supported, limit=20, site_filter=None, since=None):
        captured["site_filter"] = site_filter
        captured["since"] = since
        return [{"url": "https://ft.com/a", "title": "t"}]

    async def fake_fetch_and_save(urls_to_fetch, out_dir, concurrency, progress, sites_map, category, label):
        return {"label": label}

    monkeypatch.setattr(crawl_mod, "search_sites", fake_search_sites)
    monkeypatch.setattr(crawl_mod, "_fetch_and_save", fake_fetch_and_save)
    monkeypatch.setattr(crawl_mod, "get_sites_map", lambda path: {})

    result = await crawl_search("inflation", site="ft.com", since="7d", out_dir=tmp_path)
    assert captured["site_filter"] == "ft.com"
    assert captured["since"] == "7d"
    assert result["label"]["site"] == "ft.com"


@pytest.mark.asyncio
async def test_fetch_and_save_writes_manifest_and_marks_fetched(monkeypatch, tmp_path):
    async def fake_fetch_with_retries(url, strategy, client=None, use_browser=None):
        return "<html><article>" + "<p>Real paragraph text here.</p>" * 5 + "</article></html>", 200, None

    marked = []

    def fake_mark_fetched(url, title, source_name, content, category=None, public_at=None, db_path=None):
        marked.append((url, title, source_name, category, public_at))

    monkeypatch.setattr(crawl_mod, "fetch_with_retries", fake_fetch_with_retries)
    monkeypatch.setattr(crawl_mod, "mark_fetched", fake_mark_fetched)
    monkeypatch.setattr(
        crawl_mod, "get_sites_map", lambda path: {"ft.com": SiteStrategy(domain="ft.com", name="Financial Times")}
    )

    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        return {"ok": True, "articles": [{"url": "https://www.ft.com/a", "title": "ignored"}]}

    monkeypatch.setattr(crawl_mod, "discover", fake_discover)

    result = await crawl_sites(["ft.com"], since="7d", limit=5, out_dir=tmp_path, category="finance")

    assert result["ok"] is True
    assert result["success"] == 1
    assert (tmp_path / "manifest.json").exists()
    assert len(marked) == 1
    assert marked[0][2] == "Financial Times"  # source_name from strategy.name
    assert marked[0][3] == "finance"  # category passed through


@pytest.mark.asyncio
async def test_fetch_and_save_reports_http_errors(monkeypatch, tmp_path):
    async def fake_fetch_with_retries(url, strategy, client=None, use_browser=None):
        return "", 403, None

    monkeypatch.setattr(crawl_mod, "fetch_with_retries", fake_fetch_with_retries)
    monkeypatch.setattr(crawl_mod, "get_sites_map", lambda path: {})

    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        return {"ok": True, "articles": [{"url": "https://x.com/a", "title": "t"}]}

    monkeypatch.setattr(crawl_mod, "discover", fake_discover)

    result = await crawl_sites(["x.com"], out_dir=tmp_path)
    assert result["success"] == 0
    assert result["failed"] == 1
    assert result["results"][0]["error"] == "HTTP 403"


@pytest.mark.asyncio
async def test_crawl_sites_no_results_short_circuits(monkeypatch, tmp_path):
    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        return {"ok": True, "articles": []}

    monkeypatch.setattr(crawl_mod, "discover", fake_discover)
    monkeypatch.setattr(crawl_mod, "get_sites_map", lambda path: {})

    result = await crawl_sites(["x.com"], out_dir=tmp_path)
    assert result == {
        "since": "7d", "ok": True, "total": 0, "success": 0, "failed": 0, "results": [],
        "skipped_domains": [],
    }
    assert not (tmp_path / "manifest.json").exists()
