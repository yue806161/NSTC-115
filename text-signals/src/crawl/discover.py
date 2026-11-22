"""Discover recent articles from a supported site via RSS, sitemap, or homepage."""
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree as ET

import httpx

from .sites import SiteStrategy
from .strategy import TIMEOUT, UA_GOOGLEBOT, UA_NORMAL, build_headers

RSS_PATHS = ["/feed", "/rss", "/rss.xml", "/atom.xml", "/feeds/all", "/feed/rss",
             "/index.xml", "/rss/news", "/feed.xml"]


def strip_tracking_params(url: str) -> str:
    """Drop the query string and fragment from an article URL.

    Article permalinks rarely encode distinct content in query params --
    they're tracking noise (ft.com's ?syn-25a6b1a6=1, utm_* params, etc.) --
    so keeping them around causes the same article to be counted (and even
    fetched/saved) as several distinct "discovered" URLs.
    """
    parsed = urlparse(url)
    return parsed._replace(query="", fragment="").geturl()

SITEMAP_PATHS = ["/sitemap.xml", "/sitemap-index.xml", "/sitemap_index.xml",
                 "/news-sitemap.xml", "/sitemap-news.xml"]


def parse_since(since: str) -> datetime:
    """Parse --since value: 'today', 'Nd', or 'YYYY-MM-DD'."""
    now = datetime.now(timezone.utc)
    if since == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if re.match(r"^\d+d$", since):
        days = int(since[:-1])
        return now - timedelta(days=days)
    try:
        return datetime.strptime(since, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return now - timedelta(days=7)


async def discover(
    domain: str,
    since: str = "7d",
    limit: int = 20,
    category: str | None = None,
    strategy: SiteStrategy | None = None,
) -> dict:
    """Discover recent articles from domain. Returns {ok, domain, count, articles}.

    If `category` is given, discovery is targeted at that category's section on
    `domain` (config/site_categories.json) instead of the homepage/RSS/sitemap
    waterfall, and articles are tagged with that category. A category with no
    known section path for this domain is a failure, not a silent fallback to
    unfiltered discovery -- we'd rather say "don't know" than mislabel content.

    `strategy` is the domain's bypass strategy from sites.js (the same one
    fetch_with_retries uses) -- passing it lets the homepage/category-page
    scrape send the site's own referer/UA instead of a generic one. This
    matters: reuters.com returns HTTP 401 to a bare User-Agent header and 200
    to the exact same request with a Google referer attached, because that's
    the strategy sites.js already has on file for it.
    """
    if category is not None:
        from . import categories

        if not categories.is_valid_category(category):
            return {"ok": False, "domain": domain, "error": f"unknown category: {category}"}
        path = categories.get_category_path(domain, category)
        if path is None:
            return {
                "ok": False,
                "domain": domain,
                "error": f"no known '{category}' section for {domain}",
            }
        return await _discover_at_path(domain, since, limit, path, category, strategy)

    return await _discover_at_path(domain, since, limit, path="", category=None, strategy=strategy)


async def _discover_at_path(
    domain: str, since: str, limit: int, path: str, category: str | None,
    strategy: SiteStrategy | None = None,
) -> dict:
    since_dt = parse_since(since)
    articles: list[dict] = []
    source = ""

    if not path:
        async with httpx.AsyncClient(follow_redirects=True, timeout=TIMEOUT) as client:
            rss_articles = await _try_rss(client, domain, since_dt)
            if rss_articles:
                articles = rss_articles
                source = "rss"
            else:
                sitemap_articles = await _try_sitemap(client, domain, since_dt)
                if sitemap_articles:
                    articles = sitemap_articles
                    source = "sitemap"
            if not articles:
                # Try the homepage on this same connection first -- cheap, and
                # works for most domains (only reuters.com-style bot defenses
                # that flag the *connection* after failed probes on it need
                # the fresh-connection retry below, which costs an extra
                # TLS handshake).
                homepage_articles = await _try_homepage(client, domain, since_dt, path=path, strategy=strategy)
                if homepage_articles:
                    articles = homepage_articles
                    source = "homepage"

    if not articles:
        # Fresh connection: either category-targeted discovery (no RSS/sitemap
        # phase happened above to share a connection with), or the shared
        # connection's homepage attempt just failed. Some sites' bot defenses
        # flag the connection itself after several failed requests on it, and
        # still block a same-connection homepage request that would otherwise
        # succeed (200, real content) on a clean connection with the exact
        # same headers -- see reuters.com.
        async with httpx.AsyncClient(follow_redirects=True, timeout=TIMEOUT) as client:
            homepage_articles = await _try_homepage(client, domain, since_dt, path=path, strategy=strategy)
            if homepage_articles:
                articles = homepage_articles
                source = "homepage" if not path else "category_page"

    # Browser fallback: if HTTP methods all failed, use Playwright
    if not articles:
        browser_articles = await _try_browser_homepage(domain, since_dt, path=path or "/")
        if browser_articles:
            articles = browser_articles
            source = "browser"

    articles = articles[:limit]
    if category:
        for a in articles:
            a["category"] = category
    return {
        "ok": True,
        "domain": domain,
        "source": source or "none",
        "count": len(articles),
        "articles": articles,
    }


async def _try_rss(client: httpx.AsyncClient, domain: str, since: datetime) -> list[dict]:
    """Try common RSS feed paths."""
    base = f"https://www.{domain}"
    for path in RSS_PATHS:
        try:
            resp = await client.get(base + path, headers={"User-Agent": UA_NORMAL}, timeout=10)
            if resp.status_code == 200 and ("<rss" in resp.text[:500] or "<feed" in resp.text[:500] or "<atom" in resp.text[:500]):
                return _parse_rss(resp.text, since, domain)
        except Exception:
            continue
    return []


def _parse_rss(xml_text: str, since: datetime, domain: str) -> list[dict]:
    """Parse RSS/Atom XML into article list."""
    articles = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    ns = {"atom": "http://www.w3.org/2005/Atom", "dc": "http://purl.org/dc/elements/1.1/"}

    # RSS 2.0
    for item in root.iter("item"):
        title = _text(item, "title")
        link = _text(item, "link")
        pub_date = _text(item, "pubDate") or _text(item, "dc:date", ns)
        date = _parse_date(pub_date)
        if date and date < since:
            continue
        if link and title and _belongs_to_domain(link, domain):
            articles.append({"title": title, "url": strip_tracking_params(link), "date": str(date.date()) if date else "", "domain": domain})

    # Atom
    for entry in root.iter("{http://www.w3.org/2005/Atom}entry"):
        title = _text(entry, "{http://www.w3.org/2005/Atom}title")
        link_el = entry.find("{http://www.w3.org/2005/Atom}link")
        link = link_el.get("href", "") if link_el is not None else ""
        updated = _text(entry, "{http://www.w3.org/2005/Atom}updated") or _text(entry, "{http://www.w3.org/2005/Atom}published")
        date = _parse_date(updated)
        if date and date < since:
            continue
        if link and title and _belongs_to_domain(link, domain):
            articles.append({"title": title, "url": strip_tracking_params(link), "date": str(date.date()) if date else "", "domain": domain})

    return articles


def _belongs_to_domain(url: str, domain: str) -> bool:
    """Reject links that point off-domain (e.g. an embedded YouTube video in an
    RSS/sitemap entry, or a different company's domain that happens to contain
    ours as a trailing substring, like thomsonreuters.com vs reuters.com --
    a bare substring check would wrongly accept that as "on-domain")."""
    hostname = urlparse(url).hostname
    return bool(hostname and (hostname == domain or hostname.endswith("." + domain)))


async def _try_sitemap(client: httpx.AsyncClient, domain: str, since: datetime) -> list[dict]:
    """Try sitemap.xml for recent URLs."""
    base = f"https://www.{domain}"
    for path in SITEMAP_PATHS:
        try:
            resp = await client.get(base + path, headers={"User-Agent": UA_GOOGLEBOT}, timeout=10)
            if resp.status_code == 200 and "<urlset" in resp.text[:500]:
                return _parse_sitemap(resp.text, since, domain)
            if resp.status_code == 200 and "<sitemapindex" in resp.text[:500]:
                return await _parse_sitemap_index(client, resp.text, since, domain)
        except Exception:
            continue
    return []


def _parse_sitemap(xml_text: str, since: datetime, domain: str) -> list[dict]:
    """Parse sitemap XML."""
    articles = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    for url_el in root.findall(".//sm:url", ns):
        loc = _text(url_el, "sm:loc", ns)
        lastmod = _text(url_el, "sm:lastmod", ns)
        date = _parse_date(lastmod)
        if date and date < since:
            continue
        if loc and _belongs_to_domain(loc, domain) and _is_article_url(loc):
            articles.append({"title": "", "url": strip_tracking_params(loc), "date": str(date.date()) if date else "", "domain": domain})
    return articles


async def _parse_sitemap_index(client: httpx.AsyncClient, xml_text: str, since: datetime, domain: str) -> list[dict]:
    """Parse sitemap index, fetch most recent sub-sitemap."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    sitemaps = root.findall(".//sm:sitemap", ns)
    if not sitemaps:
        return []
    last_sm = sitemaps[-1]
    loc = _text(last_sm, "sm:loc", ns)
    if not loc:
        return []
    try:
        resp = await client.get(loc, headers={"User-Agent": UA_GOOGLEBOT}, timeout=10)
        if resp.status_code == 200:
            return _parse_sitemap(resp.text, since, domain)
    except Exception:
        pass
    return []


async def _try_homepage(
    client: httpx.AsyncClient, domain: str, since: datetime, path: str = "",
    strategy: SiteStrategy | None = None,
) -> list[dict]:
    """Extract article links from the homepage, or from `path` for category-targeted discovery.

    Uses the site's own bypass headers (referer/UA from sites.js) when given
    one, falling back to a generic UA otherwise -- some sites (reuters.com)
    401 a bare request and only let a request with their configured referer
    through.
    """
    base = f"https://www.{domain}"
    headers = build_headers(strategy) if strategy else {"User-Agent": UA_NORMAL}
    try:
        resp = await client.get(base + path, headers=headers, timeout=15)
        if resp.status_code != 200:
            return []
    except Exception:
        return []

    articles = []
    seen = set()
    for m in re.finditer(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>([^<]{5,120})</a>', resp.text):
        href = m.group(1)
        title = m.group(2).strip()
        url = strip_tracking_params(urljoin(base, href))
        if url in seen:
            continue
        if _belongs_to_domain(url, domain) and _is_article_url(url):
            seen.add(url)
            articles.append({"title": title, "url": url, "date": "", "domain": domain})
    return articles


_UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_UUID_SLUG_RE = re.compile(rf"^{_UUID_PATTERN}$", re.IGNORECASE)

# Path prefixes that are always section/topic/author/index pages, never a single
# article, even when they happen to have enough depth/length to pass the generic
# checks below (e.g. wsj.com's /news/author/joanna-stern or /video/browse/tech).
_NON_ARTICLE_PATH_PREFIXES = (
    "/video/", "/news/author/", "/news/types/", "/rankings/",
    "/topics/", "/topic/", "/section/", "/tag/", "/tags/",
    "/author/", "/authors/", "/podcasts/",
)

# Thresholds for the "long multi-word headline slug" rule (americanbanker.com's
# /news/{long-slug} shape, too shallow to pass the generic depth checks).
_LONG_SLUG_MIN_HYPHENS = 4
_LONG_SLUG_MIN_LENGTH = 25

# Path segments that read as article-section names -- combined with a path
# depth requirement below, since alone these are too common to be reliable.
_ARTICLE_KEYWORD_SEGMENTS = (
    "/article", "/story", "/news/", "/opinion/", "/world/", "/politics/",
    "/tech", "/science", "/business", "/finance",
)


def _is_article_url(url: str) -> bool:
    """Heuristic: URL looks like an individual article, not a section/topic/author page.

    Requires enough path depth so bare section/topic pages (e.g. wsj.com's
    /world/africa) aren't mistaken for individual articles, while still
    recognizing flat CMS slugs like ft.com/investorschronicle.co.uk's
    /content/{uuid} article URLs, and 2-segment /{section}/{long-headline-slug}
    URLs (e.g. americanbanker.com's /news/bank-id-vendor-traced-to-a-dark-web
    -license-sale), which have too little path depth to pass the generic
    depth-based checks otherwise.
    """
    path = urlparse(url).path
    segments = [s for s in path.split("/") if s]
    if not segments:
        return False
    # Must run before the UUID/date checks below: a dated or UUID-suffixed
    # URL under an excluded prefix (e.g. wsj.com's /video/2026/05/12/clip)
    # would otherwise match one of those first and never reach this check.
    if path.startswith(_NON_ARTICLE_PATH_PREFIXES):
        return False
    if _UUID_SLUG_RE.match(segments[-1]):
        return True
    if re.search(r"/\d{4}/\d{2}/", path):
        return True
    last = segments[-1]
    if (
        len(segments) >= 2
        and last.count("-") >= _LONG_SLUG_MIN_HYPHENS
        and len(last) > _LONG_SLUG_MIN_LENGTH
    ):
        return True
    if len(segments) >= 3 and any(seg in path for seg in _ARTICLE_KEYWORD_SEGMENTS):
        return True
    if len(segments) >= 3 and len(path) > 20:
        return True
    return False


def _text(el, tag: str, ns: dict | None = None) -> str:
    child = el.find(tag, ns) if ns else el.find(tag)
    return child.text.strip() if child is not None and child.text else ""


def _parse_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    for fmt in ["%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d",
                "%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z"]:
        try:
            dt = datetime.strptime(date_str.strip(), fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None



# Playwright-side port of _is_article_url()'s heuristic, generated from the
# same Python constants above (_NON_ARTICLE_PATH_PREFIXES, _UUID_PATTERN,
# _LONG_SLUG_MIN_*, _ARTICLE_KEYWORD_SEGMENTS) so the two can't drift apart --
# previously these were two independently hand-maintained copies and had
# already gone out of sync (the JS keyword list had 3 entries the Python one
# didn't).
_ARTICLE_HEURISTIC_JS = (
    """(domain) => {
        const articles = [];
        const seen = new Set();
        document.querySelectorAll('a[href]').forEach(a => {
            const href = a.href;
            if (!href) return;
            const cleanHref = href.split('?')[0].split('#')[0];
            if (seen.has(cleanHref)) return;
            const hostname = new URL(href).hostname;
            const belongsToDomain = hostname === domain || hostname.endsWith('.' + domain);
            const path = new URL(href).pathname;
            const segments = path.split('/').filter(Boolean);
            const nonArticlePrefixes = __NON_ARTICLE_PREFIXES__;
            const isNonArticlePrefix = nonArticlePrefixes.some(p => path.startsWith(p));
            const lastSeg = segments.length > 0 ? segments[segments.length - 1] : '';
            const isUuidSlug = new RegExp('^__UUID_PATTERN__$', 'i').test(lastSeg);
            const isLongHeadlineSlug = segments.length >= 2 &&
                (lastSeg.match(/-/g) || []).length >= __MIN_HYPHENS__ && lastSeg.length > __MIN_LENGTH__;
            const isArticle = !isNonArticlePrefix && (
                isUuidSlug ||
                isLongHeadlineSlug ||
                path.match(/\\/\\d{4}\\/\\d{2}\\//) ||
                (segments.length >= 3 && __KEYWORD_SEGMENTS__.some(s => path.includes(s)))
            );
            if (isArticle && belongsToDomain) {
                const title = a.textContent.trim().substring(0, 200);
                if (title.length > 10) {
                    seen.add(cleanHref);
                    articles.push({url: cleanHref, title: title});
                }
            }
        });
        return articles;
    }"""
    .replace("__NON_ARTICLE_PREFIXES__", json.dumps(list(_NON_ARTICLE_PATH_PREFIXES)))
    .replace("__UUID_PATTERN__", _UUID_PATTERN)
    .replace("__MIN_HYPHENS__", str(_LONG_SLUG_MIN_HYPHENS))
    .replace("__MIN_LENGTH__", str(_LONG_SLUG_MIN_LENGTH))
    .replace("__KEYWORD_SEGMENTS__", json.dumps(list(_ARTICLE_KEYWORD_SEGMENTS)))
)


async def _try_browser_homepage(domain: str, since: datetime, path: str = "/") -> list[dict]:
    """Use Playwright to load the homepage (or `path` for category-targeted discovery)
    and extract article links (Cloudflare bypass)."""
    try:
        from .browser import BrowserPool
    except ImportError:
        return []

    articles = []
    pool = BrowserPool(max_contexts=1)
    try:
        await pool.start()
        try:
            async with pool.page() as page:
                await page.goto(f"https://www.{domain}{path}", wait_until="domcontentloaded", timeout=20000)
                await page.wait_for_timeout(3000)

                links = await page.evaluate(_ARTICLE_HEURISTIC_JS, domain)

                for item in links:
                    url = item.get("url", "")
                    title = item.get("title", "")
                    date_match = re.search(r"/(\d{4})/(\d{2})/(\d{2})/", url)
                    date_str = ""
                    if date_match:
                        try:
                            dt = datetime(int(date_match.group(1)), int(date_match.group(2)), int(date_match.group(3)), tzinfo=timezone.utc)
                            if dt < since:
                                continue
                            date_str = str(dt.date())
                        except ValueError:
                            pass
                    articles.append({"title": title, "url": url, "date": date_str, "domain": domain})
        finally:
            await pool.stop()
    except Exception:
        pass
    return articles
