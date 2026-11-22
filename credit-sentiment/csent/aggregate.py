"""Aggregate article scores into a time series by publication_date.

Output: <csv_dir>/sentiment_<freq>.csv with one row per period and source
(FT, WSJ, ALL): mean article score, article count, and pooled sentence
counts. The paper's exact aggregation is not confirmed; both the simple
mean of article scores and the sentence-pooled score are reported.

    python -m csent.aggregate
"""
from __future__ import annotations

import logging

from csent.config import base_parser, load_config, setup_logging
from csent.storage import open_store

log = logging.getLogger("csent.aggregate")


def aggregate(rows: list[dict], freq: str):
    import pandas as pd

    df = pd.DataFrame(rows)
    df = df[df["score"].notna() & df["publication_date"].notna()].copy()
    if df.empty:
        return df
    df["period"] = pd.to_datetime(df["publication_date"]).dt.to_period(freq).dt.start_time.dt.date
    both = pd.concat([df, df.assign(source="ALL")])
    g = both.groupby(["period", "source"])
    out = g.agg(
        n_articles=("id", "count"),
        mean_score=("score", "mean"),
        n_sentences=("n_sentences", "sum"),
        n_positive=("n_positive", "sum"),
        n_negative=("n_negative", "sum"),
    ).reset_index()
    out["pooled_score"] = (out["n_positive"] - out["n_negative"]) / out["n_sentences"]
    return out.sort_values(["source", "period"])


def main() -> int:
    args = base_parser(__doc__).parse_args()
    setup_logging()
    cfg = load_config(args.config)
    freq = cfg["aggregate"]["freq"]

    store = open_store(cfg, args.write)
    try:
        # Only articles the current topic model selects; scores left over
        # from earlier selections are ignored.
        selected = set(store.selected_ids())
        rows = [r for r in store.read("sentiment_articles") if r["id"] in selected]
    finally:
        store.close()
    if not rows:
        log.error("sentiment_articles is empty; run csent.sentiment first")
        return 1
    skipped = sum(1 for r in rows if r["publication_date"] is None)
    if skipped:
        log.warning("%d articles have no parsable publication_date and are left out", skipped)

    out = aggregate(rows, freq)
    path = cfg.path(cfg["output"]["csv_dir"]) / f"sentiment_{freq}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    log.info("wrote %d rows to %s", len(out), path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
