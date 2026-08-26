import json
import time

from crawl.sites import (
    SiteStrategy,
    domain_from_url,
    get_sites_map,
    parse_sites_js,
)


def test_parse_sites_js_basic_fields(sites_js_file):
    sites = parse_sites_js(sites_js_file)
    ft = sites["ft.com"]
    assert ft.name == "Financial Times"
    assert ft.useragent == "googlebot"
    assert ft.allow_cookies is True
    assert ft.block_regex == "piano\\.io|tinypass"


def test_parse_sites_js_group_expansion(sites_js_file):
    sites = parse_sites_js(sites_js_file)
    assert "nytimes.com" in sites
    assert "wsj.com" in sites
    assert sites["nytimes.com"].referer == "google"
    assert sites["wsj.com"].referer == "google"


def test_bypass_type_branches(sites_js_file):
    sites = parse_sites_js(sites_js_file)
    assert sites["ft.com"].bypass_type() == "ua:googlebot"
    assert sites["reuters.com"].bypass_type() == "block_js"
    assert sites["customua.com"].bypass_type() == "ua:custom"
    assert sites["archivesite.com"].bypass_type() == "archive"
    assert sites["cookiesite.com"].bypass_type() == "cookies"
    assert sites["nytimes.com"].bypass_type() == "referer:google"


def test_to_dict_includes_bypass_type(sites_js_file):
    sites = parse_sites_js(sites_js_file)
    d = sites["ft.com"].to_dict()
    assert d["bypass_type"] == "ua:googlebot"
    assert d["domain"] == "ft.com"


def test_get_sites_map_writes_and_uses_cache(sites_js_file):
    sites = get_sites_map(sites_js_file)
    assert len(sites) == 7
    cache_path = sites_js_file.parent / "sites_cache.json"
    assert cache_path.exists()
    cached = json.loads(cache_path.read_text())
    assert "ft.com" in cached


def test_get_sites_map_reparses_when_source_is_newer(sites_js_file):
    get_sites_map(sites_js_file)
    cache_path = sites_js_file.parent / "sites_cache.json"
    # Make the source file newer than the cache.
    time.sleep(0.01)
    sites_js_file.write_text(
        sites_js_file.read_text().replace("customua.com", "changedua.com"),
        encoding="utf-8",
    )
    sites = get_sites_map(sites_js_file)
    assert "changedua.com" in sites
    assert "customua.com" not in sites


def test_domain_from_url_simple():
    assert domain_from_url("https://www.ft.com/content/xyz") == "ft.com"


def test_domain_from_url_two_part_tld():
    assert domain_from_url("https://www.theguardian.co.uk/world") == "theguardian.co.uk"
    assert domain_from_url("https://news.example.com.tw/a") == "example.com.tw"


def test_domain_from_url_no_hostname():
    assert domain_from_url("not-a-url") == ""


def test_default_strategy_fields_are_independent():
    a = SiteStrategy(domain="a.com")
    b = SiteStrategy(domain="b.com")
    a.group.append("x")
    assert b.group == []
