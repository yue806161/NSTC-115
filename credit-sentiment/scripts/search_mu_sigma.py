"""Choose Source-LDA's mu and sigma the way the paper does for Reuters:
"mu and sigma were determined by experimentally finding a local minimum
value of perplexity" (Section IV-C), perplexity on held-out documents by
Gibbs estimation (Section III-C-5a).

10% of the documents (fixed by a hash of the id) are held out. For every
(mu, sigma) pair the model is trained on the rest and the held-out
perplexity is recorded; lower is better. Results go to
<topic.out_dir>/mu_sigma_search.csv, one row per pair as soon as it is done;
pairs already in the file are skipped, so a search can be resumed.

    python scripts/search_mu_sigma.py --config config.v1_2k.yaml \
        --mu 0.3 0.5 0.7 0.9 --sigma 0.1 0.3 0.5 1.0
"""
from __future__ import annotations

import argparse
import csv
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from csent.config import load_config, setup_logging  # noqa: E402
from csent.evaluation.splits import heldout_split  # noqa: E402
from csent.topic.corpus import load_corpus  # noqa: E402
from csent.topic.knowledge import load_sources, news_tokenizer  # noqa: E402
from csent.topic.source_lda import SourceLDA, SourceLDAParams, pruning_from_config  # noqa: E402

log = logging.getLogger("search_mu_sigma")
FIELDS = ["mu", "sigma", "heldout_perplexity", "train_loglik_per_token", "known_topics_left", "credit_topics_left",
          "train_docs", "test_docs", "iterations", "seconds"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", required=True)
    parser.add_argument("--mu", type=float, nargs="+", required=True)
    parser.add_argument("--sigma", type=float, nargs="+", required=True)
    parser.add_argument("--heldout", type=float, default=0.1, help="Share of documents held out (default 0.1)")
    parser.add_argument("--iterations", type=int, default=None, help="Training iterations (default: topic.iterations)")
    parser.add_argument("--test-iterations", type=int, default=100, help="Gibbs passes over held-out documents")
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)
    t = cfg["topic"]
    base = SourceLDAParams.from_config(t)
    if args.iterations:
        base = base.with_(iterations=args.iterations)

    out_dir = cfg.path(t["out_dir"])
    corpus = load_corpus(out_dir)
    train, test = heldout_split(corpus, args.heldout)
    sources = load_sources(cfg.path(t["prior_dir"]), corpus.dictionary, news_tokenizer(cfg))
    log.info("training on %d documents, held out %d", train.n_docs, test.n_docs)
    calibration = None  # g depends on the sources only: estimated once, reused

    path = out_dir / "mu_sigma_search.csv"
    done = set()
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            done = {(float(r["mu"]), float(r["sigma"])) for r in csv.DictReader(f)}
    else:
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writeheader()

    for mu in args.mu:
        for sigma in args.sigma:
            if (mu, sigma) in done:
                log.info("mu %.2f sigma %.2f already in %s, skipped", mu, sigma, path)
                continue
            started = time.time()
            model = SourceLDA(base.with_(mu=mu, sigma=sigma), sources, corpus.vocab_size, pruning_from_config(t),
                              calibration)
            calibration = model.calibration
            fitted = model.fit(train.words, train.docs, train.n_docs, log_every=max(base.iterations // 4, 1))
            ppl = fitted.heldout_perplexity(test.words, test.docs, test.n_docs, args.test_iterations, base.seed)
            n_known = len(sources)
            row = {
                "mu": mu, "sigma": sigma, "heldout_perplexity": round(ppl, 2),
                "train_loglik_per_token": round(fitted.trace[-1][1], 5),
                "known_topics_left": int(fitted.active[:n_known].sum()),
                "credit_topics_left": int((fitted.active[:n_known] & sources.is_credit).sum()),
                "train_docs": train.n_docs, "test_docs": test.n_docs, "iterations": base.iterations,
                "seconds": round(time.time() - started),
            }
            with open(path, "a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=FIELDS).writerow(row)
            log.info("mu %.2f sigma %.2f -> held-out perplexity %.2f", mu, sigma, ppl)
    log.info("results in %s", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
