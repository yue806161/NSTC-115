"""ProQuest subject tags ("主題:" / "Subject:") of each article.

MongoDB documents carry them in a `subjects` field. news-to-db's SQLite has
no such column, so locally the raw ProQuest .txt files are parsed again
with news-to-db's own parser.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from csent.config import Config
from csent.storage.sources import MongoSource, open_source

log = logging.getLogger(__name__)


def subjects_from_raw(raw_dir: Path, newsdb: Path) -> dict[str, list[str]]:
    sys.path.insert(0, str(newsdb))
    from newsdb.parser import parse_file

    out = {}
    files = sorted(raw_dir.rglob("*.txt"))
    for i, f in enumerate(files, 1):
        for rec in parse_file(str(f)):
            if rec.get("proquest_id") and rec.get("subjects"):
                out[rec["proquest_id"]] = rec["subjects"]
        if i % 200 == 0:
            log.info("parsed %d/%d raw files", i, len(files))
    return out


def subjects_from_mongo(source: MongoSource) -> dict[str, list[str]]:
    out = {}
    for coll in source.collections.values():
        for doc in source.db[coll].find({"subjects": {"$exists": True}}, {"subjects": 1}):
            out[str(doc["_id"])] = doc["subjects"]
    return out


def load_subjects(cfg: Config, raw_dir: str | None = None, newsdb: str | None = None) -> dict[str, list[str]]:
    """Subject tags by article id, from whichever backend the config reads."""
    if cfg["source"]["backend"] == "mongo":
        source = open_source(cfg)
        try:
            return subjects_from_mongo(source)
        finally:
            source.close()
    if not (raw_dir and newsdb):
        raise ValueError("sqlite backend: the raw ProQuest folder and the news-to-db repo are needed")
    return subjects_from_raw(Path(raw_dir).resolve(), Path(newsdb).resolve())
