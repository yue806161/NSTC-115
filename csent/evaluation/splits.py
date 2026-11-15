"""Deterministic document splits (by a salted hash of the article id)."""
from __future__ import annotations

import numpy as np

from csent.topic.corpus import Corpus
from csent.utils import in_hash_sample


def heldout_split(corpus: Corpus, rate: float = 0.1) -> tuple[Corpus, Corpus]:
    """(training, held-out). Salted: csent.clean --sample-rate already picks
    documents by the unsalted hash, which would put a whole sample on one side."""
    test = np.array([in_hash_sample(i, rate, salt="heldout:") for i in corpus.ids])
    return corpus.subset(~test), corpus.subset(test)


def document_sample(corpus: Corpus, rate: float) -> Corpus:
    if rate >= 1:
        return corpus
    return corpus.subset(np.array([in_hash_sample(i, rate, salt="quick:") for i in corpus.ids]))
