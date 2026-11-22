"""Download the Source-LDA knowledge source (Wikipedia, as in the paper).

Professor's design (2026-11-16): two topics in total, one known credit-risk
topic and one free topic for everything else. The credit topic's source is
the related Wikipedia articles below joined into one text:

    <topic.prior_dir>/credit/credit_risk.txt

Every .txt in the folder is loaded as a known topic; files no longer
expected are reported (not deleted).

    python scripts/fetch_knowledge_sources.py --config config.v1_2k.yaml
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from csent.config import load_config  # noqa: E402
from csent.topic.knowledge import fetch_wikipedia  # noqa: E402

# One credit-risk topic; the articles cover bankruptcy, debt restructuring,
# credit ratings, default / credit risk and credit markets.
CREDIT_TITLES = [
    "Credit risk", "Default (finance)", "Bankruptcy", "Chapter 11, Title 11, United States Code", "Insolvency",
    "Receivership", "Liquidation", "Administration (law)", "Debt restructuring", "Debt relief",
    "Distressed securities", "Debt-for-equity swap", "Credit rating", "Credit rating agency", "Bond credit rating",
    "Non-performing loan", "Bad debt", "Foreclosure", "High-yield debt", "Corporate bond", "Credit spread (bond)",
    "Credit default swap", "Sovereign default",
]


def save(path: Path, titles: list[str]) -> None:
    if path.exists():
        print(f"{path.parent.name}/{path.name}: already downloaded")
        return
    parts = []
    for title in titles:
        try:
            parts.append(fetch_wikipedia(title))
        except LookupError as e:
            print(f"MISSING {e}; fix the title in CREDIT_TITLES")
            return
        time.sleep(1)  # be polite to the API
    text = "\n\n".join(parts)
    path.write_text(text, encoding="utf-8")
    print(f"{path.parent.name}/{path.name}: {len(text.split())} words ({'; '.join(titles)})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None, help="Writes to this config's topic.prior_dir")
    args = parser.parse_args()
    cfg = load_config(args.config)
    out = cfg.path(cfg["topic"]["prior_dir"])
    (out / "credit").mkdir(parents=True, exist_ok=True)
    wanted = {out / "credit" / "credit_risk.txt"}
    save(out / "credit" / "credit_risk.txt", CREDIT_TITLES)
    extra = sorted(set(out.glob("*/*.txt")) - wanted)
    if extra:
        # Every .txt in the folder becomes a known topic, so stale ones matter.
        print(f"WARNING: {len(extra)} files are not in the list and would still be loaded; remove them:")
        for p in extra:
            print("  ", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
