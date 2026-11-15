"""Bag-of-words corpus of the cleaned articles: build it from clean_tokens,
and load it back as token arrays for the topic model.

Files in topic.out_dir:
    dictionary.gensim   gensim Dictionary (after filter_extremes)
    corpus.mm           Matrix Market BoW, one row per article
    ids.txt             article id of each row, in order

    python -m csent.topic.corpus
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from csent.config import base_parser, load_config, setup_logging
from csent.storage import open_store

log = logging.getLogger("csent.topic.corpus")


@dataclass
class Corpus:
    """Every token of every document: words[i] is in document docs[i]."""

    dictionary: object  # gensim Dictionary
    ids: list[str]
    words: np.ndarray
    docs: np.ndarray

    @property
    def n_docs(self) -> int:
        return len(self.ids)

    @property
    def vocab_size(self) -> int:
        return len(self.dictionary)

    def subset(self, keep: np.ndarray) -> "Corpus":
        """The documents where `keep` is True, renumbered from 0."""
        new_index = np.cumsum(keep) - 1
        tok = keep[self.docs]
        ids = [i for i, k in zip(self.ids, keep) if k]
        return Corpus(self.dictionary, ids, self.words[tok], new_index[self.docs[tok]].astype(np.int32))


def load_corpus(out_dir: Path) -> Corpus:
    from gensim import corpora

    dictionary = corpora.Dictionary.load(str(out_dir / "dictionary.gensim"))
    mm = corpora.MmCorpus(str(out_dir / "corpus.mm"))
    # One id per line; some ProQuest ids contain spaces ("24 8265051").
    ids = (out_dir / "ids.txt").read_text(encoding="utf-8").splitlines()
    if len(ids) != mm.num_docs:
        raise ValueError("ids.txt does not match corpus.mm; rebuild with csent.topic.corpus")
    words, docs = [], []
    for d, bow in enumerate(mm):
        for w, c in bow:
            words.extend([int(w)] * int(c))
            docs.extend([d] * int(c))
    return Corpus(dictionary, ids, np.array(words, dtype=np.int32), np.array(docs, dtype=np.int32))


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
