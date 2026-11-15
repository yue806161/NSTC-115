"""Source-LDA (Wood, Tan, Wang & Arnold, "Source-LDA: Enhancing probabilistic
topic models using prior knowledge sources", ICDE 2017), full model of
Section III-C. Where the paper leaves details open, the authors' code
(github.com/ucla-scai/Source-LDA) is followed: lambda integration range,
epsilon, pruning schedule, and the Reuters settings K = 100, A = 25.

    kernels   numba Gibbs sweeps
    prior     known-topic priors: g calibration, lambda integration
    pruning   superset topic reduction rules
    model     SourceLDAParams, SourceLDA (training), FittedSourceLDA

    python -m csent.topic.source_lda      train, write topics.csv, select credit articles
"""
from csent.topic.source_lda.model import FittedSourceLDA, SourceLDA, SourceLDAParams, compute_phi, compute_theta
from csent.topic.source_lda.prior import GCalibration, KnownPrior, js_divergence
from csent.topic.source_lda.pruning import AuthorsCodePruning, NoPruning, PruningRule, pruning_from_config

__all__ = [
    "AuthorsCodePruning", "FittedSourceLDA", "GCalibration", "KnownPrior", "NoPruning", "PruningRule",
    "SourceLDA", "SourceLDAParams", "compute_phi", "compute_theta", "js_divergence", "pruning_from_config",
]
