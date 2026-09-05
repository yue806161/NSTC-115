"""Callable actions for direct use from the main program: fetch, batch, crawl, discover, install_browser."""

import sys
from pathlib import Path

from database.articles import is_fetched, mark_fetched

from .sites import SITES_JS_DEFAULT, domain_from_url, get_sites_map


async def fetch(
    url: str,
    out_dir: Path = Path("."),
    incremental: bool = False,
    sites_js: Path | None = None,
    category: str | None = None,
) -> dict:
    from .extract import article_to_txt, extract_article
    from .strategy import fetch_with_retries

    js_path = sites_js or SITES_JS_DEFAULT
    sites = get_sites_map(js_path)
    domain = domain_from_url(url)
    strategy = sites.get(domain)

    if incremental and is_fetched(url):
        return {
            "ok": True,
            "skipped": True,
            "reason": "already_fetched",
            "url": url,
            "domain": domain,
        }

    html, status, dom_result = await fetch_with_retries(url, strategy)
    if status != 200:
        return {"ok": False, "error": f"HTTP {status}", "url": url, "domain": domain}

    article = extract_article(html, url, dom_result=dom_result)
    if not article["text"]:
        return {"ok": False, "error": "extraction_failed", "url": url, "domain": domain}

    out_dir.mkdir(parents=True, exist_ok=True)
    slug = _slugify(article["title"] or domain)

    txt = article_to_txt(article)
    txt_path = out_dir / slug / f"{slug}.txt"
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

    return {
        "ok": True,
        "url": url,
        "domain": domain,
        "strategy": strategy.bypass_type() if strategy else "fallback",
        "title": article["title"],
        "path": str(txt_path),
        "text_length": len(article["text"]),
    }


async def batch(
    urls: list[str] | None = None,
    file: Path | None = None,
    out_dir: Path = Path("./articles"),
    concurrency: int = 5,
    sites_js: Path | None = None,
    category: str | None = None,
) -> dict:
    import asyncio

    import httpx

    from .extract import article_to_txt, extract_article
    from .strategy import fetch_with_retries

    urls = list(urls or [])
    if file and file.exists():
        urls.extend(
            line.strip()
            for line in file.read_text().splitlines()
            if line.strip() and not line.startswith("#")
        )

    if not urls:
        return {"ok": False, "error": "no URLs provided"}

    js_path = sites_js or SITES_JS_DEFAULT
    sites = get_sites_map(js_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    sem = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:

        async def _fetch_one(u: str) -> dict:
            async with sem:
                domain = domain_from_url(u)
                strategy = sites.get(domain)
                try:
                    html, status, dom_result = await fetch_with_retries(
                        u, strategy, client
                    )
                    if status != 200:
                        return {"ok": False, "url": u, "error": f"HTTP {status}"}
                    article = extract_article(html, u, dom_result=dom_result)
                    if not article["text"]:
                        return {"ok": False, "url": u, "error": "extraction_failed"}
                    slug = _slugify(article["title"] or domain)

                    txt = article_to_txt(article)
                    txt_path = out_dir / slug / f"{slug}.txt"
                    txt_path.parent.mkdir(parents=True, exist_ok=True)
                    txt_path.write_text(txt, encoding="utf-8")

                    source_name = strategy.name if strategy and strategy.name else domain
                    mark_fetched(
                        u,
                        title=article["title"],
                        source_name=source_name,
                        content=article["text"],
                        category=category,
                        public_at=article.get("date") or None,
                    )

                    return {
                        "ok": True,
                        "url": u,
                        "title": article["title"],
                        "path": str(txt_path),
                    }
                except Exception as e:
                    return {"ok": False, "url": u, "error": str(e)}

        tasks = [_fetch_one(u) for u in urls]
        results = await asyncio.gather(*tasks)

    success = sum(1 for r in results if r.get("ok"))
    return {
        "ok": True,
        "total": len(urls),
        "success": success,
        "failed": len(urls) - success,
        "results": list(results),
    }


def install_browser() -> dict:
    import subprocess

    r = subprocess.run(
        [sys.executable, "-m", "playwright", "install", "chromium"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if r.returncode == 0:
        return {
            "ok": True,
            "message": "Chromium installed",
            "output": r.stdout.strip()[-200:],
        }
    return {
        "ok": False,
        "error": r.stderr.strip()[-200:],
        "recovery_command": "pip install playwright && python -m playwright install chromium",
    }


async def discover(
    domain: str, since: str = "7d", limit: int = 20, category: str | None = None,
    sites_js: Path | None = None,
) -> dict:
    from . import categories
    from .discover import discover as _discover

    sites = get_sites_map(sites_js or SITES_JS_DEFAULT)
    # Match crawl_sites()'s behavior: an unrecognized --category is treated as
    # "don't target a section" rather than a hard failure, so the same flag
    # behaves the same way regardless of which subcommand it's passed to.
    targeted_category = category if category and categories.is_valid_category(category) else None
    return await _discover(domain, since=since, limit=limit, category=targeted_category, strategy=sites.get(domain))


def list_categories() -> dict:
    from . import categories

    return {
        "ok": True,
        "categories": categories.CANONICAL_CATEGORIES,
        "site_types": categories.SITE_TYPES,
        "sites": categories.get_all_sites(),
    }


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
    from .crawl import crawl_sites as _crawl_sites

    return await _crawl_sites(
        sites=sites,
        since=since,
        limit=limit,
        out_dir=out_dir,
        concurrency=concurrency,
        progress=progress,
        sites_js=sites_js,
        category=category,
    )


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
    from .crawl import crawl_search as _crawl_search

    return await _crawl_search(
        query=query,
        site=site,
        since=since,
        limit=limit,
        out_dir=out_dir,
        concurrency=concurrency,
        progress=progress,
        sites_js=sites_js,
        category=category,
    )


def _slugify(text: str) -> str:
    import re

    text = re.sub(r"[^\w\s-]", "", text.lower())
    text = re.sub(r"[\s_]+", "-", text)
    return text[:80].strip("-") or "article"
