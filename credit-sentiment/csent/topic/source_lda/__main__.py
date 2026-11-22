"""Train Source-LDA on the corpus, write the topics, select credit articles.

Outputs in topic.out_dir: source_lda.npz (theta, phi, labels, active, g,
trace), topics.csv (top 20 words per topic). Rows go to topic_selection.

    python -m csent.topic.source_lda
"""
from __future__ import annotations

import csv
import logging

import numpy as np

from csent.config import base_parser, load_config, setup_logging
from csent.storage import open_store
from csent.topic.corpus import load_corpus
from csent.topic.knowledge import load_sources, news_tokenizer
from csent.topic.selection import credit_scores, selection_rows
from csent.topic.source_lda.model import SourceLDA, SourceLDAParams
from csent.topic.source_lda.pruning import pruning_from_config

log = logging.getLogger("csent.topic.source_lda")


def write_topics(path, labels, fitted, phi, dictionary) -> None:
    doc_freq = (fitted.ndk > 0).sum(axis=0)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["topic", "active", "share_of_tokens", "documents", "top_words"])
        for k, label in enumerate(labels):
            top = np.argsort(-phi[k])[:20]
            writer.writerow([label, int(fitted.active[k]), round(fitted.nk[k] / fitted.nk.sum(), 4),
                             int(doc_freq[k]), " ".join(dictionary[int(w)] for w in top)])


def main() -> int:
    parser = base_parser(__doc__)
    parser.add_argument("--iterations", type=int, default=None, help="Override topic.iterations")
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)
    t = cfg["topic"]
    out_dir = cfg.path(t["out_dir"])

    corpus = load_corpus(out_dir)
    sources = load_sources(cfg.path(t["prior_dir"]), corpus.dictionary, news_tokenizer(cfg))
    params = SourceLDAParams.from_config(t)
    if args.iterations:
        params = params.with_(iterations=args.iterations)
    log.info("%d documents, %d tokens, vocabulary %d; %d known (%d credit) + %d free topics; %s",
             corpus.n_docs, len(corpus.words), corpus.vocab_size, len(sources), int(sources.is_credit.sum()),
             params.num_free_topics, params)

    model = SourceLDA(params, sources, corpus.vocab_size, pruning_from_config(t))
    fitted = model.fit(corpus.words, corpus.docs, corpus.n_docs)
    theta, phi = fitted.theta(), fitted.phi()
    labels = [model.topic_label(k) for k in range(len(fitted.nk))]
    np.savez_compressed(
        out_dir / "source_lda.npz", theta=theta, phi=phi, labels=np.array(labels), active=fitted.active,
        g_grid=np.array(model.calibration.grids), g=np.array(model.calibration.values),
        trace=np.array(fitted.trace),
    )
    write_topics(out_dir / "topics.csv", labels, fitted, phi, corpus.dictionary)

    scores = credit_scores(theta, sources.is_credit, fitted.active)
    n_credit_left = int((sources.is_credit & fitted.active[: len(sources)]).sum())
    threshold = float(t["threshold"])
    method = (f"source_lda:known{len(sources)}(credit{n_credit_left}):free{params.num_free_topics}"
              f":mu{params.mu}:sigma{params.sigma}:thr{threshold}")
    store = open_store(cfg, args.write)
    try:
        meta = {r["id"]: r for r in store.read("clean_tokens")}
        rows = selection_rows(corpus.ids, scores, fitted.ndk.sum(axis=1), threshold, method, meta)
        store.upsert("topic_selection", rows)
    finally:
        store.close()
    log.info("selected %d of %d articles (credit score >= %.2f); topics in %s",
             sum(r["selected"] for r in rows), len(rows), threshold, out_dir / "topics.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
