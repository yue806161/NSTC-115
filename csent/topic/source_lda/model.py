"""Source-LDA model: settings, training (Algorithm 1) and the fitted result.

    params  = SourceLDAParams.from_config(cfg["topic"])
    model   = SourceLDA(params, sources, vocab_size, pruning_from_config(cfg["topic"]))
    fitted  = model.fit(corpus.words, corpus.docs, corpus.n_docs)
    fitted.theta(), fitted.phi(), fitted.heldout_perplexity(...)
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field, replace

import numpy as np

from csent.topic.knowledge import KnowledgeSources
from csent.topic.source_lda.kernels import _init, _log_likelihood, _seed, _sweep, _sweep_test
from csent.topic.source_lda.prior import GCalibration, KnownPrior
from csent.topic.source_lda.pruning import PruningRule

log = logging.getLogger("csent.topic.source_lda")


@dataclass(frozen=True)
class SourceLDAParams:
    num_free_topics: int
    mu: float
    sigma: float
    lambda_steps: int
    epsilon: float
    iterations: int
    seed: int
    g_grid: int
    g_samples: int
    alpha: float | None = None   # None = 50 / T (paper)
    beta: float | None = None    # None = 200 / V (paper)

    @classmethod
    def from_config(cls, t: dict) -> "SourceLDAParams":
        return cls(
            num_free_topics=int(t["num_free_topics"]), mu=float(t["mu"]), sigma=float(t["sigma"]),
            lambda_steps=int(t["lambda_steps"]), epsilon=float(t["epsilon"]), iterations=int(t["iterations"]),
            seed=int(t["seed"]), g_grid=int(t["g_grid"]), g_samples=int(t["g_samples"]),
            alpha=None if t.get("alpha") is None else float(t["alpha"]),
            beta=None if t.get("beta") is None else float(t["beta"]),
        )

    def with_(self, **changes) -> "SourceLDAParams":
        return replace(self, **changes)


def compute_theta(ndk, alpha, active=None):
    """Eq. 1, over the topics still in the model (pruned topics get 0)."""
    if active is None:
        active = np.ones(ndk.shape[1], dtype=bool)
    theta = np.where(active[None, :], ndk + alpha, 0.0)
    return theta / theta.sum(axis=1, keepdims=True)


def compute_phi(nkw, nk, prior: KnownPrior, beta):
    """Eq. 4: known topics integrate lambda out; free topics use beta."""
    n_known, vocab = prior.prior.shape[0], nkw.shape[1]
    phi = np.empty(nkw.shape)
    for k in range(n_known):
        phi[k] = (prior.lam_w[:, None] * (nkw[k][None, :] + prior.prior[k])
                  / (nk[k] + prior.prior_sum[k])[:, None]).sum(axis=0)
    phi[n_known:] = (nkw[n_known:] + beta) / (nk[n_known:, None] + vocab * beta)
    return phi


@dataclass
class FittedSourceLDA:
    ndk: np.ndarray
    nkw: np.ndarray
    nk: np.ndarray
    active: np.ndarray
    prior: KnownPrior
    alpha: float
    beta: float
    n_known: int
    trace: list = field(default_factory=list)   # (iteration, log-likelihood per token)
    pruned: list = field(default_factory=list)  # (iteration, topic, tokens it held)

    def theta(self) -> np.ndarray:
        return compute_theta(self.ndk, self.alpha, self.active)

    def phi(self) -> np.ndarray:
        return compute_phi(self.nkw, self.nk, self.prior, self.beta)

    def heldout_perplexity(self, words, docs, n_docs, iterations, seed) -> float:
        """Perplexity of held-out documents (paper III-C-5a, Gibbs estimation):
        sample their topics with the training counts fixed, then
        exp(-sum log p(w) / N), theta from the test assignments (Eq. 1),
        phi from training + test counts (Eq. 4)."""
        rng = np.random.default_rng(seed)
        n_topics, vocab = self.nkw.shape
        act = np.where(self.active)[0]
        z = act[rng.integers(0, len(act), size=len(words))].astype(np.int32)
        ndk = np.zeros((n_docs, n_topics), dtype=np.int32)
        nkw = np.zeros((n_topics, vocab), dtype=np.int32)
        nk = np.zeros(n_topics, dtype=np.int64)
        _init(words, docs, z, ndk, nkw, nk)
        _seed(seed)
        started = time.time()
        for i in range(1, iterations + 1):
            if i % 10 == 0:
                log.info("held-out sampling %d/%d (%.0fs)", i, iterations, time.time() - started)
            _sweep_test(words, docs, z, ndk, nkw, nk, self.nkw, self.nk, self.prior.prior, self.prior.prior_sum,
                        self.prior.lam_w, self.beta, vocab * self.beta, self.alpha, self.active)
        phi = compute_phi(self.nkw + nkw, self.nk + nk, self.prior, self.beta)
        ll = _log_likelihood(words, docs, compute_theta(ndk, self.alpha, self.active), phi)
        return float(np.exp(-ll / len(words)))


class SourceLDA:
    """Collapsed Gibbs sampler for Source-LDA. The pruning rule is passed in,
    so rules can be swapped without changing the sampler."""

    def __init__(self, params: SourceLDAParams, sources: KnowledgeSources, vocab_size: int,
                 pruning: PruningRule, calibration: GCalibration | None = None):
        self.params = params
        self.sources = sources
        self.vocab_size = vocab_size
        self.pruning = pruning
        self.calibration = calibration or GCalibration.estimate(
            sources.counts, params.epsilon, params.g_grid, params.g_samples, np.random.default_rng(params.seed))

    def topic_label(self, k: int) -> str:
        n_known = len(self.sources)
        return self.sources.names[k] if k < n_known else f"free:{k - n_known}"

    def fit(self, words, docs, n_docs, log_every: int = 50, progress_every: int = 10) -> FittedSourceLDA:
        """Every `log_every` iterations log the training log-likelihood per
        token (convergence); every `progress_every` a short progress line."""
        p = self.params
        vocab, n_known = self.vocab_size, len(self.sources)
        n_topics = n_known + p.num_free_topics
        alpha = p.alpha if p.alpha is not None else 50.0 / n_topics
        beta = p.beta if p.beta is not None else 200.0 / vocab
        prior = KnownPrior.build(self.sources.counts, p.epsilon, self.calibration, p.mu, p.sigma, p.lambda_steps)

        rng = np.random.default_rng(p.seed)
        _seed(p.seed)
        z = rng.integers(0, n_topics, size=len(words)).astype(np.int32)
        ndk = np.zeros((n_docs, n_topics), dtype=np.int32)
        nkw = np.zeros((n_topics, vocab), dtype=np.int32)
        nk = np.zeros(n_topics, dtype=np.int64)
        active = np.ones(n_topics, dtype=np.bool_)
        _init(words, docs, z, ndk, nkw, nk)
        fitted = FittedSourceLDA(ndk, nkw, nk, active, prior, alpha, beta, n_known)

        started = time.time()
        # Same loop as the authors' code (srclda.cpp, gibbs): iterations 0..I,
        # pruning before the sweep.
        for it in range(p.iterations + 1):
            for k in self.pruning.prune(it, p.iterations, active, nk, n_known, p.num_free_topics):
                fitted.pruned.append((it, int(k), int(nk[k])))
                log.info("iteration %d: pruned topic %s (%d tokens)", it, self.topic_label(k), nk[k])
            _sweep(words, docs, z, ndk, nkw, nk, prior.prior, prior.prior_sum, prior.lam_w, beta, vocab * beta,
                   alpha, active)
            if it > 0 and it % progress_every == 0:
                per_it = (time.time() - started) / (it + 1)
                log.info("progress %d/%d | %.2f s/iteration | topics left %d (known %d) | about %.0f min to go",
                         it, p.iterations, per_it, active.sum(), active[:n_known].sum(),
                         per_it * (p.iterations - it) / 60)
            if it == 0 or it % log_every == 0 or it == p.iterations:
                ll = _log_likelihood(words, docs, fitted.theta(), fitted.phi()) / len(words)
                fitted.trace.append((it, ll))
                log.info("iteration %d/%d (%.0fs): log-likelihood/token %.4f, perplexity %.1f",
                         it, p.iterations, time.time() - started, ll, np.exp(-ll))
        return fitted
