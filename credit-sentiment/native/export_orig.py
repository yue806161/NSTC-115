"""Export our BoW corpus and credit prior to the authors' input format.

    python native/export_orig.py <output dir> [--config config.yaml]

Writes input.dat (one article per line), ks.dat (knowledge source) and ids.txt.
"""
import argparse
import sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))  # credit-sentiment/
from csent.config import load_config, setup_logging
from csent.evaluation.splits import heldout_split
from csent.topic.corpus import load_corpus
from csent.topic.knowledge import load_sources, news_tokenizer
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--config", default=None, help="Path to config.yaml (default: credit-sentiment/config.yaml)")
    args = ap.parse_args()
    out = args.out_dir; out.mkdir(parents=True, exist_ok=True); setup_logging()
    cfg = load_config(args.config); t = cfg["topic"]
    corpus, _ = heldout_split(load_corpus(cfg.path(t["out_dir"])))
    d = corpus.dictionary
    with open(out / "input.dat", "w", encoding="utf-8", newline="\n") as f:
        for k in range(corpus.n_docs):
            f.write(" ".join(d[int(w)] for w in corpus.words[corpus.docs == k]) + "\n")
    (out / "ids.txt").write_text("\n".join(map(str, corpus.ids)) + "\n", encoding="utf-8")
    src = load_sources(cfg.path(t["prior_dir"]), d, news_tokenizer(cfg))
    with open(out / "ks.dat", "w", encoding="utf-8", newline="\n") as f:
        for name, row in zip(src.names, src.counts):
            pairs = " ".join(f"{d[int(w)]} {int(row[w])}" for w in np.nonzero(row)[0])
            f.write(f"{name.split('/')[1]} {pairs}\n")
    print(corpus.n_docs, len(corpus.words))
if __name__ == "__main__":
    main()
