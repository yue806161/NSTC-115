from datetime import date

import pytest

from csent.dates import to_date
from csent.storage import source_label
from csent.sentiment import article_score


def test_to_date_formats():
    assert to_date("Aug 11 , 2026") == date(2026, 8, 11)
    assert to_date("2026-08-11") == date(2026, 8, 11)
    assert to_date("May 1996") is None


def test_source_label_handles_stray_spaces():
    assert source_label("Financia l Times; London (UK)") == "FT"
    assert source_label("Wall Street Journal, Eastern edition") == "WSJ"
    assert source_label("Something else") is None


def test_article_score():
    s = article_score(["positive", "negative", "negative", "neutral"])
    assert s["score"] == pytest.approx(-0.25)
    assert (s["n_positive"], s["n_negative"], s["n_neutral"]) == (1, 2, 1)
    assert article_score([])["score"] is None


def test_cleaner_drops_entities_countries_stopwords_and_lm_words():
    pytest.importorskip("stanza")
    from csent.clean import Cleaner

    cfg = {
        "clean": {
            "device": "cpu",
            "batch_size": 4,
            "max_chars": 100000,
            "drop_entity_labels": ["ORG", "PERSON", "GPE", "NORP", "LOC"],
            "min_token_len": 2,
        }
    }
    cleaner = Cleaner(cfg, lm_words={"default": "negative", "strong": "positive"})
    text = "Goldman Sachs warned that bond defaults in Argentina were rising despite strong loan demand."
    (c,) = cleaner.analyze_texts([text])
    assert "bond" in c.tokens and "loan" in c.tokens and "warn" in c.tokens  # lemmatized
    for dropped in ("goldman", "sachs", "argentina", "that", "the", "default", "strong", "."):
        assert dropped not in c.tokens
    # What was removed is kept with offsets into the original text (step 4).
    assert {text[e["start"] : e["end"]] for e in c.entities} >= {"Goldman Sachs", "Argentina"}
    assert {(w["word"], w["polarity"]) for w in c.sentiment_words} == {
        ("defaults", "negative"), ("strong", "positive")
    }


def test_restore_puts_removed_words_back_on_their_sentences():
    from csent.sentiment import restore

    text = "Enron defaulted. Ford gained."
    spans = [("Enron defaulted.", 0, 16), ("Ford gained.", 17, 29)]
    clean = {
        "entities": [{"text": "Enron", "label": "ORG", "start": 0, "end": 5},
                     {"text": "Ford", "label": "ORG", "start": 17, "end": 21}],
        "sentiment_words": [{"word": "defaulted", "polarity": "negative", "start": 6, "end": 15},
                            {"word": "gained", "polarity": "positive", "start": 22, "end": 28}],
    }
    a, b = restore(spans, clean)
    assert a["entities"] == [{"text": "Enron", "label": "ORG"}]
    assert a["sentiment_words"] == [{"word": "defaulted", "polarity": "negative"}]
    assert b["entities"] == [{"text": "Ford", "label": "ORG"}]
    assert text[17:29] == "Ford gained."
    assert restore(spans, None)[0] == {"entities": None, "sentiment_words": None}


def test_hash_sample_is_deterministic_and_salted():
    from csent.utils import in_hash_sample

    ids = [f"id{i}" for i in range(5000)]
    a = [in_hash_sample(i, 0.1) for i in ids]
    assert a == [in_hash_sample(i, 0.1) for i in ids]
    assert 0.07 < sum(a) / len(ids) < 0.13
    b = [in_hash_sample(i, 0.1, salt="heldout:") for i in ids]
    assert a != b


def test_auc():
    import numpy as np

    from csent.evaluation.metrics import auc

    assert auc(np.array([0.9, 0.8, 0.1, 0.2]), np.array([1, 1, 0, 0])) == 1.0
    assert auc(np.array([0.1, 0.2, 0.9, 0.8]), np.array([1, 1, 0, 0])) == 0.0

