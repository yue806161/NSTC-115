"""Numba kernels of the collapsed Gibbs sampler (Algorithm 1 of the paper).

Topics 0..n_known-1 are known topics whose word prior is
prior[t, a, w] = X_tw ** g_t(l_a) at integration point a (weight lam_w[a]);
the others are free topics with the symmetric prior beta. Inactive
(pruned) topics are skipped.
"""
import numpy as np
from numba import njit


@njit(cache=True)
def _seed(seed):
    np.random.seed(seed)


@njit(cache=True)
def _init(words, docs, z, ndk, nkw, nk):
    for i in range(words.shape[0]):
        k = z[i]
        ndk[docs[i], k] += 1
        nkw[k, words[i]] += 1
        nk[k] += 1


@njit(cache=True)
def _sweep(words, docs, z, ndk, nkw, nk, prior, prior_sum, lam_w, beta, v_beta, alpha, active):
    """One collapsed Gibbs pass. Topics 0..n_known-1 are known topics with
    prior[j, a, w] = X_jw ** g_j(l_a); the rest are free topics."""
    n_topics = nk.shape[0]
    n_known = prior.shape[0]
    n_steps = lam_w.shape[0]
    cum = np.empty(n_topics)
    for i in range(words.shape[0]):
        w = words[i]
        d = docs[i]
        k = z[i]
        ndk[d, k] -= 1
        nkw[k, w] -= 1
        nk[k] -= 1
        total = 0.0
        for t in range(n_topics):
            if active[t]:
                if t < n_known:
                    word_p = 0.0
                    for a in range(n_steps):
                        word_p += lam_w[a] * (nkw[t, w] + prior[t, a, w]) / (nk[t] + prior_sum[t, a])
                else:
                    word_p = (nkw[t, w] + beta) / (nk[t] + v_beta)
                total += (ndk[d, t] + alpha) * word_p
            cum[t] = total
        u = np.random.random() * total
        k = 0
        while k < n_topics - 1 and (cum[k] < u or not active[k]):
            k += 1
        z[i] = k
        ndk[d, k] += 1
        nkw[k, w] += 1
        nk[k] += 1


@njit(cache=True)
def _sweep_test(words, docs, z, ndk, nkw, nk, base_nkw, base_nk, prior, prior_sum, lam_w, beta, v_beta, alpha, active):
    """Gibbs pass over held-out documents with the training counts fixed
    (paper III-C-5a, estimation via Gibbs sampling): word counts are
    training + test counts, topic-document counts are the test document's."""
    n_topics = nk.shape[0]
    n_known = prior.shape[0]
    n_steps = lam_w.shape[0]
    cum = np.empty(n_topics)
    for i in range(words.shape[0]):
        w = words[i]
        d = docs[i]
        k = z[i]
        ndk[d, k] -= 1
        nkw[k, w] -= 1
        nk[k] -= 1
        total = 0.0
        for t in range(n_topics):
            if active[t]:
                cw = base_nkw[t, w] + nkw[t, w]
                ct = base_nk[t] + nk[t]
                if t < n_known:
                    word_p = 0.0
                    for a in range(n_steps):
                        word_p += lam_w[a] * (cw + prior[t, a, w]) / (ct + prior_sum[t, a])
                else:
                    word_p = (cw + beta) / (ct + v_beta)
                total += (ndk[d, t] + alpha) * word_p
            cum[t] = total
        u = np.random.random() * total
        k = 0
        while k < n_topics - 1 and (cum[k] < u or not active[k]):
            k += 1
        z[i] = k
        ndk[d, k] += 1
        nkw[k, w] += 1
        nk[k] += 1


@njit(cache=True)
def _log_likelihood(words, docs, theta, phi):
    """sum_i log sum_k theta[d_i, k] * phi[k, w_i]"""
    ll = 0.0
    for i in range(words.shape[0]):
        p = 0.0
        for k in range(phi.shape[0]):
            p += theta[docs[i], k] * phi[k, words[i]]
        ll += np.log(p)
    return ll
