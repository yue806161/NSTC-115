"""Article record store: full fetched-article content in data/articles.db (table: fetched_articles)."""
import sqlite3
import tomllib
import uuid as uuidlib
from pathlib import Path

DEFAULT_DB = Path(__file__).parent.parent.parent / "data" / "articles.db"
PYPROJECT_PATH = Path(__file__).parent.parent.parent / "pyproject.toml"
TABLE = "fetched_articles"


def _package_version() -> str:
    """Read the program version from pyproject.toml, so recorded rows stay traceable to the code that produced them."""
    try:
        with PYPROJECT_PATH.open("rb") as f:
            data = tomllib.load(f)
        return data["project"]["version"]
    except Exception:
        return "0.0.0"


def get_db(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
        uuid TEXT PRIMARY KEY,
        title TEXT,
        source_name TEXT,
        category TEXT,
        url TEXT UNIQUE,
        content TEXT,
        public_at TEXT,
        fetched_at TEXT DEFAULT (datetime('now')),
        version TEXT
    )""")
    conn.commit()
    return conn


def is_fetched(url: str, db_path: Path | None = None) -> bool:
    conn = get_db(db_path)
    row = conn.execute(f"SELECT 1 FROM {TABLE} WHERE url = ?", (url,)).fetchone()
    conn.close()
    return row is not None


def mark_fetched(
    url: str,
    title: str,
    source_name: str,
    content: str,
    category: str | None = None,
    public_at: str | None = None,
    db_path: Path | None = None,
) -> None:
    conn = get_db(db_path)
    conn.execute(
        f"""INSERT OR REPLACE INTO {TABLE}
        (uuid, title, source_name, category, url, content, public_at, version)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (str(uuidlib.uuid4()), title, source_name, category, url, content, public_at, _package_version()),
    )
    conn.commit()
    conn.close()


def get_history(source_name: str | None = None, limit: int = 50, db_path: Path | None = None) -> list[dict]:
    conn = get_db(db_path)
    cols = ["uuid", "title", "source_name", "category", "url", "content", "public_at", "fetched_at", "version"]
    select = ", ".join(cols)
    if source_name:
        rows = conn.execute(
            f"SELECT {select} FROM {TABLE} WHERE source_name = ? ORDER BY fetched_at DESC LIMIT ?",
            (source_name, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT {select} FROM {TABLE} ORDER BY fetched_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [dict(zip(cols, r)) for r in rows]
