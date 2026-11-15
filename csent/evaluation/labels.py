"""Approximate answer key: an article is credit-related when ProQuest gave
it any tag in evaluation.credit_subjects. Only for evaluation, never for
training or selection."""
from __future__ import annotations

import csv
from pathlib import Path

FILE_NAME = "credit_labels.csv"


def label_articles(ids: list[str], subjects: dict[str, list[str]], credit_subjects) -> list[dict]:
    wanted = {s.lower() for s in credit_subjects}
    rows = []
    for i in ids:
        hits = sorted({s.strip().lower() for s in subjects.get(i, [])} & wanted)
        rows.append({"id": i, "credit": int(bool(hits)), "credit_tags": " | ".join(hits)})
    return rows


def write_labels(out_dir: Path, rows: list[dict]) -> Path:
    path = out_dir / FILE_NAME
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "credit", "credit_tags"])
        w.writeheader()
        w.writerows(rows)
    return path


def read_labels(out_dir: Path) -> dict[str, int]:
    path = out_dir / FILE_NAME
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run scripts/build_credit_labels.py first")
    with open(path, newline="", encoding="utf-8") as f:
        return {r["id"]: int(r["credit"]) for r in csv.DictReader(f)}
