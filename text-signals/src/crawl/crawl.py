"""Cross-site crawl: discover/search + batch fetch."""
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

from database.articles import mark_fetched

from . import categories
from .discover import discover, strip_tracking_params
from .extract import article_to_txt, extract_article
from .search import search_sites
from .sites import SITES_JS_DEFAULT, domain_from_url, get_sites_map
from .strategy import fetch_with_retries


async def crawl_sites(
    sites: list[str],
    since: str = "7d",
    limit: int = 20,
    out_dir: Path = Path("./articles"),
    concurrency: int = 3,
    progress: bool = False,
    sites_js: Path | None = None,
    category: str | None = None,
) -> dict:
    """Discover recent articles from specific sites (filtered by time), then batch fetch them.

    If `category` is one of the canonical taxonomy codes in
    config/site_categories.json, discovery is targeted at that category's
    section on each site instead of the homepage/RSS/sitemap waterfall (a
    site with no known section for it contributes nothing, silently -- see
    discover()). Any other `category` value is treated as a free-text label
    for the saved rows only, exactly as before.
    """
    sites_map = get_sites_map(sites_js or SITES_JS_DEFAULT)
    targeted_category = category if category and categories.is_valid_category(category) else None

    urls_to_fetch: list[dict] = []
    skipped: list[dict] = []
    for domain in sites:
        result = await discover(
            domain, since=since, limit=limit, category=targeted_category,
            strategy=sites_map.get(domain),
        )
        if result.get("ok"):
            urls_to_fetch.extend(result.get("articles", []))
        else:
            skipped.append({"domain": domain, "error": result.get("error")})
            if progress:
                _emit_progress_note(f"skipping {domain}: {result.get('error')}")
    # limit already applies per-site (each discover() call above is capped at `limit`);
    # don't re-truncate the merged list or later sites get starved by earlier ones.
    urls_to_fetch = _dedupe(urls_to_fetch)

    result = await _fetch_and_save(
        urls_to_fetch, out_dir, concurrency, progress, sites_map, category,
        label={"since": since},
    )
    # Always report skipped domains in the result itself (not just stderr via
    # -p/--progress), so a domain with no category mapping isn't silently
    # indistinguishable from "ran fine, nothing new today".
    result["skipped_domains"] = skipped
    return result


async def crawl_search(
    query: str,
    site: str | None = None,
    since: str | None = None,
    limit: int = 20,
    out_dir: Path = Path("./articles"),
    concurrency: int = 3,
    progress: bool = False,
    sites_js: Path | None = None,
    category: str | None = None,
) -> dict:
    """Search across supported sites for a query, optionally restricted to one site and
    time-filtered (requires BRAVE_API_KEY), then batch fetch the results."""
    if not os.environ.get("BRAVE_API_KEY"):
        return {
            "ok": False,
            "query": query,
            "error": "BRAVE_API_KEY not set",
            "hint": "Get a key at https://brave.com/search/api/, then: export BRAVE_API_KEY=...",
        }

    sites_map = get_sites_map(sites_js or SITES_JS_DEFAULT)
    supported = set(sites_map.keys())

    results = search_sites(query, supported, limit=limit * 2, site_filter=site, since=since)
    urls_to_fetch = _dedupe(results)[:limit]

    return await _fetch_and_save(
        urls_to_fetch, out_dir, concurrency, progress, sites_map, category,
        label={"query": query, "site": site, "since": since},
    )


def _dedupe(items: list[dict]) -> list[dict]:
    """Drop items whose URL (ignoring query string/fragment) already appeared.

    Tracking params (utm_*, ft.com's ?syn-25a6b1a6=1, ...) would otherwise
    let the same article through twice under two "different" URLs.
    """
    seen = set()
    unique: list[dict] = []
    for item in items:
        url = item.get("url", "")
        if not url:
            continue
        key = strip_tracking_params(url)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


async def _fetch_and_save(
    urls_to_fetch: list[dict],
    out_dir: Path,
    concurrency: int,
    progress: bool,
    sites_map: dict,
    category: str | None,
    label: dict,
) -> dict:
    if not urls_to_fetch:
        return {**label, "ok": True, "total": 0, "success": 0, "failed": 0, "results": []}

    out_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(concurrency)
    total = len(urls_to_fetch)

    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
        async def _fetch_one(item: dict, idx: int) -> dict:
            async with sem:
                url = item.get("url", "")
                domain = domain_from_url(url)
                strategy = sites_map.get(domain)

                if progress:
                    _emit_progress(idx + 1, total, url)

                try:
                    html, status, dom_result = await fetch_with_retries(url, strategy, client)
                    if status != 200:
                        return {"ok": False, "url": url, "error": f"HTTP {status}"}
                    article = extract_article(html, url, dom_result=dom_result)
                    if not article["text"]:
                        return {"ok": False, "url": url, "error": "extraction_failed"}
                    slug = _slugify(article["title"] or domain)
                    article_dir = out_dir / slug
                    txt = article_to_txt(article)
                    txt_path = article_dir / f"{slug}.txt"
                    txt_path.parent.mkdir(parents=True, exist_ok=True)
                    txt_path.write_text(txt, encoding="utf-8")

                    source_name = strategy.name if strategy and strategy.name else domain
                    mark_fetched(
                        url,
                        title=article["title"],
                        source_name=source_name,
                        content=article["text"],
                        category=category,
                        public_at=article.get("date") or None,
                    )

                    return {"ok": True, "url": url, "title": article["title"], "path": str(txt_path)}
                except Exception as e:
                    return {"ok": False, "url": url, "error": str(e)}

        tasks = [_fetch_one(item, i) for i, item in enumerate(urls_to_fetch)]
        results = await asyncio.gather(*tasks)

    results = list(results)
    success = sum(1 for r in results if r.get("ok"))
    manifest = {
        **label,
        "total": total,
        "success": success,
        "failed": total - success,
        "articles": [r for r in results if r.get("ok")],
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        **label,
        "ok": True,
        "total": total,
        "success": success,
        "failed": total - success,
        "manifest_path": str(manifest_path),
        "results": results,
    }


def _emit_progress(current: int, total: int, url: str):
    msg = json.dumps({"progress": current, "total": total, "current": url}, ensure_ascii=False)
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()


def _emit_progress_note(note: str):
    sys.stderr.write(json.dumps({"note": note}, ensure_ascii=False) + "\n")
    sys.stderr.flush()


def _slugify(text: str) -> str:
    import re
    text = re.sub(r'[^\w\s-]', '', text.lower())
    text = re.sub(r'[\s_]+', '-', text)
    return text[:80].strip('-') or "article"
