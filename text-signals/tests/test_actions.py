import subprocess
from pathlib import Path

import pytest

import crawl.actions as actions_mod
from crawl.actions import batch, crawl_search, crawl_sites, discover, fetch, install_browser
from crawl.sites import SiteStrategy


@pytest.mark.asyncio
async def test_fetch_skips_when_incremental_and_already_fetched(monkeypatch, tmp_path):
    monkeypatch.setattr(actions_mod, "is_fetched", lambda url: True)
    monkeypatch.setattr(actions_mod, "get_sites_map", lambda path: {})

    result = await fetch("https://example.com/a", out_dir=tmp_path, incremental=True)
    assert result == {
        "ok": True,
        "skipped": True,
        "reason": "already_fetched",
        "url": "https://example.com/a",
        "domain": "example.com",
    }


@pytest.mark.asyncio
async def test_fetch_success_writes_file_and_marks_fetched_with_category(monkeypatch, tmp_path):
    async def fake_fetch_with_retries(url, strategy, client=None, use_browser=None):
        return "<html><article><p>Real content paragraph one.</p><p>Paragraph two here.</p></article></html>", 200, None

    marked = {}

    def fake_mark_fetched(url, title, source_name, content, category=None, public_at=None, db_path=None):
        marked["category"] = category
        marked["source_name"] = source_name
        marked["content"] = content

    monkeypatch.setattr(actions_mod, "get_sites_map", lambda path: {"example.com": SiteStrategy(domain="example.com", name="Example")})
    monkeypatch.setattr(actions_mod, "is_fetched", lambda url: False)
    monkeypatch.setattr(actions_mod, "mark_fetched", fake_mark_fetched)

    import crawl.strategy as strategy_mod
    monkeypatch.setattr(strategy_mod, "fetch_with_retries", fake_fetch_with_retries)

    result = await fetch("https://example.com/a", out_dir=tmp_path, category="finance")
    assert result["ok"] is True
    assert result["domain"] == "example.com"
    assert marked["category"] == "finance"
    assert marked["source_name"] == "Example"
    assert Path(result["path"]).exists()


@pytest.mark.asyncio
async def test_fetch_reports_extraction_failure(monkeypatch, tmp_path):
    async def fake_fetch_with_retries(url, strategy, client=None, use_browser=None):
        return "<html></html>", 200, None

    monkeypatch.setattr(actions_mod, "get_sites_map", lambda path: {})
    import crawl.strategy as strategy_mod
    monkeypatch.setattr(strategy_mod, "fetch_with_retries", fake_fetch_with_retries)

    result = await fetch("https://example.com/a", out_dir=tmp_path)
    assert result == {"ok": False, "error": "extraction_failed", "url": "https://example.com/a", "domain": "example.com"}


@pytest.mark.asyncio
async def test_batch_no_urls_returns_error():
    result = await batch([])
    assert result == {"ok": False, "error": "no URLs provided"}


@pytest.mark.asyncio
async def test_batch_reads_urls_from_file(monkeypatch, tmp_path):
    async def fake_fetch_with_retries(url, strategy, client=None, use_browser=None):
        return "<html><article><p>Real paragraph text one here.</p></article></html>", 200, None

    monkeypatch.setattr(actions_mod, "get_sites_map", lambda path: {})
    monkeypatch.setattr(actions_mod, "mark_fetched", lambda *a, **k: None)
    import crawl.strategy as strategy_mod
    monkeypatch.setattr(strategy_mod, "fetch_with_retries", fake_fetch_with_retries)

    urls_file = tmp_path / "urls.txt"
    urls_file.write_text("https://example.com/a\n# a comment\n\nhttps://example.com/b\n")
    result = await batch(file=urls_file, out_dir=tmp_path)
    assert result["total"] == 2
    assert result["success"] == 2


def test_install_browser_success(monkeypatch):
    def fake_run(cmd, capture_output, text, timeout):
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="already installed", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = install_browser()
    assert result["ok"] is True
    assert "Chromium installed" in result["message"]


def test_install_browser_failure(monkeypatch):
    def fake_run(cmd, capture_output, text, timeout):
        return subprocess.CompletedProcess(cmd, returncode=1, stdout="", stderr="network error")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = install_browser()
    assert result["ok"] is False
    assert "network error" in result["error"]


@pytest.mark.asyncio
async def test_discover_wrapper_forwards_args(monkeypatch):
    captured = {}

    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        captured.update(domain=domain, since=since, limit=limit, category=category, strategy=strategy)
        return {"ok": True}

    import crawl.discover as discover_mod
    monkeypatch.setattr(discover_mod, "discover", fake_discover)

    result = await discover("ft.com", since="30d", limit=5)
    assert result == {"ok": True}
    assert captured["domain"] == "ft.com"
    assert captured["since"] == "30d"
    assert captured["limit"] == 5
    assert captured["category"] is None


@pytest.mark.asyncio
async def test_discover_wrapper_downgrades_unrecognized_category_to_none(monkeypatch):
    """Regression test: `crawler discover x.com -c my-run-label` used to hard-fail
    with {"ok": false, "error": "unknown category: ..."} while the equivalent
    `crawler sites x.com -c my-run-label` silently treated it as a free-text
    label and proceeded -- same flag, different behavior depending on
    subcommand. discover() should now match sites()'s behavior: only a
    canonical taxonomy code engages category-targeted discovery."""
    captured = {}

    async def fake_discover(domain, since="7d", limit=20, category=None, strategy=None):
        captured["category"] = category
        return {"ok": True}

    import crawl.discover as discover_mod
    monkeypatch.setattr(discover_mod, "discover", fake_discover)

    result = await discover("ft.com", category="my-run-label")
    assert result == {"ok": True}
    assert captured["category"] is None


@pytest.mark.asyncio
async def test_crawl_sites_wrapper_forwards_args(monkeypatch):
    captured = {}

    async def fake_crawl_sites(**kwargs):
        captured.update(kwargs)
        return {"ok": True}

    import crawl.crawl as crawl_mod
    monkeypatch.setattr(crawl_mod, "crawl_sites", fake_crawl_sites)

    result = await crawl_sites(["ft.com"], since="1d", limit=3, category="finance")
    assert result == {"ok": True}
    assert captured["sites"] == ["ft.com"]
    assert captured["since"] == "1d"
    assert captured["category"] == "finance"


@pytest.mark.asyncio
async def test_crawl_search_wrapper_forwards_site_and_since(monkeypatch):
    captured = {}

    async def fake_crawl_search(**kwargs):
        captured.update(kwargs)
        return {"ok": True}

    import crawl.crawl as crawl_mod
    monkeypatch.setattr(crawl_mod, "crawl_search", fake_crawl_search)

    result = await crawl_search("inflation", site="ft.com", since="7d")
    assert result == {"ok": True}
    assert captured["site"] == "ft.com"
    assert captured["since"] == "7d"
