import json

import main as main_mod


def run_cli(monkeypatch, capsys, argv):
    monkeypatch.setattr("sys.argv", ["crawler"] + argv)
    try:
        main_mod.main()
        exit_code = 0
    except SystemExit as e:
        exit_code = e.code or 0
    out = capsys.readouterr().out
    return exit_code, out


def test_no_command_prints_help_and_exits_1(monkeypatch, capsys):
    exit_code, out = run_cli(monkeypatch, capsys, [])
    assert exit_code == 1
    assert "usage" in out.lower()


def test_fetch_dispatch_calls_actions_fetch(monkeypatch, capsys):
    captured = {}

    async def fake_fetch(url, out_dir, incremental, sites_js, category):
        captured.update(url=url, out_dir=out_dir, incremental=incremental, category=category)
        return {"ok": True, "url": url}

    monkeypatch.setattr(main_mod.actions, "fetch", fake_fetch)

    exit_code, out = run_cli(monkeypatch, capsys, ["fetch", "https://example.com/a", "-i", "-c", "finance", "--compact"])
    assert exit_code == 0
    result = json.loads(out)
    assert result == {"ok": True, "url": "https://example.com/a"}
    assert captured["incremental"] is True
    assert captured["category"] == "finance"


def test_fetch_dispatch_error_exit_code(monkeypatch, capsys):
    async def fake_fetch(url, out_dir, incremental, sites_js, category):
        return {"ok": False, "error": "boom"}

    monkeypatch.setattr(main_mod.actions, "fetch", fake_fetch)

    exit_code, out = run_cli(monkeypatch, capsys, ["fetch", "https://example.com/a", "--compact"])
    assert exit_code == 1
    assert json.loads(out) == {"ok": False, "error": "boom"}


def test_exception_is_caught_and_reported(monkeypatch, capsys):
    async def fake_fetch(url, out_dir, incremental, sites_js, category):
        raise RuntimeError("network exploded")

    monkeypatch.setattr(main_mod.actions, "fetch", fake_fetch)

    exit_code, out = run_cli(monkeypatch, capsys, ["fetch", "https://example.com/a"])
    assert exit_code == 1
    assert json.loads(out) == {"ok": False, "error": "network exploded"}


def test_sites_subcommand_short_flags(monkeypatch, capsys):
    captured = {}

    async def fake_crawl_sites(sites, since, limit, out_dir, concurrency, progress, sites_js, category):
        captured.update(sites=sites, since=since, limit=limit, concurrency=concurrency, progress=progress)
        return {"ok": True}

    monkeypatch.setattr(main_mod.actions, "crawl_sites", fake_crawl_sites)

    exit_code, out = run_cli(
        monkeypatch, capsys,
        ["sites", "ft.com", "wsj.com", "-d", "3d", "-l", "5", "-n", "2", "-p", "--compact"],
    )
    assert exit_code == 0
    assert captured["sites"] == ["ft.com", "wsj.com"]
    assert captured["since"] == "3d"
    assert captured["limit"] == 5
    assert captured["concurrency"] == 2
    assert captured["progress"] is True


def test_search_subcommand_site_short_flag(monkeypatch, capsys):
    captured = {}

    async def fake_crawl_search(query, site, since, limit, out_dir, concurrency, progress, sites_js, category):
        captured.update(query=query, site=site, since=since)
        return {"ok": True}

    monkeypatch.setattr(main_mod.actions, "crawl_search", fake_crawl_search)

    exit_code, out = run_cli(monkeypatch, capsys, ["search", "inflation", "-s", "ft.com", "-d", "7d", "--compact"])
    assert exit_code == 0
    assert captured == {"query": "inflation", "site": "ft.com", "since": "7d"}


def test_discover_subcommand(monkeypatch, capsys):
    captured = {}

    async def fake_discover(domain, since, limit, category=None, sites_js=None):
        captured.update(domain=domain, since=since, limit=limit, category=category, sites_js=sites_js)
        return {"ok": True, "count": 0}

    monkeypatch.setattr(main_mod.actions, "discover", fake_discover)

    exit_code, out = run_cli(monkeypatch, capsys, ["discover", "ft.com", "-d", "30d", "-l", "2", "--compact"])
    assert exit_code == 0
    assert captured == {"domain": "ft.com", "since": "30d", "limit": 2, "category": None, "sites_js": None}


def test_install_browser_subcommand_is_sync(monkeypatch, capsys):
    monkeypatch.setattr(main_mod.actions, "install_browser", lambda: {"ok": True, "message": "done"})
    exit_code, out = run_cli(monkeypatch, capsys, ["install-browser", "--compact"])
    assert exit_code == 0
    assert json.loads(out) == {"ok": True, "message": "done"}


def test_compact_flag_controls_indentation(monkeypatch, capsys):
    async def fake_discover(domain, since, limit, category=None, sites_js=None):
        return {"ok": True, "count": 0}

    monkeypatch.setattr(main_mod.actions, "discover", fake_discover)

    _, compact_out = run_cli(monkeypatch, capsys, ["discover", "ft.com", "--compact"])
    _, pretty_out = run_cli(monkeypatch, capsys, ["discover", "ft.com"])
    assert "\n" not in compact_out.strip()
    assert "\n" in pretty_out.strip()
