"""Stage 4 (Sentiment): for each selected article, fetch the ORIGINAL
full_text by id, split it into sentences with spaCy, label every sentence
with FinBERT (yiyanghkust/finbert-tone, truncated at 512 tokens), and score

    article score = (positive sentences - negative sentences) / all sentences

    python -m csent.sentiment --limit 20 --save-sentences
"""
from __future__ import annotations

import logging
import time
from itertools import islice

from csent.config import base_parser, load_config, setup_logging
from csent.storage import open_source, open_store
from csent.utils import batched

log = logging.getLogger("csent.sentiment")


def article_score(labels: list[str]) -> dict:
    n = len(labels)
    pos, neg = labels.count("positive"), labels.count("negative")
    return {
        "n_sentences": n,
        "n_positive": pos,
        "n_negative": neg,
        "n_neutral": n - pos - neg,
        "score": (pos - neg) / n if n else None,
    }


class SentenceSplitter:
    def __init__(self, model: str, max_chars: int = 2_000_000):
        import spacy

        # Sentence boundaries come from the dependency parser; NER and
        # lemmas are not needed here.
        self.nlp = spacy.load(model, disable=["ner", "lemmatizer"])
        self.nlp.max_length = max_chars

    def split(self, texts: list[str]) -> list[list[str]]:
        out = []
        for doc in self.nlp.pipe(texts, batch_size=16):
            out.append([s.text.strip() for s in doc.sents if any(ch.isalnum() for ch in s.text)])
        return out


class FinBert:
    def __init__(self, model: str, device: str, batch_size: int, max_length: int):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.torch = torch
        self.device = device
        self.tokenizer = AutoTokenizer.from_pretrained(model)
        self.model = AutoModelForSequenceClassification.from_pretrained(model).to(device).eval()
        if device == "cuda":
            self.model.half()
        # Read labels from the model instead of hard-coding the index order.
        self.labels = [self.model.config.id2label[i].lower() for i in range(self.model.config.num_labels)]
        if set(self.labels) != {"positive", "negative", "neutral"}:
            raise ValueError(f"unexpected FinBERT labels: {self.labels}")
        self.batch_size = batch_size
        self.max_length = max_length
        log.info("FinBERT %s on %s, labels %s", model, device, self.labels)

    def predict(self, sentences: list[str]) -> list[dict]:
        out = []
        for start in range(0, len(sentences), self.batch_size):
            chunk = sentences[start : start + self.batch_size]
            enc = self.tokenizer(
                chunk, padding=True, truncation=True, max_length=self.max_length, return_tensors="pt"
            ).to(self.device)
            with self.torch.no_grad():
                probs = self.torch.softmax(self.model(**enc).logits.float(), dim=-1).cpu().tolist()
            for p in probs:
                best = max(range(len(p)), key=p.__getitem__)
                out.append({"label": self.labels[best], **{f"p_{l}": p[i] for i, l in enumerate(self.labels)}})
        return out


def main() -> int:
    parser = base_parser(__doc__)
    parser.add_argument(
        "--save-sentences", action="store_true", help="Also store each sentence and its label"
    )
    args = parser.parse_args()
    setup_logging()
    cfg = load_config(args.config)
    s = cfg["sentiment"]

    source, store = open_source(cfg), open_store(cfg, args.write)
    try:
        ids = store.selected_ids()
        if not ids:
            log.error("no selected articles in topic_selection; run python -m csent.topic.source_lda first")
            return 1
        if not args.overwrite:
            done = store.existing_ids("sentiment_articles")
            ids = [i for i in ids if i not in done]
        ids = list(islice(ids, args.limit))
        log.info("%d articles to score", len(ids))

        splitter = SentenceSplitter(s["spacy_model"], int(cfg["clean"]["max_chars"]))
        finbert = FinBert(s["model"], s["device"], int(s["batch_size"]), int(s["max_length"]))

        total, started = 0, time.time()
        for id_batch in batched(ids, 50):
            articles = [a for a in source.get_by_ids(id_batch) if args.source in ("all", a["source"])]
            sentence_lists = splitter.split([a["full_text"] or "" for a in articles])
            flat = [sent for sents in sentence_lists for sent in sents]
            preds = finbert.predict(flat)

            art_rows, sent_rows, pos = [], [], 0
            for art, sents in zip(articles, sentence_lists):
                art_preds = preds[pos : pos + len(sents)]
                pos += len(sents)
                art_rows.append(
                    {
                        "id": art["id"],
                        "source": art["source"],
                        "publication_date": art["publication_date"],
                        **article_score([p["label"] for p in art_preds]),
                    }
                )
                if args.save_sentences:
                    sent_rows += [
                        {"id": f"{art['id']}:{i}", "article_id": art["id"], "idx": i, "sentence": sent, **p}
                        for i, (sent, p) in enumerate(zip(sents, art_preds))
                    ]
            store.upsert("sentiment_articles", art_rows)
            if args.save_sentences:
                # Drop sentences left over from an earlier run with a different split.
                store.delete_where("sentiment_sentences", "article_id", [a["id"] for a in articles])
                store.upsert("sentiment_sentences", sent_rows)
            total += len(art_rows)
            log.info(
                "scored %d/%d articles, %d sentences in this batch (%.2f articles/s)",
                total, len(ids), len(flat), total / max(time.time() - started, 1e-9),
            )
    finally:
        source.close()
        store.close()
    log.info("done: %d articles scored", total)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
