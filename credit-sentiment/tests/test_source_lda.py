import numpy as np

from csent.topic.knowledge import KnowledgeSources, load_sources
from csent.topic.source_lda import AuthorsCodePruning, NoPruning, SourceLDA, SourceLDAParams
from csent.topic.source_lda.kernels import _init, _seed, _sweep
from csent.topic.source_lda.prior import GCalibration, KnownPrior, estimate_g, lambda_weights


def params(**kw):
    base = dict(num_free_topics=1, mu=0.7, sigma=0.3, lambda_steps=5, epsilon=0.01, iterations=30, seed=1,
                g_grid=11, g_samples=10, alpha=0.1, beta=0.01)
    base.update(kw)
    return SourceLDAParams(**base)


def test_g_is_monotone_from_0_to_1():
    x = np.concatenate([np.full(10, 50.0), np.full(90, 0.01)])
    grid, g = estimate_g(x, grid_size=11, samples=10, rng=np.random.default_rng(0))
    assert g[0] == 0.0 and g[-1] == 1.0
    assert np.all(np.diff(g) >= 0)


def test_lambda_points_cover_two_sigma_inside_0_1():
    # Same range as the authors' code: [max(mu-2s, 0), min(mu+2s, 1)].
    lam, w = lambda_weights(0.7, 0.3, 25)
    assert len(lam) == 25 and np.isclose(lam[0], 0.1) and np.isclose(lam[-1], 1.0)
    assert np.isclose(w.sum(), 1.0) and np.argmax(w) == np.argmin(abs(lam - 0.7))
    lam, w = lambda_weights(0.5, 0.0, 25)
    assert list(lam) == [0.5] and list(w) == [1.0]


def test_known_topic_captures_documents_written_from_its_source():
    """Documents drawn from words 0-9 load on the known topic whose source
    uses words 0-9; documents drawn from words 10-19 on the free topic."""
    rng = np.random.default_rng(0)
    vocab, n_docs, doc_len = 20, 200, 40
    words, docs, credit_doc = [], [], []
    for d in range(n_docs):
        lo = 0 if d % 2 == 0 else 10
        words += list(rng.integers(lo, lo + 10, size=doc_len))
        docs += [d] * doc_len
        credit_doc.append(d % 2 == 0)
    counts = np.zeros((1, vocab))
    # A long enough source: with only 50 per word some seeds lock the known
    # topic onto the other cluster (its prior is too weak to pull it back).
    counts[0, :10] = 500
    sources = KnowledgeSources(["credit/x"], np.array([True]), counts)
    fitted = SourceLDA(params(iterations=50), sources, vocab, NoPruning()).fit(
        np.array(words, dtype=np.int32), np.array(docs, dtype=np.int32), n_docs, log_every=50)
    assert fitted.nk.sum() == len(words) and fitted.ndk.sum() == len(words)
    share = fitted.ndk[:, 0] / doc_len
    credit_doc = np.array(credit_doc)
    assert share[credit_doc].mean() > 0.9 and share[~credit_doc].mean() < 0.1


def test_inactive_topic_receives_no_tokens():
    rng = np.random.default_rng(0)
    words = rng.integers(0, 5, size=200).astype(np.int32)
    docs = np.repeat(np.arange(10), 20).astype(np.int32)
    prior = np.ones((1, 3, 5))
    _, lam_w = lambda_weights(0.7, 0.3, 3)
    z = np.ones(200, dtype=np.int32)  # everything starts in the free topic
    ndk = np.zeros((10, 2), dtype=np.int32)
    nkw = np.zeros((2, 5), dtype=np.int32)
    nk = np.zeros(2, dtype=np.int64)
    _init(words, docs, z, ndk, nkw, nk)
    _seed(0)
    for _ in range(5):
        _sweep(words, docs, z, ndk, nkw, nk, prior, prior.sum(axis=2), lam_w, 0.1, 0.5, 0.1, np.array([False, True]))
    assert nk[0] == 0


def test_authors_code_pruning_reaches_k_topics_by_three_quarters():
    # 8 known + 4 free topics, keep K = 4, 1000 iterations, burn 100.
    n_known, n_free = 8, 4
    active = np.ones(n_known + n_free, dtype=bool)
    nk = np.arange(n_known + n_free)[::-1].astype(np.int64) * 10  # topic 11 smallest
    rule = AuthorsCodePruning(burn=100)
    remaining = {}
    for it in range(0, 1001):
        rule.prune(it, 1000, active, nk, n_known, n_free)
        if it % 100 == 0:
            remaining[it] = int(active.sum())
    assert remaining[100] == 12  # nothing pruned at the first check
    assert all(remaining[a] >= remaining[a + 100] for a in range(100, 1000, 100))
    assert remaining[800] == n_free and remaining[1000] == n_free
    # The topics with the fewest tokens go first, free or known.
    assert not active[n_known:].any() and active[:4].all()


def test_load_sources_marks_credit_folder_and_uses_given_tokenizer(tmp_path):
    from gensim import corpora

    (tmp_path / "credit").mkdir()
    (tmp_path / "other").mkdir()
    (tmp_path / "credit" / "bankruptcy.txt").write_text("chapter creditor chapter")
    (tmp_path / "other" / "sport.txt").write_text("goal match")
    dictionary = corpora.Dictionary([["chapter", "creditor", "goal", "match"]])
    sources = load_sources(tmp_path, dictionary, lambda texts: [t.split() for t in texts])
    assert sources.names == ["credit/bankruptcy", "other/sport"]
    assert list(sources.is_credit) == [True, False]
    assert sources.counts[0, dictionary.token2id["chapter"]] == 2 and sources.counts[1].sum() == 2


def test_heldout_perplexity_prefers_the_matching_source():
    rng = np.random.default_rng(0)
    vocab, doc_len = 20, 40

    def make(n_docs):
        return (rng.integers(0, 10, size=n_docs * doc_len).astype(np.int32),
                np.repeat(np.arange(n_docs), doc_len).astype(np.int32))

    tr_w, tr_d = make(100)
    te_w, te_d = make(20)
    result = {}
    for name, lo in [("match", 0), ("wrong", 10)]:
        counts = np.zeros((1, vocab))
        counts[0, lo : lo + 10] = 500
        sources = KnowledgeSources(["credit/x"], np.array([True]), counts)
        fitted = SourceLDA(params(), sources, vocab, NoPruning()).fit(tr_w, tr_d, 100, log_every=30)
        ppl = fitted.heldout_perplexity(te_w, te_d, 20, 20, 1)
        assert 1 < ppl < vocab
        result[name] = ppl
    assert result["match"] < result["wrong"]


def test_known_prior_shape():
    counts = np.array([[30.0, 10.0, 0.0, 0.0], [5.0, 5.0, 5.0, 5.0]])
    cal = GCalibration.estimate(counts, 0.01, 11, 10, np.random.default_rng(0))
    kp = KnownPrior.build(counts, 0.01, cal, 0.7, 0.3, 5)
    assert kp.prior.shape == (2, 5, 4) and np.allclose(kp.prior_sum, kp.prior.sum(axis=2))
    assert np.isclose(kp.lam_w.sum(), 1.0)
