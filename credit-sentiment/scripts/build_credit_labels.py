"""Label every article of the topic corpus as credit-related or not, from
ProQuest's subject tags (evaluation.credit_subjects), for native/eval_native.py.
Writes <topic.out_dir>/credit_labels.csv: id, credit (0/1), credit_tags.

    python scripts/build_credit_labels.py --config config.v1_2k.yaml \
        --raw-dir ../news-to-db/Data --newsdb ../news-to-db
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from csent.config import load_config, setup_logging  # noqa: E402
from csent.evaluation.labels import label_articles, write_labels  # noqa: E402
from csent.storage.subjects import load_subjects  # noqa: E402

log = logging.getLogger("build_credit_labels")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", required=True)
    parser.add_argument("--raw-dir", help="ProQuest .txt folder (sqlite backend only)")
    parser.add_argument("--newsdb", help="news-to-db repo, for its parser (sqlite backend only)")
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)
    out_dir = cfg.path(cfg["topic"]["out_dir"])
    ids = (out_dir / "ids.txt").read_text(encoding="utf-8").splitlines()

    rows = label_articles(ids, load_subjects(cfg, args.raw_dir, args.newsdb), cfg["evaluation"]["credit_subjects"])
    path = write_labels(out_dir, rows)
    n = sum(r["credit"] for r in rows)
    log.info("%d of %d articles carry a credit tag (%.1f%%); wrote %s", n, len(rows), 100 * n / len(rows), path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
