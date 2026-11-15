"""Download Source-LDA knowledge sources the way the paper builds them for
Reuters: take the corpus's own category list, and for every category fetch
the matching Wikipedia article (Section IV-C).

Our corpus has no category list like Reuters-21578; the closest thing is
ProQuest's subject tags. scripts/subject_topics.csv lists the 150 most
frequent tags of the v1_2k training corpus (after dropping document-type
tags such as "company news" and merging duplicates), each mapped to one
Wikipedia article (columns: title, docs = summed tag counts, tags).

Credit tags are rare in a random sample (e.g. "bankruptcy" ranks 151st), so
the credit topics are added separately (CREDIT below). Each credit topic is
several related articles joined into one file, so its source is not too
short.

    resource/prior_subjects/credit/<topic>.txt
    resource/prior_subjects/other/<title>.txt

PROVISIONAL: the knowledge sources still need the professor's approval.

    python scripts/fetch_knowledge_sources.py
"""
from __future__ import annotations

import csv
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from csent.topic.knowledge import fetch_wikipedia  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "resource" / "prior_subjects"
TOPICS = Path(__file__).resolve().parent / "subject_topics.csv"

CREDIT = {
    "bankruptcy": ["Bankruptcy", "Chapter 11, Title 11, United States Code", "Insolvency", "Receivership",
                   "Liquidation", "Administration (law)"],
    "debt_restructuring": ["Debt restructuring", "Debt relief", "Distressed securities", "Debt-for-equity swap"],
    "credit_rating": ["Credit rating", "Credit rating agency", "Bond credit rating"],
    "default_credit_risk": ["Default (finance)", "Credit risk", "Non-performing loan", "Bad debt", "Foreclosure"],
    "credit_markets": ["High-yield debt", "Corporate bond", "Credit spread (bond)", "Credit default swap",
                       "Sovereign default"],
}


def file_name(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_") + ".txt"


def save(path: Path, titles: list[str]) -> None:
    if path.exists():
        print(f"{path.relative_to(OUT)}: already downloaded")
        return
    parts = []
    for title in titles:
        try:
            parts.append(fetch_wikipedia(title))
        except LookupError as e:
            print(f"MISSING {e}; fix the title in {TOPICS.name} or CREDIT")
            return
        time.sleep(1)  # be polite to the API
    text = "\n\n".join(parts)
    path.write_text(text, encoding="utf-8")
    print(f"{path.relative_to(OUT)}: {len(text.split())} words ({'; '.join(titles)})")


def main() -> int:
    for folder in ("credit", "other"):
        (OUT / folder).mkdir(parents=True, exist_ok=True)
    for name, titles in CREDIT.items():
        save(OUT / "credit" / f"{name}.txt", titles)
    with open(TOPICS, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            save(OUT / "other" / file_name(row["title"]), [row["title"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
