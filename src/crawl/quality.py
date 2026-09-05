"""Content-quality checks: is this actually the article we asked for, or a
paywall teaser, a bot-block interstitial, or a section/listing page pretending
to be one.

These checks used to be split across strategy.py (raw-HTML checks run during
the fetch retry loop) and extract.py (post-extraction text checks) even though
they're all answering the same underlying question at different stages of the
same pipeline: fetch_with_retries() decides whether a *response* is worth
keeping, extract_article() decides whether the *extracted text* is worth
keeping. Centralizing them here means the block-marker list, the paywall
cleanup, and the teaser-card detector each have exactly one definition.

is_article_url() in discover.py is deliberately NOT here: it's a pre-fetch
check on a bare URL's shape, not on fetched content, and belongs with the
discovery logic it filters.
"""
import re

# Phrases that mean "this page is not the article" -- a paywall prompt, a
# subscribe-to-continue teaser, or a CDN/WAF block interstitial (Cloudflare's
# "security verification", Akamai's "Access Denied"). Grouped under one name
# because callers only ever care about the yes/no, not which kind it is.
_BLOCK_MARKERS = [
    "log in or create an account to continue",
    "subscribe to continue reading",
    "sign in to continue",
    "create a free account to continue",
    "this article is for subscribers",
    "to read the full story",
    "register for free to continue reading",
    "already a subscriber? sign in",
    "want to read more?",
    "unlock this article",
    "premium content",
    "members only",
    "try unlimited access",
    "join ft edit",
    "subscribe to premium",
    "subscribe to read",
    "security verification",
    "we apologise for any inconvenience",
    "we apologize for any inconvenience",
    "you don't have permission to access",
    "errors.edgesuite.net",
    "access denied",
]

# Paywall lead-in phrases that leak into extracted text; anything from the
# first occurrence onward is truncated (see clean_blocked_text()).
_TRUNCATE_MARKERS = [
    "Enjoying our latest content?",
    "Log in or create an account to continue",
    "Subscribe to continue reading",
    "Already a subscriber? Sign in",
    "Sign in to continue",
    "Create a free account to continue",
    "Register for free to continue reading",
    "Want to read more?",
    "Access the most recent journalism",
    "Explore the latest features & opinion",
]

_TRUNCATE_TRAILING_TAILS = ["\nor\n", "\nor", "\nSign in", "\nLog in", "\nSubscribe"]


def has_content(html: str) -> bool:
    """Whether HTML has meaningful content (not just a paywall/redirect shell)."""
    if len(html) < 500:
        return False
    lower = html.lower()
    if "<article" in lower or "articlebody" in lower or "article-body" in lower:
        return True
    if lower.count("<p") > 3:
        return True
    return len(html) > 5000


def has_full_article(html: str) -> bool:
    """Whether HTML likely contains a full article (not just the first paragraph)."""
    paragraphs = re.findall(r"<p[^>]*>(.+?)</p>", html, re.DOTALL)
    total_text = sum(len(re.sub(r"<[^>]+>", "", p)) for p in paragraphs)
    return total_text > 800 or len(paragraphs) > 5


def is_blocked(html_or_text: str) -> bool:
    """Whether this looks like a paywall prompt or a bot-block interstitial
    rather than the article -- works on raw HTML or already-extracted text."""
    lower = html_or_text.lower()
    return any(m in lower for m in _BLOCK_MARKERS)


def clean_blocked_text(text: str) -> str:
    """Trim a paywall/login prompt that leaked into extracted text."""
    for marker in _TRUNCATE_MARKERS:
        idx = text.find(marker)
        if idx > 0:
            text = text[:idx].rstrip()

    for tail in _TRUNCATE_TRAILING_TAILS:
        if text.endswith(tail):
            text = text[: -len(tail)].rstrip()

    return text.strip()


def looks_like_article(text: str) -> bool:
    """Whether extracted text reads like one article, not a section/collection
    page whose "content" is a pile of concatenated teaser cards.

    Teaser-card layouts (e.g. a topic/collection page listing several
    unrelated stories) leave behind broken byline/comment-count placeholders
    once everything is flattened to plain text: a bare "By" with no name
    attached, or a bare number sitting alone on its own line (a comment
    count with the surrounding markup stripped). A genuine article's
    paragraphs are prose, so lines matching either almost never occur --
    several of them appearing together is a reliable tell that this is a
    listing of headlines, not a single article.

    This is a floor, not a ceiling: it only catches the concatenated-teaser-
    card shape. A short "About us" page reads the same as a short real
    article structurally, and isn't something this can detect.
    """
    if not text:
        return False
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return False
    placeholder_lines = sum(
        1 for ln in lines if ln in ("By", "By,") or re.fullmatch(r"\d{1,4}", ln)
    )
    return placeholder_lines < 3
