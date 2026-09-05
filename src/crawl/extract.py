"""Article extraction: HTML → Pure Text (.txt)."""
import re

import trafilatura

from .quality import clean_blocked_text, looks_like_article


def extract_article(html: str, url: str, dom_result: dict | None = None) -> dict:
    """Extract article content from HTML. Returns dict with title, author, date, text, url."""
    if dom_result and dom_result.get("text") and len(dom_result["text"]) > 200:
        text = clean_blocked_text(dom_result["text"])
        return {
            "title": dom_result.get("title", ""),
            "author": "",
            "date": "",
            "text": text if looks_like_article(text) else "",
            "url": url,
        }

    # 提取純文字內文
    result = trafilatura.extract(
        html,
        url=url,
        include_images=False,
        include_links=False,
        include_tables=True,
        output_format="txt",
        favor_precision=False,
        favor_recall=True,
    )

    # 提取 metadata（標題、作者、時間）
    metadata = trafilatura.extract(
        html,
        url=url,
        output_format="xmltei",
        include_images=False,
        favor_recall=True,
    )

    title = _extract_title(html, metadata)
    author = _extract_author(metadata)
    date = _extract_date(metadata)
    text_content = clean_blocked_text(result or "")
    if not looks_like_article(text_content):
        text_content = ""

    return {
        "title": title,
        "author": author,
        "date": date,
        "text": text_content,
        "url": url,
    }


def article_to_txt(article: dict) -> str:
    """Format extracted article into a clean plain text string."""
    lines = []
    
    # 標題
    if article.get("title"):
        lines.append(f"Title: {article['title']}")
    
    # 作者與日期
    if article.get("author"):
        lines.append(f"Author: {article['author']}")
    if article.get("date"):
        lines.append(f"Date: {article['date']}")
    
    # 來源網址
    if article.get("url"):
        lines.append(f"Source: {article['url']}")
    
    lines.append("-" * 40)
    lines.append("")

    # 內文清洗與附加
    text = article.get("text", "")
    lines.append(text.strip())

    return "\n".join(lines)


def _extract_title(html: str, metadata: str | None) -> str:
    m = re.search(r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE)
    title = m.group(1).strip() if m else ""
    if metadata:
        m2 = re.search(r"<title[^>]*>([^<]+)</title>", metadata)
        if m2:
            title = m2.group(1).strip()
    return title.split("|")[0].split(" - ")[0].strip()


def _extract_author(metadata: str | None) -> str:
    if not metadata:
        return ""
    m = re.search(r'<author[^>]*>.*?<persName>([^<]+)</persName>', metadata, re.DOTALL)
    return m.group(1).strip() if m else ""


def _extract_date(metadata: str | None) -> str:
    if not metadata:
        return ""
    m = re.search(r'<date>(\d{4}-\d{2}-\d{2})</date>', metadata)
    return m.group(1) if m else ""

