"""Summarise a cascade_native.py run (native theta.dat / phi.dat) into CSVs.

    python native/eval_native.py <cascade output dir> [--config config.yaml]

Writes into that dir:
  topic_words.csv  round, topic, token share, top-20 words with probability
  articles.csv     one row per article of round 1: title, date, credit share
                   per round (blank once dropped), selected after the last
                   round, ProQuest credit tag
and copies each round's phi.dat to phi/.
"""
import argparse
import csv
import shutil
import sqlite3
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]  # credit-sentiment/
sys.path.insert(0, str(ROOT))
from csent.config import load_config  # noqa: E402
from csent.evaluation.labels import read_labels  # noqa: E402
from csent.evaluation.metrics import auc  # noqa: E402

THRESHOLD = 0.5


def theta_shares(path: Path) -> list[float]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        probs = dict(p.rsplit(":", 1) for p in line.split()[1:])
        out.append(float(probs.get("credit_risk", 0)))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir", type=Path, help="cascade_native.py output dir")
    ap.add_argument("--config", default=None, help="Path to config.yaml (default: credit-sentiment/config.yaml)")
    args = ap.parse_args()
    base = args.run_dir
    cfg = load_config(args.config)
    labels = read_labels(cfg.path(cfg["topic"]["out_dir"]))
    n_tagged = None
    rounds = sorted(int(p.name[1:]) for p in base.glob("r[0-9]*"))
    shares_by_round, word_rows = [], []
    (base / "phi").mkdir(exist_ok=True)
    for r in rounds:
        d = base / f"r{r}"
        ids = (d / "ids.txt").read_text(encoding="utf-8").splitlines()
        s = np.array(theta_shares(d / "theta.dat"))
        y = np.array([labels.get(i, 0) for i in ids])
        n_tagged = n_tagged if n_tagged is not None else int(y.sum())
        keep = s >= THRESHOLD
        tp = int((keep & (y == 1)).sum())
        z = [t for line in open(d / "corpus_t.dat", encoding="utf-8") for t in line.split()]
        credit_tok = sum(t == "credit_risk" for t in z) / len(z)
        print(f"round {r}: articles {len(ids)}, credit-tagged {y.sum()} ({y.mean():.1%}), "
              f"credit topic {credit_tok:.0%} of words, AUC {auc(s, y):.3f}, selected {keep.sum()}, "
              f"precision {tp / max(keep.sum(), 1):.1%}, recall {tp / n_tagged:.0%}")
        shares_by_round.append(dict(zip(ids, s)))
        vocab = {int(i): w for w, i in (l.split() for l in open(d / "vocab.dat", encoding="utf-8"))}
        for line in open(d / "phi.dat", encoding="utf-8"):
            name, *pairs = line.split()
            topic = "credit" if name == "credit_risk" else "non_credit"
            share = credit_tok if topic == "credit" else 1 - credit_tok
            words = [p.rsplit(":", 1) for p in pairs]
            # native phi.dat lists only the top words; fall back to it as is
            for rank, (w, p) in enumerate(words[:20], 1):
                word_rows.append([r, len(ids), topic, round(share, 4), rank, w, float(p)])
            print(f"   {topic:10}: " + " ".join(w for w, _ in words[:10]))
        shutil.copy(d / "phi.dat", base / "phi" / f"round{r}_phi.dat")

    with open(base / "topic_words.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["round", "articles", "topic", "topic_token_share", "rank", "word", "probability"])
        w.writerows(sorted(word_rows, key=lambda x: (x[0], x[2] != "credit", x[4])))

    first_ids = list(shares_by_round[0])
    final = set((base / "final" / "ids.txt").read_text(encoding="utf-8").split())
    src = sqlite3.connect(f"file:{cfg.path(cfg['source']['sqlite_path'])}?mode=ro", uri=True)
    meta = {}
    for start in range(0, len(first_ids), 500):
        chunk = first_ids[start:start + 500]
        q = f"SELECT proquest_id, publication_title, publication_date, title FROM news WHERE proquest_id IN ({','.join('?' * len(chunk))})"
        for pid, pub, date, title in src.execute(q, chunk):
            meta[str(pid)] = ("FT" if "Financ" in (pub or "") else "WSJ", date, title)
    with open(base / "articles.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "source", "publication_date", "title",
                    *[f"round{r}_credit_share" for r in rounds], "selected_final", "proquest_credit_tag"])
        for i in first_ids:
            m = meta.get(i, ("", "", ""))
            w.writerow([i, *m, *[("" if i not in s else round(float(s[i]), 4)) for s in shares_by_round],
                        int(i in final), labels.get(i, 0)])
    print(base / "topic_words.csv")
    print(base / "articles.csv")


if __name__ == "__main__":
    main()
