"""Article record store: full fetched-article content in MongoDB (collection: fetched_articles).

Connection is configured via the MONGODB_URI env var (defaults to a local
mongodb://localhost:27017) and MONGODB_DB for the database name. Every public
function accepts an optional `collection` to inject a fake/mock one in tests,
so tests never touch a real MongoDB server -- matching the project's existing
"tests never hit real network or shared state" guarantee.
"""
import os
import tomllib
import uuid as uuidlib
from datetime import datetime, timezone
from pathlib import Path

from pymongo import MongoClient
from pymongo.collection import Collection

DEFAULT_MONGODB_URI = "mongodb://localhost:27017"
DEFAULT_DB_NAME = "bpc_fetch"
COLLECTION_NAME = "fetched_articles"
PYPROJECT_PATH = Path(__file__).parent.parent.parent / "pyproject.toml"

_clients: dict[str, MongoClient] = {}


def _package_version() -> str:
    """Read the program version from pyproject.toml, so recorded rows stay traceable to the code that produced them."""
    try:
        with PYPROJECT_PATH.open("rb") as f:
            data = tomllib.load(f)
        return data["project"]["version"]
    except Exception:
        return "0.0.0"


def get_collection(mongo_uri: str | None = None, db_name: str | None = None) -> Collection:
    """Return the fetched_articles collection, creating the url unique index if needed."""
    uri = mongo_uri or os.environ.get("MONGODB_URI", DEFAULT_MONGODB_URI)
    name = db_name or os.environ.get("MONGODB_DB", DEFAULT_DB_NAME)
    client = _clients.get(uri)
    if client is None:
        client = MongoClient(uri)
        _clients[uri] = client
    collection = client[name][COLLECTION_NAME]
    collection.create_index("url", unique=True)
    return collection


def is_fetched(url: str, collection: Collection | None = None) -> bool:
    coll = collection if collection is not None else get_collection()
    return coll.find_one({"url": url}) is not None


def mark_fetched(
    url: str,
    title: str,
    source_name: str,
    content: str,
    category: str | None = None,
    public_at: str | None = None,
    collection: Collection | None = None,
) -> None:
    coll = collection if collection is not None else get_collection()
    doc = {
        "uuid": str(uuidlib.uuid4()),
        "title": title,
        "source_name": source_name,
        "category": category,
        "url": url,
        "content": content,
        "public_at": public_at,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "version": _package_version(),
    }
    coll.replace_one({"url": url}, doc, upsert=True)


def get_history(
    source_name: str | None = None, limit: int = 50, collection: Collection | None = None
) -> list[dict]:
    coll = collection if collection is not None else get_collection()
    query = {"source_name": source_name} if source_name else {}
    cursor = coll.find(query, {"_id": 0}).sort("fetched_at", -1).limit(limit)
    return list(cursor)
