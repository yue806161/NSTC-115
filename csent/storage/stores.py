"""Pipeline results, kept apart from the raw articles.

    SQLiteStore  a separate SQLite file (output/...db)
    MongoStore   collections named <prefix><table>; writes only with
                 allow_write=True (the --write flag), otherwise dry run

Both follow the ResultStore interface. open_store() picks one from the config.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import date, datetime, time, timezone
from typing import Protocol

from csent.config import Config
from csent.dates import to_date

log = logging.getLogger(__name__)

# table -> columns besides `id`. List values are stored as JSON in SQLite.
TABLES = {
    "clean_tokens": ["source", "publication_date", "n_tokens", "tokens", "entities", "sentiment_words"],
    "topic_selection": ["source", "publication_date", "method", "score", "selected"],
    "sentiment_articles": [
        "source", "publication_date", "n_sentences", "n_positive", "n_negative", "n_neutral", "score",
    ],
    "sentiment_sentences": [
        "article_id", "idx", "sentence", "label", "p_positive", "p_negative", "p_neutral",
        "entities", "sentiment_words",
    ],
}
JSON_COLUMNS = {"tokens", "entities", "sentiment_words"}


class ResultStore(Protocol):
    def existing_ids(self, table: str) -> set[str]: ...
    def upsert(self, table: str, rows: list[dict]) -> int: ...
    def delete_where(self, table: str, column: str, values: list[str]) -> None: ...
    def read(self, table: str) -> list[dict]: ...
    def get_by_ids(self, table: str, ids: list[str]) -> list[dict]: ...
    def selected_ids(self) -> list[str]: ...
    def close(self) -> None: ...


class SQLiteStore:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        for table, cols in TABLES.items():
            self.conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, {', '.join(cols)})")
            # Add columns introduced after the table was created.
            have = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            for col in cols:
                if col not in have:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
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
            self.conn.execute(f"DELETE FROM {table} WHERE {column} IN ({','.join('?' * len(chunk))})", chunk)
        self.conn.commit()

    def read(self, table: str, where: str | None = None, params: list | None = None) -> list[dict]:
        cur = self.conn.execute(f"SELECT * FROM {table}" + (f" WHERE {where}" if where else ""), params or [])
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

    def get_by_ids(self, table: str, ids: list[str]) -> list[dict]:
        out = []
        for start in range(0, len(ids), 500):
            chunk = list(ids[start : start + 500])
            out += self.read(table, f"id IN ({','.join('?' * len(chunk))})", chunk)
        return out

    def selected_ids(self) -> list[str]:
        return sorted(r["id"] for r in self.read("topic_selection", "selected = 1"))

    def close(self) -> None:
        self.conn.close()


def _sqlite_value(col: str, value):
    if col in JSON_COLUMNS and value is not None:
        return json.dumps(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


class MongoStore:
    """Writes only to <prefix><table>, never to the raw collections."""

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

        ops = [
            ReplaceOne({"_id": r["id"]}, {c: _mongo_value(r.get(c)) for c in TABLES[table]}, upsert=True)
            for r in rows
        ]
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

    def get_by_ids(self, table: str, ids: list[str]) -> list[dict]:
        return self.read(table, {"_id": {"$in": list(ids)}})

    def selected_ids(self) -> list[str]:
        return sorted(r["id"] for r in self.read("topic_selection", {"selected": 1}))

    def close(self) -> None:
        self.client.close()


def _mongo_value(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return value


def open_store(cfg: Config, allow_write: bool = False) -> ResultStore:
    o = cfg["output"]
    if o["backend"] == "sqlite":
        return SQLiteStore(cfg.path(o["sqlite_path"]))
    if o["backend"] == "mongo":
        uri = o.get("mongo_uri") or cfg["source"].get("mongo_uri")
        return MongoStore(uri, o["mongo_db"], o["mongo_prefix"], allow_write)
    raise ValueError(f"unknown output backend: {o['backend']}")
