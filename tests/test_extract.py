from crawl.extract import (
    _clean_paywall_text,
    _extract_author,
    _extract_date,
    _extract_title,
    _looks_like_article,
    article_to_txt,
    extract_article,
)

SAMPLE_HTML = """
<html><head><title>Test Headline | Example News</title></head>
<body>
<article>
<h1>Test Headline</h1>
<p>This is the first paragraph of a fairly ordinary news article about
something interesting happening in the world today, with enough words
to satisfy trafilatura's extraction heuristics for a real paragraph.</p>
<p>This is the second paragraph with more details and context about the
same story, continuing the narrative for a good while longer here.</p>
<p>Subscribe to continue reading</p>
<p>This paragraph should be cut off because it comes after the paywall
marker text and should never appear in the cleaned output.</p>
</article>
</body></html>
"""

SAMPLE_METADATA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader>
    <fileDesc>
      <titleStmt>
        <title type="main">Test Headline</title>
        <author><persName>Jane Doe</persName></author>
      </titleStmt>
      <sourceDesc>
        <bibl>Test Headline, Example News, 2024-03-05</bibl>
        <biblFull>
          <publicationStmt>
            <date>2024-03-05</date>
          </publicationStmt>
        </biblFull>
      </sourceDesc>
    </fileDesc>
  </teiHeader>
</TEI>"""


def test_extract_article_uses_dom_result_when_available():
    dom_result = {"title": "DOM Title", "text": "x" * 250}
    article = extract_article("<html></html>", "https://example.com/a", dom_result=dom_result)
    assert article["title"] == "DOM Title"
    assert article["author"] == ""
    assert article["date"] == ""
    assert len(article["text"]) == 250


def test_extract_article_ignores_short_dom_result():
    # dom_result text under 200 chars should NOT be trusted; falls through to trafilatura.
    dom_result = {"title": "DOM Title", "text": "short"}
    article = extract_article(SAMPLE_HTML, "https://example.com/a", dom_result=dom_result)
    assert article["title"] == "Test Headline"


def test_extract_article_via_trafilatura():
    article = extract_article(SAMPLE_HTML, "https://example.com/a")
    assert article["title"] == "Test Headline"
    assert "first paragraph" in article["text"]
    assert "Subscribe to continue reading" not in article["text"]
    assert "should be cut off" not in article["text"]


def test_extract_title_strips_site_suffix():
    html = "<html><head><title>My Story | Example News</title></head></html>"
    assert _extract_title(html, None) == "My Story"


def test_extract_title_prefers_metadata_when_present():
    html = "<html><head><title>Fallback | Site</title></head></html>"
    assert _extract_title(html, SAMPLE_METADATA) == "Test Headline"


def test_extract_author_from_metadata():
    assert _extract_author(SAMPLE_METADATA) == "Jane Doe"


def test_extract_author_missing_metadata():
    assert _extract_author(None) == ""
    assert _extract_author("<TEI></TEI>") == ""


def test_extract_date_matches_date_element():
    # Regression test: trafilatura emits <date>YYYY-MM-DD</date>, not when="...".
    assert _extract_date(SAMPLE_METADATA) == "2024-03-05"


def test_extract_date_missing():
    assert _extract_date(None) == ""
    assert _extract_date("<TEI></TEI>") == ""


def test_clean_paywall_text_truncates_at_marker():
    text = "Real content here.\nSubscribe to continue reading\nHidden paywall text"
    cleaned = _clean_paywall_text(text)
    assert cleaned == "Real content here."


def test_clean_paywall_text_no_marker_passthrough():
    text = "Just a normal article with no paywall markers at all."
    assert _clean_paywall_text(text) == text


def test_clean_paywall_text_strips_trailing_sign_in():
    text = "Real content.\nSign in"
    assert _clean_paywall_text(text) == "Real content."


def test_article_to_txt_includes_all_fields():
    article = {
        "title": "A Title",
        "author": "An Author",
        "date": "2024-01-01",
        "url": "https://example.com/a",
        "text": "Body text.",
    }
    txt = article_to_txt(article)
    assert "Title: A Title" in txt
    assert "Author: An Author" in txt
    assert "Date: 2024-01-01" in txt
    assert "Source: https://example.com/a" in txt
    assert "Body text." in txt


def test_looks_like_article_accepts_normal_prose():
    text = "\n".join(f"This is paragraph number {i} with several ordinary words in it." for i in range(5))
    assert _looks_like_article(text)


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
    assert not _looks_like_article(text)


def test_looks_like_article_rejects_empty_text():
    assert not _looks_like_article("")


def test_extract_article_blanks_text_for_teaser_card_dom_result():
    dom_result = {
        "title": "Commercial Real Estate",
        "text": "\n".join(
            ["Teaser one about hotels.", "By", "97", "Teaser two about offices.", "By", "12"]
            * 5
        ),
    }
    article = extract_article("<html></html>", "https://example.com/section", dom_result=dom_result)
    assert article["text"] == ""


def test_article_to_txt_omits_empty_fields():
    article = {"title": "", "author": "", "date": "", "url": "", "text": "Body only."}
    txt = article_to_txt(article)
    assert "Title:" not in txt
    assert "Author:" not in txt
    assert "Body only." in txt
