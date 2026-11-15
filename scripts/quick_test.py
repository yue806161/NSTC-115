"""Quick tests of the Source-LDA topic stage, with pass/fail criteria.

Modes (smaller, faster versions of the same model; the pruning schedule is
scaled so its shape stays the same: start at `burn`, done by 3/4 of the run)

    smoke   20% of the documents,  60 iterations, burn  6, 5 lambda points   ~1 min   does it run end to end?
    quick   all documents,        200 iterations, burn 20, 5 lambda points   ~3 min   compare variants
    full    the config as is (1,000 iterations, burn 100, 25 lambda points)  ~2 h     final check

10% of the documents are held out for perplexity. Nothing is written to the
results database; one row per run is appended to
<topic.out_dir>/quick_tests.csv. Criteria: evaluation.pass in the config.

    python scripts/quick_test.py --config config.v1_2k.yaml --mode quick
    python scripts/quick_test.py --config config.v1_2k.yaml --mode quick --set num_free_topics=20
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from csent.config import load_config, setup_logging  # noqa: E402
from csent.evaluation.labels import read_labels  # noqa: E402
from csent.evaluation.metrics import auc, check_criteria, credit_topic_reports, loglik_change  # noqa: E402
from csent.evaluation.splits import document_sample, heldout_split  # noqa: E402
from csent.topic.corpus import load_corpus  # noqa: E402
from csent.topic.knowledge import load_sources, news_tokenizer  # noqa: E402
from csent.topic.selection import credit_scores  # noqa: E402
from csent.topic.source_lda import SourceLDA, SourceLDAParams, pruning_from_config  # noqa: E402

log = logging.getLogger("quick_test")

MODES = {
    "smoke": {"doc_rate": 0.2, "iterations": 60, "burn": 6, "lambda_steps": 5, "test_iterations": 10},
    "quick": {"doc_rate": 1.0, "iterations": 200, "burn": 20, "lambda_steps": 5, "test_iterations": 30},
    "full": {"doc_rate": 1.0, "iterations": None, "burn": None, "lambda_steps": None, "test_iterations": 100},
}


def topic_settings(cfg_topic: dict, mode: dict, overrides: dict) -> dict:
    t = dict(cfg_topic)
    for key in ("iterations", "burn", "lambda_steps"):
        if mode[key] is not None:
            t[key] = mode[key]
    t.update(overrides)
    return t


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", required=True)
    parser.add_argument("--mode", choices=MODES, default="quick")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                        help="Override a topic.* setting for this run (repeatable)")
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)
    mode = MODES[args.mode]
    overrides = {k: yaml.safe_load(v) for k, _, v in (s.partition("=") for s in args.set)}
    t = topic_settings(cfg["topic"], mode, overrides)
    params = SourceLDAParams.from_config(t)
    out_dir = cfg.path(cfg["topic"]["out_dir"])

    corpus = document_sample(load_corpus(out_dir), mode["doc_rate"])
    train, test = heldout_split(corpus)
    sources = load_sources(cfg.path(t["prior_dir"]), corpus.dictionary, news_tokenizer(cfg))
    log.info("mode %s: %d training / %d held-out documents, %s, overrides %s",
             args.mode, train.n_docs, test.n_docs, params, overrides or "none")

    started = time.time()
    model = SourceLDA(params, sources, corpus.vocab_size, pruning_from_config(t))
    fitted = model.fit(train.words, train.docs, train.n_docs, log_every=max(params.iterations // 8, 1),
                       progress_every=max(params.iterations // 20, 1))
    ppl = fitted.heldout_perplexity(test.words, test.docs, test.n_docs, mode["test_iterations"], params.seed)
    minutes = (time.time() - started) / 60

    n_known = len(sources)
    theta, phi = fitted.theta(), fitted.phi()
    reports = credit_topic_reports(fitted, sources, phi, corpus.dictionary)
    kept = [r for r in reports if r.kept]
    mismatch = float(np.mean([r.mismatch for r in kept])) if kept else float("nan")

    labels = read_labels(out_dir)
    y = np.array([labels.get(i, 0) for i in train.ids])
    scores = credit_scores(theta, sources.is_credit, fitted.active)
    selected = scores >= float(t["threshold"])
    tp = int((selected & (y == 1)).sum())
    precision = tp / selected.sum() if selected.sum() else float("nan")
    recall = tp / y.sum() if y.sum() else float("nan")
    roc = auc(scores, y) if kept else 0.5
    ll_change = loglik_change(fitted.trace, params.iterations)
    checks = check_criteria(cfg["evaluation"]["pass"], credit_left=len(kept), credit_total=len(reports),
                            mismatch=mismatch, roc=roc, precision=precision, ll_change=ll_change)

    print("\n=== credit topics ===")
    for r in reports:
        status = f"kept, {r.tokens} tokens" if r.kept else f"pruned at iteration {r.pruned_at} ({r.tokens} tokens)"
        shown = f"{r.mismatch:4.0%}" if r.kept else "   -"  # a pruned topic's words are just its prior
        print(f"{r.name:32s} {status:34s} mismatch {shown}  {' '.join(r.top_words)}")
    print("\n=== summary ===")
    print(f"mode {args.mode}, overrides {overrides or 'none'}, {minutes:.1f} min")
    print(f"topics left {int(fitted.active.sum())} (known {int(fitted.active[:n_known].sum())}), "
          f"known topics hold {fitted.nk[:n_known].sum() / fitted.nk.sum():.0%} of tokens")
    print(f"selected {int(selected.sum())}/{len(y)} articles, recall {recall:.0%}, "
          f"credit-tagged articles {int(y.sum())}, held-out perplexity {ppl:.1f}")
    print("\n=== pass criteria ===")
    for c in checks:
        print(f"{'PASS' if c.passed else 'FAIL'}  {c.name:24s} {c.value:>8s}   (needs {c.rule})")
    all_ok = all(c.passed for c in checks)
    print(f"\n{'ALL PASS' if all_ok else 'NOT PASSED'}")

    row = {
        "time": time.strftime("%Y-%m-%d %H:%M"), "mode": args.mode, "overrides": json.dumps(overrides),
        "train_docs": train.n_docs, "iterations": params.iterations, "minutes": round(minutes, 1),
        "topics_left": int(fitted.active.sum()), "known_left": int(fitted.active[:n_known].sum()),
        "known_token_share": round(float(fitted.nk[:n_known].sum() / fitted.nk.sum()), 3),
        "credit_left": len(kept), "credit_mismatch": round(mismatch, 3),
        "credit_stay_with_source": f"{sum(r.stays_with_source for r in kept)}/{len(kept)}",
        "auc": round(roc, 3), "precision": round(precision, 3), "recall": round(recall, 3),
        "selected": int(selected.sum()), "heldout_perplexity": round(ppl, 1),
        "loglik_change": round(ll_change, 4), "all_pass": int(all_ok),
    }
    path = out_dir / "quick_tests.csv"
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
    log.info("appended to %s", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
