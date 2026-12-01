"""Shared helpers: build small ProQuest-style export files in tmp_path."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

# Let tests import main.py and newsdb from the project root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SEPARATOR = "_" * 60
FOOTER = "聯絡我們:: http://about.proquest.com/go/pqissupportcontact\n條款和條件: https://www.proquest.com/info/termsAndConditions\n"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def article(
    pid: str,
    day: date | None,
    full_text: str | None = "Body text of the article.",
    title: str = "A headline",
    publication: str = "Financial Times; London (UK)",
) -> str:
    """One record in the layout of a real ProQuest export."""
    blocks = [title, f"https://www.proquest.com/docview/{pid}/se-2"]
    if full_text is not None:
        blocks.append(f"全文: {full_text}")
    blocks.append(f"標題: {title}")
    blocks.append(f"出版物名稱: {publication}")
    if day is not None:
        blocks.append(f"出版日期: {MONTHS[day.month - 1]} {day.day}, {day.year}")
    blocks.append(f"ProQuest 文件識別碼: {pid}")
    return "\n\n".join(blocks)


def export_text(*records: str) -> str:
    body = "".join(f"{SEPARATOR}\n\n{r}\n\n" for r in records)
    return f"{body}{SEPARATOR}\n\n{FOOTER}"


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Never let a test read the repo's config.yaml: its paths point at the
    real Data/. The default config becomes tmp_path/config.yaml (absent ->
    built-in defaults, resolved against tmp_path)."""
    monkeypatch.setattr("newsdb.config.DEFAULT_CONFIG", tmp_path / "config.yaml")
    return tmp_path / "config.yaml"


@pytest.fixture
def write_export():
    """write_export(path, *records) -> Path; creates parent folders."""

    def _write(path: Path, *records: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(export_text(*records), encoding="utf-8")
        return path

    return _write
