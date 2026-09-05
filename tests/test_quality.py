import pytest

from crawl.quality import (
    clean_blocked_text,
    has_content,
    has_full_article,
    is_blocked,
    looks_like_article,
)

LONG_ARTICLE_HTML = (
    "<html><body><article>" + "<p>Paragraph with plenty of real words in it.</p>" * 10 + "</article></body></html>"
)


def test_has_content_rejects_short_html():
    assert not has_content("<html></html>")


def test_has_content_accepts_article_tag():
    assert has_content("<article>" + "x" * 500 + "</article>")


def test_has_full_article_counts_paragraph_text():
    assert has_full_article(LONG_ARTICLE_HTML)


def test_has_full_article_rejects_thin_content():
    assert not has_full_article("<p>short</p>")


@pytest.mark.parametrize("marker", [
    "Subscribe to continue reading",
    "This article is for subscribers",
    "Premium content",
])
def test_is_blocked_detects_paywall_markers(marker):
    assert is_blocked(f"<html><body>{marker}</body></html>")


def test_is_blocked_detects_akamai_access_denied_block_page():
    # Regression test: cnbc.com sometimes serves an Akamai edge "Access Denied"
    # page instead of the article. It was passing every existing check (200
    # status, >200 chars, no known paywall marker) and getting saved as if it
    # were real article content.
    html = (
        'Access Denied\n\nYou don\'t have permission to access '
        '"http://www.cnbc.com/2026/09/04/some-story.html" on this server.\n'
        "Reference #18.4e4aaf8b.1788608454.72639433\n"
        "https://errors.edgesuite.net/18.4e4aaf8b.1788608454.72639433"
    )
    assert is_blocked(html)


def test_is_blocked_detects_akamai_reference_only_variant():
    # A shorter variant of the same block page that omits the "Access Denied"
    # header text but still names the Akamai error host.
    html = (
        "Reference #18.4e4aaf8b.1788608451.72638254\n"
        "https://errors.edgesuite.net/18.4e4aaf8b.1788608451.72638254"
    )
    assert is_blocked(html)


def test_is_blocked_false_for_clean_html():
    assert not is_blocked(LONG_ARTICLE_HTML)


def test_clean_blocked_text_truncates_at_marker():
    text = "Real content here.\nSubscribe to continue reading\nHidden paywall text"
    assert clean_blocked_text(text) == "Real content here."


def test_clean_blocked_text_no_marker_passthrough():
    text = "Just a normal article with no paywall markers at all."
    assert clean_blocked_text(text) == text


def test_clean_blocked_text_strips_trailing_sign_in():
    text = "Real content.\nSign in"
    assert clean_blocked_text(text) == "Real content."


def test_looks_like_article_accepts_normal_prose():
    text = "\n".join(f"This is paragraph number {i} with several ordinary words in it." for i in range(5))
    assert looks_like_article(text)


def test_looks_like_article_rejects_teaser_card_dump():
    # Regression test: a WSJ-style topic/collection page whose "content" is
    # several unrelated teaser cards, each leaving a broken "By" byline and a
    # bare comment-count number once flattened to plain text.
    text = "\n".join([
        "Some teaser headline about one story.",
        "By",
        "97",
        "A different teaser headline about an unrelated story.",
        "By",
        "12",
        "Yet another unrelated teaser headline.",
        "By",
        "3",
    ])
    assert not looks_like_article(text)


def test_looks_like_article_rejects_empty_text():
    assert not looks_like_article("")
