from database.articles import get_history, is_fetched, mark_fetched


def test_is_fetched_false_for_unknown_url(tmp_db_path):
    assert is_fetched("https://example.com/a", db_path=tmp_db_path) is False


def test_mark_fetched_then_is_fetched(tmp_db_path):
    mark_fetched(
        "https://example.com/a",
        title="A Title",
        source_name="Example",
        content="Full article text.",
        db_path=tmp_db_path,
    )
    assert is_fetched("https://example.com/a", db_path=tmp_db_path) is True


def test_mark_fetched_populates_category_and_public_at(tmp_db_path):
    # Regression coverage for the earlier bug where these were never stored.
    mark_fetched(
        "https://example.com/a",
        title="A Title",
        source_name="Example",
        content="Body",
        category="finance",
        public_at="2024-03-05",
        db_path=tmp_db_path,
    )
    rows = get_history(db_path=tmp_db_path)
    assert len(rows) == 1
    assert rows[0]["category"] == "finance"
    assert rows[0]["public_at"] == "2024-03-05"
    assert rows[0]["content"] == "Body"
    assert rows[0]["version"]
    assert rows[0]["uuid"]


def test_mark_fetched_is_idempotent_by_url(tmp_db_path):
    mark_fetched("https://example.com/a", title="v1", source_name="s", content="c", db_path=tmp_db_path)
    mark_fetched("https://example.com/a", title="v2", source_name="s", content="c", db_path=tmp_db_path)
    rows = get_history(db_path=tmp_db_path)
    assert len(rows) == 1
    assert rows[0]["title"] == "v2"


def test_get_history_filters_by_source_name(tmp_db_path):
    mark_fetched("https://a.com/1", title="A", source_name="Site A", content="c", db_path=tmp_db_path)
    mark_fetched("https://b.com/1", title="B", source_name="Site B", content="c", db_path=tmp_db_path)
    rows = get_history(source_name="Site A", db_path=tmp_db_path)
    assert len(rows) == 1
    assert rows[0]["title"] == "A"


def test_get_history_respects_limit(tmp_db_path):
    for i in range(5):
        mark_fetched(f"https://example.com/{i}", title=f"t{i}", source_name="s", content="c", db_path=tmp_db_path)
    rows = get_history(limit=2, db_path=tmp_db_path)
    assert len(rows) == 2


def test_get_history_empty_db_returns_empty_list(tmp_db_path):
    assert get_history(db_path=tmp_db_path) == []
