"""Repeated two-topic Source-LDA ("cascade"): fit 1 credit + 1 non-credit
topic, keep the articles whose credit share reaches topic.threshold, then
fit the same two-topic model again on just those articles, and so on.

Round 1 tends to split the news into business vs. the rest; the idea is
that later rounds, run on business news only, can separate credit from the
rest of business news. Each round is scored against ProQuest credit tags
(scripts/build_credit_labels.py). Nothing is written to the database.

    python scripts/cascade_test.py --config config.v1_2k.yaml --rounds 3
    python scripts/cascade_test.py --config config.v1_2k.yaml --rounds 3 --set mu=1.0 --set sigma=0
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from csent.config import load_config, setup_logging  # noqa: E402
from csent.evaluation.labels import read_labels  # noqa: E402
from csent.evaluation.metrics import auc  # noqa: E402
from csent.evaluation.splits import heldout_split  # noqa: E402
from csent.topic.corpus import load_corpus  # noqa: E402
from csent.topic.knowledge import load_sources, news_tokenizer  # noqa: E402
from csent.topic.selection import credit_scores  # noqa: E402
from csent.topic.source_lda import SourceLDA, SourceLDAParams, pruning_from_config  # noqa: E402

log = logging.getLogger("cascade_test")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", required=True)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                        help="Override a topic.* setting (repeatable)")
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)
    t = dict(cfg["topic"])
    t.update({k: yaml.safe_load(v) for k, _, v in (s.partition("=") for s in args.set)})
    params = SourceLDAParams.from_config(t)
    threshold = float(t["threshold"])
    out_dir = cfg.path(cfg["topic"]["out_dir"])

    corpus, _ = heldout_split(load_corpus(out_dir))  # same training documents as quick_test
    sources = load_sources(cfg.path(t["prior_dir"]), corpus.dictionary, news_tokenizer(cfg))
    labels = read_labels(out_dir)
    y_all = np.array([labels.get(i, 0) for i in corpus.ids])
    total_credit = int(y_all.sum())

    rows = []
    current = corpus
    calibration = None
    for r in range(1, args.rounds + 1):
        model = SourceLDA(params, sources, corpus.vocab_size, pruning_from_config(t), calibration)
        calibration = model.calibration
        fitted = model.fit(current.words, current.docs, current.n_docs, log_every=params.iterations)
        theta, phi = fitted.theta(), fitted.phi()
        y = np.array([labels.get(i, 0) for i in current.ids])
        scores = credit_scores(theta, sources.is_credit, fitted.active)
        keep = scores >= threshold
        tp = int((keep & (y == 1)).sum())
        top = " ".join(corpus.dictionary[int(w)] for w in np.argsort(-phi[0])[:10])
        rows.append({
            "round": r, "docs": current.n_docs, "credit_docs": int(y.sum()), "base_rate": y.mean(),
            "credit_share": fitted.nk[0] / fitted.nk.sum(), "auc": auc(scores, y), "selected": int(keep.sum()),
            "precision": tp / keep.sum() if keep.sum() else float("nan"),
            "recall_of_all": tp / total_credit, "top_words": top,
        })
        if keep.sum() < 20:
            log.warning("round %d kept only %d articles; stopping", r, keep.sum())
            break
        current = current.subset(keep)

    print(f"\n=== cascade, overrides {args.set or 'none'}, threshold {threshold} ===")
    print(f"training articles {corpus.n_docs}, credit-tagged {total_credit} ({total_credit / corpus.n_docs:.1%})\n")
    print("round  articles  credit(rate)   credit-topic share  AUC    selected  precision  recall(of all)")
    for x in rows:
        print(f"{x['round']:5d}  {x['docs']:8d}  {x['credit_docs']:4d} ({x['base_rate']:5.1%})  "
              f"{x['credit_share']:17.0%}  {x['auc']:.3f}  {x['selected']:8d}  {x['precision']:9.1%}  "
              f"{x['recall_of_all']:13.0%}")
    print()
    for x in rows:
        print(f"round {x['round']} credit topic: {x['top_words']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
