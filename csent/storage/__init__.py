"""Reading raw articles (read-only) and storing results, behind two small
interfaces (ArticleSource, ResultStore) so SQLite and MongoDB are
interchangeable."""
from csent.storage.sources import ArticleSource, article_filter, iter_filtered, open_source, source_label
from csent.storage.stores import ResultStore, open_store

__all__ = [
    "ArticleSource", "ResultStore", "article_filter", "iter_filtered", "open_source", "open_store", "source_label",
]
