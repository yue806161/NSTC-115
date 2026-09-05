"""Unified content-category taxonomy and per-site category-to-URL mapping.

Loads config/site_categories.json, which maps each canonical category (e.g.
"markets") to the URL path that carries that category's articles on a given
site (e.g. reuters.com's "/markets/"). Used to target discover() at a
specific section instead of scraping the whole homepage/RSS, and to validate
the --category value the CLI accepts before it's stored in fetched_articles.
"""
import json
from pathlib import Path

CONFIG_PATH = Path(__file__).parent.parent.parent / "config" / "site_categories.json"


def _load() -> dict:
    if not CONFIG_PATH.exists():
        return {"categories": {}, "site_types": {}, "sites": {}}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


_DATA = _load()
CANONICAL_CATEGORIES: dict[str, str] = _DATA.get("categories", {})
SITE_TYPES: dict[str, str] = _DATA.get("site_types", {})
_SITES: dict[str, dict] = _DATA.get("sites", {})


def is_valid_category(category: str) -> bool:
    """Whether `category` is one of the canonical taxonomy codes."""
    return category in CANONICAL_CATEGORIES


def get_site_type(domain: str) -> str | None:
    """Media type of `domain` (journal/daily/newswire/broadcast), if known."""
    return _SITES.get(domain, {}).get("site_type")


def get_category_path(domain: str, category: str) -> str | None:
    """URL path on `domain` that carries `category` articles, if known."""
    return _SITES.get(domain, {}).get("category_paths", {}).get(category)


def has_category_mapping(domain: str, category: str) -> bool:
    return get_category_path(domain, category) is not None


def get_all_sites() -> dict:
    """{domain: {site_type, verified, category_paths}} for every configured site."""
    return _SITES
