"""鉅亨網(cnyes.com)財經新聞爬蟲。

來源選擇原因:robots.txt 對一般爬蟲全站 Allow,未如 Reuters / CNBC /
Yahoo Finance / Google 新聞等站點將 AI 爬蟲個別列入 Disallow 名單。

抓取邏輯:
1. 透過官方 RSS(news.cnyes.com/rss/v1/news/category/<cat>)取得文章清單與連結
2. 逐篇 GET 文章頁面,解析 <script type="application/ld+json"> 內的
   NewsArticle 結構化資料(比 CSS class 穩定,不受版面改版影響)
3. 寫入 CSV,欄位對應 schema.sql 的文章綱要
"""
from __future__ import annotations

import csv
import time
import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from utills.date import get_current_date

USER_AGENT = "NSTC115-CreditRiskTextResearch/0.1 (academic research; contact: yue806161@gmail.com)"
RSS_URL = "https://news.cnyes.com/rss/v1/news/category/{category}"
REQUEST_DELAY_SEC = 1.5  # 禮貌性節流,避免對站方造成負擔


@dataclass
class Article:
    article_id: str
    source: str
    published_at: str | None
    title: str
    authors: str | None
    full_text: str | None
    category_tags: str | None
    source_url: str
    retrieved_at: str
    license_note: str


def fetch_article_urls(category: str = "all", limit: int = 20) -> list[str]:
    """從 RSS 取得文章連結清單。"""
    resp = requests.get(
        RSS_URL.format(category=category),
        headers={"User-Agent": USER_AGENT},
        timeout=20,
    )
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "xml")
    links = [item.link.text.strip() for item in soup.find_all("item") if item.link]
    return links[:limit]


def _extract_news_article_jsonld(soup: BeautifulSoup) -> dict | None:
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        if data.get("@type") == "NewsArticle":
            return data
    return None


def fetch_article(url: str) -> Article | None:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    data = _extract_news_article_jsonld(soup)
    if data is None:
        return None

    match = re.search(r"/news/id/(\d+)", url)
    article_id = f"cnyes-{match.group(1)}" if match else url

    authors = data.get("author")
    if isinstance(authors, list):
        author_names = "; ".join(
            a.get("name", "") for a in authors if a.get("@type") == "Person"
        )
    else:
        author_names = (authors or {}).get("name") if isinstance(authors, dict) else None

    return Article(
        article_id=article_id,
        source="cnyes",
        published_at=data.get("datePublished"),
        title=data.get("headline", "").split(" | ")[0].strip(),
        authors=author_names or None,
        full_text=data.get("articleBody"),
        category_tags=data.get("keywords"),
        source_url=url,
        retrieved_at=get_current_date(),
        license_note="cnyes.com robots.txt 全站 Allow,未列入 AI 爬蟲封鎖名單",
    )


def save_to_csv(articles: list[Article], out_path: str) -> None:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(Article.__annotations__.keys()))
        writer.writeheader()
        for a in articles:
            writer.writerow(asdict(a))


def main(category: str = "all", limit: int = 20, out_path: str = "articles/cnyes.csv") -> None:
    urls = fetch_article_urls(category=category, limit=limit)
    articles: list[Article] = []
    for url in urls:
        try:
            article = fetch_article(url)
        except requests.RequestException as e:
            print(f"跳過 {url}:{e}")
            continue
        if article:
            articles.append(article)
        time.sleep(REQUEST_DELAY_SEC)
    save_to_csv(articles, out_path)
    print(f"抓取完成,共 {len(articles)} 篇文章,已存至 {out_path}")


if __name__ == "__main__":
    main()
