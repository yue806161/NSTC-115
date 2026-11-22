"""Known-topic priors (paper Definitions 2-3, Section III-C).

    X_t[w]     = n_w(source t) + epsilon            source hyperparameters
    prior_t[w] = X_t[w] ** g_t(lambda)              lambda ~ N(mu, sigma)

g_t maps lambda so that the JS divergence between the source distribution
and Dirichlet draws with prior X_t ** g_t(lambda) falls linearly with lambda
(Fig. 4). lambda is integrated out on a few points; like the authors' code
(srclda.cpp, Load_deltas) the points lie on [mu - 2 sigma, mu + 2 sigma]
within [0, 1], with sigma a standard deviation.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def js_divergence(p, q):
    m = 0.5 * (p + q)
    with np.errstate(divide="ignore", invalid="ignore"):
        kl_pm = np.where(p > 0, p * np.log(p / m), 0.0).sum(axis=-1)
        kl_qm = np.where(q > 0, q * np.log(q / m), 0.0).sum(axis=-1)
    return 0.5 * (kl_pm + kl_qm)


def estimate_g(x, grid_size: int, samples: int, rng) -> tuple[np.ndarray, np.ndarray]:
    """g for one source: the mean JS divergence f(l) between the source
    distribution and Dir(x**l) draws falls as l goes 0 -> 1; g(l) is chosen
    so that f(g(l)) falls linearly instead. Returns the grid and g on it
    (monotone, g(0) = 0, g(1) = 1)."""
    p = x / x.sum()
    grid = np.linspace(0.0, 1.0, grid_size)
    f = np.empty(grid_size)
    for i, lam in enumerate(grid):
        draws = rng.gamma(x**lam, size=(samples, x.shape[0]))
        draws /= np.maximum(draws.sum(axis=1, keepdims=True), 1e-300)
        f[i] = js_divergence(p[None, :], draws).mean()
    f = np.minimum.accumulate(f)  # monotone decrease despite sampling noise
    target = f[0] + grid * (f[-1] - f[0])
    g = np.interp(-target, -f, grid)
    g[0], g[-1] = 0.0, 1.0
    return grid, np.maximum.accumulate(g)


@dataclass
class GCalibration:
    """g of every knowledge source. Depends on the sources only, not on
    mu / sigma, so a parameter search estimates it once."""

    grids: list[np.ndarray]
    values: list[np.ndarray]

    @classmethod
    def estimate(cls, counts, epsilon: float, grid_size: int, samples: int, rng) -> "GCalibration":
        pairs = [estimate_g(row + epsilon, grid_size, samples, rng) for row in counts]
        return cls([p[0] for p in pairs], [p[1] for p in pairs])


def lambda_weights(mu: float, sigma: float, n_steps: int):
    """Integration points and normalised N(mu, sigma) weights. sigma = 0
    means lambda is fixed at mu."""
    if sigma == 0:
        return np.array([mu]), np.array([1.0])
    lo, hi = max(mu - 2 * sigma, 0.0), min(mu + 2 * sigma, 1.0)
    lam = np.linspace(lo, hi, n_steps) if n_steps > 1 else np.array([lo])
    w = np.exp(-0.5 * ((lam - mu) / sigma) ** 2)
    return lam, w / w.sum()


@dataclass
class KnownPrior:
    """prior[t, a, w], its sums over w, and the integration weights."""

    prior: np.ndarray
    prior_sum: np.ndarray
    lam_w: np.ndarray

    @classmethod
    def build(cls, counts, epsilon: float, calibration: GCalibration, mu: float, sigma: float,
              n_steps: int) -> "KnownPrior":
        lam_points, lam_w = lambda_weights(mu, sigma, n_steps)
        x = counts + epsilon
        prior = np.empty((x.shape[0], lam_points.shape[0], x.shape[1]))
        for t in range(x.shape[0]):
            g_at = np.interp(lam_points, calibration.grids[t], calibration.values[t])
            prior[t] = x[t][None, :] ** g_at[:, None]
        return cls(prior, prior.sum(axis=2), lam_w)
