"""Knowledge sources for Source-LDA: one text per known topic.

Folder layout (topic.prior_dir):
    credit/<topic>.txt   credit-risk topics (their share = credit score)
    other/<topic>.txt    the other known topics

How the texts are made is in scripts/fetch_knowledge_sources.py: the paper's
recipe (the corpus's own category list, one Wikipedia article per category).
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)

Tokenizer = Callable[[list[str]], list[list[str]]]


@dataclass
class KnowledgeSources:
    names: list[str]          # "credit/bankruptcy", "other/politics", ...
    is_credit: np.ndarray     # bool per source
    counts: np.ndarray        # (sources x vocabulary) word counts

    def __len__(self) -> int:
        return len(self.names)


def load_sources(folder: Path, dictionary, tokenize: Tokenizer) -> KnowledgeSources:
    """Count the words of every knowledge source over the corpus vocabulary.
    `tokenize` must clean the texts exactly like the news (csent.clean)."""
    files = sorted(folder.glob("*/*.txt"))
    if not any(f.parent.name == "credit" for f in files):
        raise FileNotFoundError(f"no credit knowledge sources in {folder}/credit")
    token_lists = tokenize([f.read_text(encoding="utf-8") for f in files])
    counts = np.zeros((len(files), len(dictionary)))
    for b, toks in enumerate(token_lists):
        for w, c in dictionary.doc2bow(toks):
            counts[b, w] = c
    names = [f"{f.parent.name}/{f.stem}" for f in files]
    for name, row in zip(names, counts):
        log.info("knowledge source %-45s %6d tokens, %5d distinct", name, int(row.sum()), int((row > 0).sum()))
    return KnowledgeSources(names, np.array([f.parent.name == "credit" for f in files]), counts)


def news_tokenizer(cfg) -> Tokenizer:
    """The cleaning used for the news (csent.clean), for the knowledge sources."""
    from csent.clean import Cleaner, load_lm_words

    lm_path = cfg.path(cfg["clean"]["lm_dictionary"])
    return Cleaner(cfg, load_lm_words(lm_path) if lm_path.exists() else set()).run


# --------------------------------------------------------------------------- Wikipedia

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "credit-sentiment-research/0.1 (academic text analysis)"


def fetch_wikipedia(title: str) -> str:
    """Plain text of one English Wikipedia article (redirects followed)."""
    params = {"action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1, "format": "json",
              "titles": title}
    req = urllib.request.Request(f"{WIKIPEDIA_API}?{urllib.parse.urlencode(params)}",
                                 headers={"User-Agent": USER_AGENT})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                pages = json.load(resp)["query"]["pages"]
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 4:
                raise
            time.sleep(10 * (attempt + 1))  # rate limited: back off
    page = next(iter(pages.values()))
    if "extract" not in page:
        raise LookupError(f"no Wikipedia article for {title!r}")
    if page["extract"].splitlines()[0].rstrip().endswith("may refer to:"):
        raise LookupError(f"{title!r} is a disambiguation page; pick a specific article")
    return page["extract"]
