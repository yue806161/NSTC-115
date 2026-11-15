"""Stage 2 (Content): lemmatize full_text and drop stop words, named entities
(companies, people, places), country names and Loughran-McDonald
positive/negative words. The token lists feed the topic model only; the
sentiment stage goes back to the original full_text by article id.

    python -m csent.clean --limit 50
"""
from __future__ import annotations

import csv
import logging
import time
from itertools import islice
from pathlib import Path

from csent.config import base_parser, load_config, setup_logging
from csent.storage import iter_filtered, open_source, open_store
from csent.utils import batched, in_hash_sample

log = logging.getLogger("csent.clean")


def load_lm_words(path: Path) -> set[str]:
    """Words flagged Positive or Negative in the LM Master Dictionary CSV.
    A non-zero value in those columns (the year it was added) means flagged."""
    words = set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        cols = {c.lower(): c for c in reader.fieldnames or []}
        if not {"word", "positive", "negative"} <= cols.keys():
            raise ValueError(f"{path} lacks Word/Positive/Negative columns")
        for row in reader:
            if _flagged(row[cols["positive"]]) or _flagged(row[cols["negative"]]):
                words.add(row[cols["word"]].strip().lower())
    return words


def _flagged(value: str) -> bool:
    try:
        return float(value or 0) != 0
    except ValueError:
        return False


def country_patterns(nlp):
    """Country names (incl. common/official forms) as lower-case phrase patterns."""
    import pycountry

    names = set()
    for c in pycountry.countries:
        for attr in ("name", "common_name", "official_name"):
            if getattr(c, attr, None):
                names.add(getattr(c, attr).lower())
    names |= {"us", "u.s.", "usa", "uk", "u.k.", "britain", "america", "russia", "south korea",
              "north korea", "iran", "vietnam", "taiwan", "europe"}
    return [nlp.make_doc(n) for n in sorted(names)]


class Cleaner:
    def __init__(self, cfg: dict, lm_words: set[str]):
        import spacy
        from spacy.matcher import PhraseMatcher

        c = cfg["clean"]
        # The parser is not needed for lemmas or entities.
        self.nlp = spacy.load(c["spacy_model"], disable=["parser"])
        self.nlp.max_length = int(c["max_chars"])
        self.drop_labels = set(c["drop_entity_labels"])
        self.min_len = int(c["min_token_len"])
        self.lm_words = lm_words
        self.countries = PhraseMatcher(self.nlp.vocab, attr="LOWER")
        self.countries.add("COUNTRY", country_patterns(self.nlp))
        self.batch_size = int(c["batch_size"])
        self.n_process = int(c["n_process"])

    def tokens(self, doc) -> list[str]:
        country_idx = {i for _, s, e in self.countries(doc) for i in range(s, e)}
        out = []
        for tok in doc:
            if not tok.is_alpha or tok.is_stop or tok.i in country_idx:
                continue
            if tok.ent_type_ in self.drop_labels:
                continue
            lemma = tok.lemma_.lower()
            if lemma in self.nlp.Defaults.stop_words or len(lemma) < self.min_len:
                continue
            if tok.lower_ in self.lm_words or lemma in self.lm_words:
                continue
            out.append(lemma)
        return out

    def run(self, texts: list[str]) -> list[list[str]]:
        docs = self.nlp.pipe(texts, batch_size=self.batch_size, n_process=self.n_process)
        return [self.tokens(d) for d in docs]

    def stream(self, articles):
        """Yield (article, tokens) through a single nlp.pipe call, so worker
        processes start once instead of once per batch."""
        pairs = ((a["full_text"], a) for a in articles)
        for doc, art in self.nlp.pipe(
            pairs, as_tuples=True, batch_size=self.batch_size, n_process=self.n_process
        ):
            yield art, self.tokens(doc)


def main() -> int:
    parser = base_parser(__doc__)
    parser.add_argument(
        "--skip-lm",
        action="store_true",
        help="Run without the LM dictionary (local testing only; sentiment words stay in)",
    )
    parser.add_argument(
        "--sample-rate",
        type=float,
        default=None,
        help="Keep this fraction of articles, chosen by a hash of the id (same sample every run)",
    )
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)

    lm_path = cfg.path(cfg["clean"]["lm_dictionary"])
    if lm_path.exists():
        lm_words = load_lm_words(lm_path)
        log.info("LM dictionary: %d positive/negative words", len(lm_words))
    elif args.skip_lm:
        lm_words = set()
        log.warning("LM dictionary not found at %s; sentiment words are NOT removed", lm_path)
    else:
        log.error("LM dictionary not found at %s (download it, or pass --skip-lm to test)", lm_path)
        return 1

    cleaner = Cleaner(cfg, lm_words)
    source, store = open_source(cfg), open_store(cfg, args.write)
    done = set() if args.overwrite else store.existing_ids("clean_tokens")
    articles = iter_filtered(source, cfg, args.source)
    if args.sample_rate is not None:
        articles = (a for a in articles if in_hash_sample(a["id"], args.sample_rate))
    todo = islice((a for a in articles if a["id"] not in done), args.limit)

    total, started = 0, time.time()
    try:
        for batch in batched(cleaner.stream(todo), 500):
            rows = [
                {
                    "id": a["id"],
                    "source": a["source"],
                    "publication_date": a["publication_date"],
                    "n_tokens": len(toks),
                    "tokens": toks,
                }
                for a, toks in batch
            ]
            store.upsert("clean_tokens", rows)
            total += len(rows)
            log.info("cleaned %d articles (%.1f/s)", total, total / max(time.time() - started, 1e-9))
    finally:
        source.close()
        store.close()
    log.info("done: %d articles cleaned (%d already done, skipped)", total, len(done))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
