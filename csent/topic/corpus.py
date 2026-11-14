"""Build the bag-of-words corpus from clean_tokens, for any topic model.

Writes to topic.out_dir:
    dictionary.gensim   gensim Dictionary (after filter_extremes)
    corpus.mm           Matrix Market BoW, one row per article
    ids.txt             article id of each corpus row, in order

    python -m csent.topic.corpus
"""
from __future__ import annotations

import logging

from csent.config import base_parser, load_config, setup_logging
from csent.db import open_store

log = logging.getLogger("csent.topic.corpus")


def main() -> int:
    args = base_parser(__doc__).parse_args()
    setup_logging()
    cfg = load_config(args.config)
    from gensim import corpora

    store = open_store(cfg, args.write)
    try:
        rows = sorted(store.read("clean_tokens"), key=lambda r: r["id"])
    finally:
        store.close()
    if args.source != "all":
        rows = [r for r in rows if r["source"] == args.source]
    if not rows:
        log.error("clean_tokens is empty; run python -m csent.clean first")
        return 1

    d = cfg["topic"]["dictionary"]
    dictionary = corpora.Dictionary(r["tokens"] for r in rows)
    before = len(dictionary)
    dictionary.filter_extremes(no_below=d["no_below"], no_above=d["no_above"], keep_n=d["keep_n"])
    log.info("vocabulary: %d terms -> %d after filter_extremes", before, len(dictionary))

    out = cfg.path(cfg["topic"]["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    dictionary.save(str(out / "dictionary.gensim"))
    corpora.MmCorpus.serialize(str(out / "corpus.mm"), (dictionary.doc2bow(r["tokens"]) for r in rows))
    (out / "ids.txt").write_text("\n".join(r["id"] for r in rows) + "\n", encoding="utf-8")
    log.info("wrote %d documents to %s", len(rows), out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
