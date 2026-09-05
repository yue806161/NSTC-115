from crawl import categories


def test_canonical_categories_loaded():
    assert "markets" in categories.CANONICAL_CATEGORIES
    assert "banking_credit" in categories.CANONICAL_CATEGORIES


def test_is_valid_category():
    assert categories.is_valid_category("markets")
    assert not categories.is_valid_category("not-a-real-category")


def test_get_site_type_known_and_unknown():
    assert categories.get_site_type("reuters.com") == "newswire"
    assert categories.get_site_type("not-a-real-site.example") is None


def test_get_category_path_known_and_unknown():
    assert categories.get_category_path("reuters.com", "markets") == "/markets/"
    assert categories.get_category_path("reuters.com", "not-a-real-category") is None
    assert categories.get_category_path("not-a-real-site.example", "markets") is None


def test_has_category_mapping():
    assert categories.has_category_mapping("reuters.com", "markets")
    assert not categories.has_category_mapping("mnimarkets.com", "markets")


def test_get_all_sites_returns_configured_domains():
    sites = categories.get_all_sites()
    assert "barrons.com" in sites
    assert sites["barrons.com"]["site_type"] == "journal"
