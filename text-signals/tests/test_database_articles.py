from database.articles import get_history, is_fetched, mark_fetched


def test_is_fetched_false_for_unknown_url(mongo_collection):
    assert is_fetched("https://example.com/a", collection=mongo_collection) is False


def test_mark_fetched_then_is_fetched(mongo_collection):
    mark_fetched(
        "https://example.com/a",
        title="A Title",
        source_name="Example",
        content="Full article text.",
        collection=mongo_collection,
    )
    assert is_fetched("https://example.com/a", collection=mongo_collection) is True


def test_mark_fetched_populates_category_and_public_at(mongo_collection):
    # Regression coverage for the earlier bug where these were never stored.
    mark_fetched(
        "https://example.com/a",
        title="A Title",
        source_name="Example",
        content="Body",
        category="finance",
        public_at="2024-03-05",
        collection=mongo_collection,
    )
    rows = get_history(collection=mongo_collection)
    assert len(rows) == 1
    assert rows[0]["category"] == "finance"
    assert rows[0]["public_at"] == "2024-03-05"
    assert rows[0]["content"] == "Body"
    assert rows[0]["version"]
    assert rows[0]["uuid"]


def test_mark_fetched_is_idempotent_by_url(mongo_collection):
    mark_fetched("https://example.com/a", title="v1", source_name="s", content="c", collection=mongo_collection)
    mark_fetched("https://example.com/a", title="v2", source_name="s", content="c", collection=mongo_collection)
    rows = get_history(collection=mongo_collection)
    assert len(rows) == 1
    assert rows[0]["title"] == "v2"


def test_get_history_filters_by_source_name(mongo_collection):
    mark_fetched("https://a.com/1", title="A", source_name="Site A", content="c", collection=mongo_collection)
    mark_fetched("https://b.com/1", title="B", source_name="Site B", content="c", collection=mongo_collection)
    rows = get_history(source_name="Site A", collection=mongo_collection)
    assert len(rows) == 1
    assert rows[0]["title"] == "A"


def test_get_history_respects_limit(mongo_collection):
    for i in range(5):
        mark_fetched(f"https://example.com/{i}", title=f"t{i}", source_name="s", content="c", collection=mongo_collection)
    rows = get_history(limit=2, collection=mongo_collection)
    assert len(rows) == 2


def test_get_history_empty_db_returns_empty_list(mongo_collection):
    assert get_history(collection=mongo_collection) == []
