"""Export our BoW corpus and credit prior to the authors' input format.

    python native/export_orig.py <output dir>

Writes input.dat (one article per line), ks.dat (knowledge source) and ids.txt.
"""
import sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))  # credit-sentiment/
from csent.config import load_config, setup_logging
from csent.evaluation.splits import heldout_split
from csent.topic.corpus import load_corpus
from csent.topic.knowledge import load_sources, news_tokenizer
def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); setup_logging()
    cfg = load_config(str(ROOT / "config.v1_2k.yaml")); t = cfg["topic"]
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
