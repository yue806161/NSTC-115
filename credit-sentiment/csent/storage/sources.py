"""Raw articles, read-only.

    SQLiteSource  news-to-db's SQLite `news` table, opened with mode=ro
    MongoSource   the FinancialTimes / WSJ collections; only find() is used

Both follow the ArticleSource interface, so the stages never care which
one they read from. open_source() picks one from the config.
"""
from __future__ import annotations

import os
import re
import sqlite3
from typing import Iterator, Protocol

from csent.config import Config
from csent.dates import to_date


class ArticleSource(Protocol):
    def iter_articles(self, source: str = "all") -> Iterator[dict]: ...
    def get_by_ids(self, ids: list[str]) -> Iterator[dict]: ...
    def close(self) -> None: ...


def source_label(publication_title: str | None) -> str | None:
    """'Financial Times; London (UK)' -> 'FT'. ProQuest text sometimes has
    stray spaces inside words ('Financia l Times'), so spaces are dropped."""
    if not publication_title:
        return None
    t = re.sub(r"\s+", "", publication_title).lower()
    if "financialtimes" in t:
        return "FT"
    if "wallstreetjournal" in t:
        return "WSJ"
    return None


class SQLiteSource:
    def __init__(self, path):
        if not path.exists():
            raise FileNotFoundError(f"SQLite source not found: {path}")
        self.conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row
        self.columns = {r[1] for r in self.conn.execute("PRAGMA table_info(news)")}

    def _select(self) -> str:
        # Older news.db files have no `section` column.
        section = "section" if "section" in self.columns else "NULL AS section"
        return f"SELECT proquest_id, publication_title, title, {section}, publication_date, full_text FROM news"

    @staticmethod
    def _to_article(row) -> dict:
        return {
            "id": row["proquest_id"],
            "source": source_label(row["publication_title"]),
            "title": row["title"],
            "section": row["section"],
            "publication_date": to_date(row["publication_date"]),
            "full_text": row["full_text"],
        }

    def iter_articles(self, source: str = "all") -> Iterator[dict]:
        for row in self.conn.execute(self._select() + " ORDER BY proquest_id"):
            art = self._to_article(row)
            if source == "all" or art["source"] == source:
                yield art

    def get_by_ids(self, ids: list[str]) -> Iterator[dict]:
        for start in range(0, len(ids), 500):
            chunk = ids[start : start + 500]
            marks = ",".join("?" * len(chunk))
            for row in self.conn.execute(self._select() + f" WHERE proquest_id IN ({marks})", chunk):
                yield self._to_article(row)

    def close(self) -> None:
        self.conn.close()


class MongoSource:
    PROJECTION = {"title": 1, "section": 1, "publication_date": 1, "full_text": 1}

    def __init__(self, uri: str | None, db_name: str, collections: dict[str, str]):
        from pymongo import MongoClient

        uri = uri or os.environ.get("MONGODB_URI", "mongodb://localhost:27017")
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.client.admin.command("ping")
        self.db = self.client[db_name]
        self.collections = collections

    def _labels(self, source: str) -> list[str]:
        return list(self.collections) if source == "all" else [source]

    @staticmethod
    def _to_article(doc: dict, label: str) -> dict:
        return {
            "id": str(doc["_id"]),
            "source": label,
            "title": doc.get("title"),
            "section": doc.get("section"),
            "publication_date": to_date(doc.get("publication_date")),
            "full_text": doc.get("full_text"),
        }

    def iter_articles(self, source: str = "all") -> Iterator[dict]:
        for label in self._labels(source):
            cursor = self.db[self.collections[label]].find({}, self.PROJECTION, no_cursor_timeout=True)
            try:
                for doc in cursor.sort("_id", 1):
                    yield self._to_article(doc, label)
            finally:
                cursor.close()

    def get_by_ids(self, ids: list[str]) -> Iterator[dict]:
        for label in self._labels("all"):
            coll = self.db[self.collections[label]]
            for start in range(0, len(ids), 1000):
                for doc in coll.find({"_id": {"$in": ids[start : start + 1000]}}, self.PROJECTION):
                    yield self._to_article(doc, label)

    def close(self) -> None:
        self.client.close()


def open_source(cfg: Config) -> ArticleSource:
    s = cfg["source"]
    if s["backend"] == "sqlite":
        return SQLiteSource(cfg.path(s["sqlite_path"]))
    if s["backend"] == "mongo":
        return MongoSource(s.get("mongo_uri"), s["mongo_db"], s["mongo_collections"])
    raise ValueError(f"unknown source backend: {s['backend']}")


def article_filter(cfg: Config):
    """Predicate for the `filters` block: enough words, inside the date range,
    not in an excluded section."""
    f = cfg["filters"]
    excluded = {x.lower() for x in f.get("exclude_sections") or []}
    date_from, date_to = to_date(f.get("date_from")), to_date(f.get("date_to"))
    min_words = int(f.get("min_words") or 1)

    def keep(art: dict) -> bool:
        if len((art["full_text"] or "").split()) < min_words:
            return False
        if date_from or date_to:
            d = art["publication_date"]
            if d is None or (date_from and d < date_from) or (date_to and d > date_to):
                return False
        return not (art["section"] and art["section"].strip().lower() in excluded)

    return keep


def iter_filtered(source: ArticleSource, cfg: Config, which: str = "all") -> Iterator[dict]:
    keep = article_filter(cfg)
    return (art for art in source.iter_articles(which) if keep(art))
