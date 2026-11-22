"""Stage 2 (Content): the professor's preprocessing, steps 1-3.

    1. Named entity removal: Stanford NER (Stanza, the Stanford NLP group's
       Python package) finds named entities; people, companies, places and
       country names are removed.
    2. Text cleaning: drop punctuation (and other non-alphabetic tokens) and
       stop words, lower-case, lemmatize.
    3. Sentiment word removal: Loughran-McDonald positive/negative words are
       excluded from the topic tokens.

The token lists feed the topic model only. Step 4 (restoration) happens in the
sentiment stage, which goes back to the ORIGINAL full_text by article id; the
entities and sentiment words removed here are stored with their character
offsets so that stage can put them back on each sentence.

    python -m csent.clean --limit 50
"""
from __future__ import annotations

import csv
import logging
import re
import time
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from csent.config import base_parser, load_config, setup_logging
from csent.storage import iter_filtered, open_source, open_store
from csent.utils import batched, in_hash_sample

log = logging.getLogger("csent.clean")


def load_lm_words(path: Path) -> dict[str, str]:
    """Word -> "positive" | "negative" | "both" for the words flagged in the LM
    Master Dictionary CSV. A non-zero value in those columns (the year it was
    added) means flagged."""
    words = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        cols = {c.lower(): c for c in reader.fieldnames or []}
        if not {"word", "positive", "negative"} <= cols.keys():
            raise ValueError(f"{path} lacks Word/Positive/Negative columns")
        for row in reader:
            pos, neg = _flagged(row[cols["positive"]]), _flagged(row[cols["negative"]])
            if pos or neg:
                words[row[cols["word"]].strip().lower()] = "both" if pos and neg else "positive" if pos else "negative"
    return words


def _flagged(value: str) -> bool:
    try:
        return float(value or 0) != 0
    except ValueError:
        return False


def country_phrases() -> set[tuple[str, ...]]:
    """Country names (incl. common/official forms) as lower-case word tuples,
    to catch countries the NER model misses or labels otherwise."""
    import pycountry

    names = set()
    for c in pycountry.countries:
        for attr in ("name", "common_name", "official_name"):
            if getattr(c, attr, None):
                names.add(getattr(c, attr).lower())
    names |= {"us", "u.s.", "usa", "u.s.a.", "uk", "u.k.", "britain", "america", "russia",
              "south korea", "north korea", "iran", "vietnam", "taiwan", "europe"}
    return {tuple(re.sub(r"([,()])", r" \1 ", n).split()) for n in names}


@dataclass
class Cleaned:
    tokens: list[str] = field(default_factory=list)
    # Removed in step 1: {"text", "label", "start", "end"} (offsets into full_text)
    entities: list[dict] = field(default_factory=list)
    # Removed in step 3: {"word", "polarity", "start", "end"}
    sentiment_words: list[dict] = field(default_factory=list)


class Cleaner:
    def __init__(self, cfg: dict, lm_words: dict[str, str] | set[str]):
        import stanza
        from spacy.lang.en.stop_words import STOP_WORDS

        c = cfg["clean"]
        device = c.get("device", "auto")
        if device == "auto":
            import torch

            device = "cuda" if torch.cuda.is_available() else "cpu"
        use_gpu = device == "cuda"
        processors = {"tokenize": "default", "mwt": "default", "pos": "default", "lemma": "default"}
        processors["ner"] = c.get("ner_model") or "default"
        self.nlp = stanza.Pipeline(
            "en", processors=processors, use_gpu=use_gpu, logging_level="WARN",
            download_method=stanza.DownloadMethod.REUSE_RESOURCES,
        )
        self.drop_labels = set(c["drop_entity_labels"])
        self.min_len = int(c["min_token_len"])
        self.max_chars = int(c["max_chars"])
        self.batch_size = int(c["batch_size"])
        self.stop_words = STOP_WORDS
        self.lm = lm_words if isinstance(lm_words, dict) else dict.fromkeys(lm_words, "sentiment")
        self.countries = country_phrases()
        self.max_country_len = max(map(len, self.countries))

    # -- step 1 -----------------------------------------------------------
    def _country_spans(self, words) -> list[tuple[int, int]]:
        """Longest-first matches of country names over a sentence's words."""
        lower = [w.text.lower() for w in words]
        spans, i = [], 0
        while i < len(lower):
            for n in range(min(self.max_country_len, len(lower) - i), 0, -1):
                if tuple(lower[i : i + n]) in self.countries:
                    spans.append((i, i + n))
                    i += n
                    break
            else:
                i += 1
        return spans

    # -- steps 1-3 on one parsed document --------------------------------
    def analyze(self, doc) -> Cleaned:
        out = Cleaned()
        out.entities = [
            {"text": e.text, "label": e.type, "start": e.start_char, "end": e.end_char}
            for e in doc.ents
            if e.type in self.drop_labels
        ]
        for sent in doc.sentences:
            words = sent.words
            removed = [False] * len(words)
            for i, w in enumerate(words):
                tag = w.parent.ner or "O"
                if tag != "O" and tag[2:] in self.drop_labels:
                    removed[i] = True
            for s, e in self._country_spans(words):
                if not any(removed[s:e]):
                    first, last = words[s].parent, words[e - 1].parent
                    out.entities.append({
                        "text": doc.text[first.start_char : last.end_char],
                        "label": "COUNTRY", "start": first.start_char, "end": last.end_char,
                    })
                removed[s:e] = [True] * (e - s)

            for w, gone in zip(words, removed):
                if gone:                                   # step 1
                    continue
                text = w.text
                if not text.isalpha():                     # step 2: punctuation, numbers
                    continue
                lower = text.lower()
                lemma = (w.lemma or text).lower()          # step 2: lower-case, lemmatize
                polarity = self.lm.get(lower) or self.lm.get(lemma)
                if polarity:                               # step 3
                    out.sentiment_words.append({
                        "word": text, "polarity": polarity,
                        "start": w.parent.start_char, "end": w.parent.end_char,
                    })
                    continue
                if lower in self.stop_words or lemma in self.stop_words:   # step 2: stop words
                    continue
                if len(lemma) < self.min_len or not lemma.isalpha():
                    continue
                out.tokens.append(lemma)
        out.entities.sort(key=lambda e: e["start"])
        return out

    def _parse(self, texts: list[str]):
        import stanza

        docs = []
        for t in texts:
            t = t or ""
            if len(t) > self.max_chars:
                log.warning("text of %d chars truncated to clean.max_chars=%d", len(t), self.max_chars)
                t = t[: self.max_chars]
            docs.append(stanza.Document([], text=t))
        return self.nlp.bulk_process(docs)

    def run(self, texts: list[str]) -> list[list[str]]:
        """Topic tokens only (used for the knowledge-source texts too)."""
        return [c.tokens for c in self.analyze_texts(texts)]

    def analyze_texts(self, texts: list[str]) -> list[Cleaned]:
        out = []
        for chunk in batched(texts, self.batch_size):
            out += [self.analyze(d) for d in self._parse(list(chunk))]
        return out

    def stream(self, articles):
        """Yield (article, Cleaned), parsing batch_size articles at a time."""
        for chunk in batched(articles, self.batch_size):
            chunk = list(chunk)
            for art, doc in zip(chunk, self._parse([a["full_text"] for a in chunk])):
                yield art, self.analyze(doc)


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
        lm_words = {}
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
        for batch in batched(cleaner.stream(todo), 100):
            rows = [
                {
                    "id": a["id"],
                    "source": a["source"],
                    "publication_date": a["publication_date"],
                    "n_tokens": len(c.tokens),
                    "tokens": c.tokens,
                    "entities": c.entities,
                    "sentiment_words": c.sentiment_words,
                }
                for a, c in batch
            ]
            store.upsert("clean_tokens", rows)
            total += len(rows)
            log.info("cleaned %d articles (%.2f/s)", total, total / max(time.time() - started, 1e-9))
    finally:
        source.close()
        store.close()
    log.info("done: %d articles cleaned (%d already done, skipped)", total, len(done))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
