import re
from datetime import date

import pytest

from conftest import article
from newsdb import stats
from newsdb.parser import DEFAULT_PLACEHOLDERS, empty_text_pattern, is_empty_full_text, parse_file

EMPTY = [None, "", "   ", "\n", "無法使用。", "無法使用", "无法使用。", "无法使用", " 無法使用 。 ", "無 法 使 用。", "Not available."]
NOT_EMPTY = ["Company Amount", "FICTION", "(END)", "無法使用的設備已經修好。", "Body text."]


# --------------------------------------------------------------------------
# Empty full text
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text", EMPTY)
def test_empty_full_text(text):
    assert is_empty_full_text(text)


@pytest.mark.parametrize("text", NOT_EMPTY)
def test_short_but_real_full_text_is_kept(text):
    assert not is_empty_full_text(text)


@pytest.mark.parametrize(
    "placeholders",
    [DEFAULT_PLACEHOLDERS, ("無法使用", "Company Amount"), ("N/A (see p.2)",), ()],
)
def test_mongo_pattern_agrees_with_python_rule(placeholders):
    # MongoDB gets a regex built from the same list; both must agree.
    regex = re.compile(empty_text_pattern(placeholders), re.IGNORECASE)
    samples = EMPTY + NOT_EMPTY + ["company   amount.", "N/A (see p.2)", "n / a(see p.2)。"]
    for text in samples:
        if text is None:  # handled by {"full_text": None} in the filter
            continue
        assert bool(regex.search(text)) == is_empty_full_text(text, placeholders), (placeholders, text)


def test_custom_placeholders():
    assert is_empty_full_text("Company Amount", ("Company Amount",))
    assert not is_empty_full_text("無法使用。", ("Company Amount",))
    assert is_empty_full_text("  ", ())


def test_mongo_filter_uses_configured_placeholders():
    pytest.importorskip("pymongo")
    from newsdb.db.mongo_db import empty_full_text_filter

    query = empty_full_text_filter(("Company Amount",))
    regex = query["$or"][1]["full_text"]
    assert regex.search("company amount")
    assert not regex.search("無法使用。")
    assert query["$or"][0] == {"full_text": None}


def test_parse_file_keeps_placeholder_text(tmp_path, write_export):
    # The parser itself does not drop anything; import decides.
    path = write_export(tmp_path / "x.txt", article("1", date(2000, 1, 1), full_text="無法使用。"))
    [record] = parse_file(path)
    assert record["full_text"] == "無法使用。"
    assert record["proquest_id"] == "1"


# --------------------------------------------------------------------------
# Date ranges
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "year, month, start, end, expected",
    [
        (None, None, None, None, (None, None)),
        (2000, None, None, None, (date(2000, 1, 1), date(2001, 1, 1))),
        (2000, 6, None, None, (date(2000, 6, 1), date(2000, 7, 1))),
        (2000, 12, None, None, (date(2000, 12, 1), date(2001, 1, 1))),
        (None, None, "1996-06", "1997-03", (date(1996, 6, 1), date(1997, 4, 1))),
        (None, None, "1996", None, (date(1996, 1, 1), None)),
        (None, None, None, "2003-12-31", (None, date(2004, 1, 1))),
        (None, None, "2000-02-28", "2000-02-29", (date(2000, 2, 28), date(2000, 3, 1))),
    ],
)
def test_build_range(year, month, start, end, expected):
    r = stats.build_range(year, month, start, end)
    assert (r.start, r.end) == expected


@pytest.mark.parametrize(
    "year, month, start, end",
    [
        (None, 6, None, None),        # --month without --year
        (2000, None, "2000", None),   # --year together with --from
        (None, None, "2000/06", None),
        (None, None, "2000-13", None),
    ],
)
def test_build_range_rejects_bad_input(year, month, start, end):
    with pytest.raises(ValueError):
        stats.build_range(year, month, start, end)


def test_date_range_is_inclusive_of_to():
    r = stats.build_range(None, None, "2000-01", "2000-02")
    assert date(2000, 1, 1) in r
    assert date(2000, 2, 29) in r
    assert date(2000, 3, 1) not in r
    assert date(1999, 12, 31) not in r
    assert None not in r
    assert None in stats.DateRange()


def test_period_key():
    d = date(2000, 6, 5)
    assert stats.period_key(d, None) == stats.ALL
    assert stats.period_key(d, "year") == "2000"
    assert stats.period_key(d, "month") == "2000-06"
    assert stats.period_key(None, "month") == "日期不明"


# --------------------------------------------------------------------------
# Figures from files
# --------------------------------------------------------------------------

@pytest.fixture
def data_dir(tmp_path, write_export):
    """FT: 2 files (one duplicate article, one empty); WSJ: 1 file."""
    data = tmp_path / "Data"
    write_export(
        data / "FT" / "2000" / "01" / "ProQuestDocuments-2000-01-05第一頁.txt",
        article("1", date(2000, 1, 5), full_text="abc"),
        article("2", date(2000, 1, 5), full_text="無法使用。"),
    )
    write_export(
        data / "FT" / "2000" / "02" / "ProQuestDocuments--2000-02-01.第一頁.txt.txt",
        article("1", date(2000, 1, 5), full_text="abc"),      # same article again
        article("3", date(2000, 2, 1), full_text="日本"),      # 6 bytes in UTF-8
    )
    write_export(
        data / "WSJ" / "2003" / "01" / "ProQuestDocuments-2003-01-02第一頁.txt",
        article("w1", date(2003, 1, 2), full_text="hello", publication="Wall Street Journal"),
    )
    return data


def test_from_files_totals(data_dir):
    report = stats.from_files(data_dir, stats.DateRange(), by=None)
    ft = report.buckets[("FT", stats.ALL)]
    wsj = report.buckets[("WSJ", stats.ALL)]

    assert (ft.files, ft.records, ft.unique, ft.empty) == (2, 4, 3, 1)
    assert ft.text_bytes == 3 + 3 + 6
    assert (ft.first, ft.last) == (date(2000, 1, 5), date(2000, 2, 1))
    assert ft.file_bytes == sum(p.stat().st_size for p in (data_dir / "FT").rglob("*.txt*"))
    assert (wsj.files, wsj.records, wsj.empty, wsj.text_bytes) == (1, 1, 0, 5)
    assert any("檔名不正規的檔案 1 個" in n for n in report.notes)


def test_from_files_by_month_and_filtered(data_dir):
    report = stats.from_files(data_dir, stats.build_range(2000, 1, None, None), by="month")
    assert set(report.buckets) == {("FT", "2000-01")}
    jan = report.buckets[("FT", "2000-01")]
    # Only the January file is opened, but its articles are counted by their own date.
    assert (jan.files, jan.records, jan.unique, jan.empty) == (1, 2, 2, 1)


def test_from_files_by_year(data_dir):
    report = stats.from_files(data_dir, stats.DateRange(), by="year")
    assert set(report.buckets) == {("FT", "2000"), ("WSJ", "2003")}


def test_render_has_subtotals_and_total(data_dir):
    text = stats.render(stats.from_files(data_dir, stats.DateRange(), by="month"))
    lines = text.splitlines()
    assert any(line.split()[:2] == ["FT", "小計"] for line in lines)
    assert any(line.split()[:2] == ["合計", stats.ALL] for line in lines)


def test_render_empty_range(data_dir):
    text = stats.render(stats.from_files(data_dir, stats.build_range(1990, None, None, None), by=None))
    assert "沒有資料" in text


def test_human_bytes():
    assert stats.human_bytes(0) == "0 B"
    assert stats.human_bytes(1536) == "1.5 KB"
    assert stats.human_bytes(5 * 1024**3) == "5.0 GB"
    assert stats.human_bytes(None) == "-"
