"""Select credit-risk related articles from a fitted topic model.

NOT part of the Source-LDA paper: an article's credit score is its share of
the credit topics still in the model (theta summed over them), and it is
selected when the score reaches topic.threshold (PROVISIONAL, to be set
from the credit paper).
"""
from __future__ import annotations

import numpy as np


def credit_scores(theta: np.ndarray, is_credit: np.ndarray, active: np.ndarray) -> np.ndarray:
    n_known = len(is_credit)
    cols = np.where(is_credit & active[:n_known])[0]
    return theta[:, cols].sum(axis=1)


def selection_rows(ids, scores, doc_lengths, threshold: float, method: str, meta: dict) -> list[dict]:
    """Rows for the topic_selection table. `meta` maps id -> clean_tokens row."""
    return [
        {
            "id": doc_id,
            "source": meta[doc_id]["source"],
            "publication_date": meta[doc_id]["publication_date"],
            "method": method,
            "score": float(scores[d]),
            "selected": int(doc_lengths[d] > 0 and scores[d] >= threshold),
        }
        for d, doc_id in enumerate(ids)
    ]
