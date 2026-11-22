"""Put one round of a cascade_native.py run into topic_selection, so that the
sentiment and aggregate stages score the articles the authors' program kept.

    python native/load_selection.py <cascade output dir> --round 1 --config config.v1_2k.yaml

Reads <cascade output dir>/articles.csv (from eval_native.py). An article is
selected when its credit share in that round is >= --threshold. Rows already
in topic_selection that are not in this run are removed, so the table holds
exactly this selection.
"""
import csv
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # credit-sentiment/
sys.path.insert(0, str(ROOT))
from csent.config import base_parser, load_config, setup_logging  # noqa: E402
from csent.storage import open_store  # noqa: E402

log = logging.getLogger("native.load_selection")


def main() -> int:
    parser = base_parser(__doc__)
    parser.add_argument("run_dir", type=Path, help="cascade_native.py output dir")
    parser.add_argument("--round", type=int, default=1, help="which round's credit share to use")
    parser.add_argument("--threshold", type=float, default=0.5)
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)

    col = f"round{args.round}_credit_share"
    with open(args.run_dir / "articles.csv", encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get(col)]
    if not rows:
        log.error("no %s values in %s", col, args.run_dir / "articles.csv")
        return 1
    method = f"native_src_lda_noprune:K1:mu1:sigma0:I1000:round{args.round}:thr{args.threshold:g}"
    out = [
        {
            "id": r["id"],
            "source": r["source"],
            "publication_date": r["publication_date"],
            "method": method,
            "score": float(r[col]),
            "selected": int(float(r[col]) >= args.threshold),
        }
        for r in rows
    ]

    store = open_store(cfg, args.write)
    try:
        stale = sorted(store.existing_ids("topic_selection") - {r["id"] for r in out})
        if stale:
            store.delete_where("topic_selection", "id", stale)
        store.upsert("topic_selection", out)
    finally:
        store.close()
    log.info("%s: %d articles, %d selected, %d old rows removed",
             method, len(out), sum(r["selected"] for r in out), len(stale))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
