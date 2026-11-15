"""Metrics and pass criteria for the topic stage (see docs/DECISIONS.md for
how the thresholds were chosen; they are PROVISIONAL)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from csent.topic.knowledge import KnowledgeSources
from csent.topic.source_lda.model import FittedSourceLDA
from csent.topic.source_lda.prior import js_divergence


def auc(score: np.ndarray, label: np.ndarray) -> float:
    """Probability that a random credit article scores above a random other one."""
    from scipy.stats import rankdata

    pos = label == 1
    n_pos, n_neg = int(pos.sum()), int((~pos).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    ranks = rankdata(score)
    return float((ranks[pos].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


@dataclass
class CreditTopicReport:
    name: str
    kept: bool
    tokens: int              # now, or when it was pruned
    pruned_at: int | None
    mismatch: float          # share of top-10 words not in the source's top-50
    stays_with_source: bool  # its closest source (JS) is its own
    top_words: list[str]


def credit_topic_reports(fitted: FittedSourceLDA, sources: KnowledgeSources, phi, dictionary) -> list[CreditTopicReport]:
    src = sources.counts / sources.counts.sum(axis=1, keepdims=True)
    pruned_at = {k: (it, tok) for it, k, tok in fitted.pruned}
    out = []
    for k in np.where(sources.is_credit)[0]:
        top10 = np.argsort(-phi[k])[:10]
        nearest = int(np.argmin([js_divergence(phi[k], src[j]) for j in range(len(sources))]))
        kept = bool(fitted.active[k])
        it, tok = (None, int(fitted.nk[k])) if kept else pruned_at[k]
        out.append(CreditTopicReport(
            name=sources.names[k], kept=kept, tokens=tok, pruned_at=it,
            mismatch=len(set(top10) - set(np.argsort(-sources.counts[k])[:50])) / 10,
            stays_with_source=nearest == k, top_words=[dictionary[int(w)] for w in top10],
        ))
    return out


def loglik_change(trace: list, iterations: int) -> float:
    """Relative change of the training log-likelihood over the last quarter
    (no pruning happens there)."""
    tr = dict(trace)
    q = sorted(i for i in tr if i >= 3 * iterations // 4)
    return abs(tr[q[-1]] - tr[q[0]]) / abs(tr[q[0]]) if len(q) > 1 else float("nan")


@dataclass
class Check:
    name: str
    value: str
    passed: bool
    rule: str


def check_criteria(crit: dict, *, credit_left: int, credit_total: int, mismatch: float, roc: float,
                   precision: float, ll_change: float) -> list[Check]:
    return [
        Check("credit topics left", f"{credit_left}/{credit_total}", credit_left >= crit["min_credit_topics"],
              f">= {crit['min_credit_topics']}"),
        Check("credit mismatch", f"{mismatch:.0%}", mismatch <= crit["max_credit_mismatch"],
              f"<= {crit['max_credit_mismatch']:.0%}"),
        Check("AUC", f"{roc:.3f}", roc >= crit["min_auc"], f">= {crit['min_auc']}"),
        Check("precision", f"{precision:.1%}", precision >= crit["min_precision"], f">= {crit['min_precision']:.0%}"),
        Check("log-likelihood change", f"{ll_change:.2%}", ll_change <= crit["max_loglik_change"],
              f"<= {crit['max_loglik_change']:.0%}"),
    ]
