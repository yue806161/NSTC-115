"""Read raw articles (read-only) and store pipeline results.

Sources:  SQLite file written by news-to-db (opened with mode=ro), or the
          MongoDB collections FinancialTimes / WSJ (only find() is used).
Results:  a separate SQLite file (output/results.db), or MongoDB collections
          named credit_<table>. Writing to MongoDB needs allow_write=True
          (the --write flag); otherwise nothing is sent and a dry-run line
          is logged.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from datetime import date, datetime, time, timezone
from typing import Iterable, Iterator

from csent.config import Config
from csent.dates import to_date

log = logging.getLogger(__name__)

ARTICLE_FIELDS = ["id", "source", "title", "section", "publication_date", "full_text"]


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


# --------------------------------------------------------------------------- sources


class SQLiteSource:
    """news-to-db's SQLite `news` table, opened read-only."""

    def __init__(self, path):
        if not path.exists():
            raise FileNotFoundError(f"SQLite source not found: {path}")
        self.conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row
        self.columns = {r[1] for r in self.conn.execute("PRAGMA table_info(news)")}

    def _select(self) -> str:
        # Older news.db files have no `section` column.
        section = "section" if "section" in self.columns else "NULL AS section"
        return (
            f"SELECT proquest_id, publication_title, title, {section}, "
            "publication_date, full_text FROM news"
        )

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
    """FinancialTimes / WSJ collections. Only find() is ever called."""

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

    def _to_article(self, doc: dict, label: str) -> dict:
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
                chunk = ids[start : start + 1000]
                for doc in coll.find({"_id": {"$in": chunk}}, self.PROJECTION):
                    yield self._to_article(doc, label)

    def close(self) -> None:
        self.client.close()


def open_source(cfg: Config):
    s = cfg["source"]
    if s["backend"] == "sqlite":
        return SQLiteSource(cfg.path(s["sqlite_path"]))
    if s["backend"] == "mongo":
        return MongoSource(s.get("mongo_uri"), s["mongo_db"], s["mongo_collections"])
    raise ValueError(f"unknown source backend: {s['backend']}")


def iter_filtered(source, cfg: Config, which: str = "all") -> Iterator[dict]:
    """Articles that have text and are not in an excluded section."""
    f = cfg["filters"]
    excluded = {x.lower() for x in f.get("exclude_sections") or []}
    date_from, date_to = to_date(f.get("date_from")), to_date(f.get("date_to"))
    for art in source.iter_articles(which):
        if not (art["full_text"] or "").strip():
            continue
        if date_from or date_to:
            d = art["publication_date"]
            if d is None or (date_from and d < date_from) or (date_to and d > date_to):
                continue
        if art["section"] and art["section"].strip().lower() in excluded:
            continue
        yield art


# --------------------------------------------------------------------------- results

# table -> columns (besides `id`). List/dict values are stored as JSON in SQLite.
TABLES = {
    "clean_tokens": ["source", "publication_date", "n_tokens", "tokens"],
    "topic_selection": ["source", "publication_date", "method", "score", "selected"],
    "sentiment_articles": [
        "source", "publication_date", "n_sentences", "n_positive", "n_negative", "n_neutral", "score",
    ],
    "sentiment_sentences": ["article_id", "idx", "sentence", "label", "p_positive", "p_negative", "p_neutral"],
}
JSON_COLUMNS = {"tokens"}


class SQLiteStore:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        for table, cols in TABLES.items():
            defs = ", ".join(cols)
            self.conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, {defs})")
        self.conn.commit()

    def existing_ids(self, table: str) -> set[str]:
        return {r[0] for r in self.conn.execute(f"SELECT id FROM {table}")}

    def upsert(self, table: str, rows: list[dict]) -> int:
        if not rows:
            return 0
        cols = ["id"] + TABLES[table]
        sql = f"INSERT OR REPLACE INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
        self.conn.executemany(sql, [[_sqlite_value(c, r.get(c)) for c in cols] for r in rows])
        self.conn.commit()
        return len(rows)

    def delete_where(self, table: str, column: str, values: list[str]) -> None:
        for start in range(0, len(values), 500):
            chunk = values[start : start + 500]
            self.conn.execute(
                f"DELETE FROM {table} WHERE {column} IN ({','.join('?' * len(chunk))})", chunk
            )
        self.conn.commit()

    def read(self, table: str, where: str | None = None) -> list[dict]:
        cur = self.conn.execute(f"SELECT * FROM {table}" + (f" WHERE {where}" if where else ""))
        names = [d[0] for d in cur.description]
        out = []
        for row in cur:
            rec = dict(zip(names, row))
            for c in JSON_COLUMNS & rec.keys():
                rec[c] = json.loads(rec[c]) if rec[c] is not None else None
            if rec.get("publication_date"):
                rec["publication_date"] = to_date(rec["publication_date"])
            out.append(rec)
        return out

    def close(self) -> None:
        self.conn.close()


def _sqlite_value(col: str, value):
    if col in JSON_COLUMNS and value is not None:
        return json.dumps(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


class MongoStore:
    """Writes only to <prefix><table> collections, never to the raw ones."""

    def __init__(self, uri: str | None, db_name: str, prefix: str, allow_write: bool):
        from pymongo import MongoClient

        if not prefix:
            raise ValueError("output.mongo_prefix must be non-empty")
        uri = uri or os.environ.get("MONGODB_URI", "mongodb://localhost:27017")
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.client.admin.command("ping")
        self.db = self.client[db_name]
        self.prefix = prefix
        self.allow_write = allow_write

    def _coll(self, table: str):
        return self.db[self.prefix + table]

    def existing_ids(self, table: str) -> set[str]:
        return {d["_id"] for d in self._coll(table).find({}, {"_id": 1})}

    def upsert(self, table: str, rows: list[dict]) -> int:
        if not rows:
            return 0
        if not self.allow_write:
            log.info("dry run: would write %d rows to %s (add --write)", len(rows), self.prefix + table)
            return 0
        from pymongo import ReplaceOne

        ops = []
        for r in rows:
            doc = {c: _mongo_value(r.get(c)) for c in TABLES[table]}
            ops.append(ReplaceOne({"_id": r["id"]}, doc, upsert=True))
        self._coll(table).bulk_write(ops, ordered=False)
        return len(rows)

    def delete_where(self, table: str, column: str, values: list[str]) -> None:
        if not self.allow_write:
            log.info("dry run: would delete old %s rows for %d ids", table, len(values))
            return
        self._coll(table).delete_many({column: {"$in": values}})

    def read(self, table: str, where: dict | None = None) -> list[dict]:
        out = []
        for d in self._coll(table).find(where or {}):
            d["id"] = d.pop("_id")
            d["publication_date"] = to_date(d.get("publication_date"))
            out.append(d)
        return out

    def close(self) -> None:
        self.client.close()


def _mongo_value(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return value


def open_store(cfg: Config, allow_write: bool = False):
    o = cfg["output"]
    if o["backend"] == "sqlite":
        return SQLiteStore(cfg.path(o["sqlite_path"]))
    if o["backend"] == "mongo":
        uri = o.get("mongo_uri") or cfg["source"].get("mongo_uri")
        return MongoStore(uri, o["mongo_db"], o["mongo_prefix"], allow_write)
    raise ValueError(f"unknown output backend: {o['backend']}")


def selected_ids(store) -> list[str]:
    if isinstance(store, SQLiteStore):
        rows = store.read("topic_selection", "selected = 1")
    else:
        rows = store.read("topic_selection", {"selected": 1})
    return sorted(r["id"] for r in rows)


def batched(items: Iterable, size: int) -> Iterator[list]:
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch
