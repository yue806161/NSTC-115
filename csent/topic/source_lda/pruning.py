"""Superset topic reduction (paper Section III-C-3).

The paper leaves the details open ("topics not appearing in a frequent
enough of documents were eliminated"). Each rule is a class with the same
interface, so a new rule is added without touching the sampler:

    AuthorsCodePruning  the authors' code (srclda.cpp, prune) -- default
    NoPruning           keep every topic

topic.pruning in the config picks one (pruning_from_config).
"""
from __future__ import annotations

from typing import Protocol

import numpy as np


class PruningRule(Protocol):
    def prune(self, it: int, iterations: int, active: np.ndarray, nk: np.ndarray,
              n_known: int, n_free: int) -> list[int]:
        """Called before every sweep. Sets active[k] = False for the topics
        it removes and returns them."""


class NoPruning:
    def prune(self, it, iterations, active, nk, n_known, n_free) -> list[int]:
        return []


class AuthorsCodePruning:
    """Every `burn` iterations, hide the topics (known or free) with the
    fewest tokens so that the number of topics above n_free falls linearly
    from n_known at iteration `burn` to 0 at 3/4 of the run; never fewer than
    n_free topics in total."""

    def __init__(self, burn: int):
        self.burn = burn

    def prune(self, it, iterations, active, nk, n_known, n_free) -> list[int]:
        if it == 0 or it % self.burn or active.sum() <= n_free:
            return []
        denom = min(self.burn - (3 * iterations) // 4, -1)
        des_y = int(n_known / denom * (it - self.burn) + n_known)  # int(): truncation, as in C++
        cur_y = int(active.sum()) - n_free
        if cur_y <= des_y:
            return []
        order = sorted(np.where(active)[0], key=lambda k: (nk[k], k))
        marked = set(order[: cur_y - des_y])
        hidden = []
        for k in range(active.shape[0]):
            if active[k] and k in marked and active.sum() > n_free:
                active[k] = False
                hidden.append(k)
        return hidden


def pruning_from_config(t: dict) -> PruningRule:
    rule = t.get("pruning", "authors_code")
    if rule == "authors_code":
        return AuthorsCodePruning(int(t["burn"]))
    if rule == "none":
        return NoPruning()
    raise ValueError(f"unknown topic.pruning: {rule!r} (authors_code | none)")
