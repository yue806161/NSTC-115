from datetime import date
from pathlib import Path

import pytest

from conftest import article
from newsdb.files import (
    date_from_name,
    fix_names,
    normalized_txt_name,
    organize,
    source_collection,
    source_of,
    standard_name,
)


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "name, expected",
    [
        # Already standard.
        ("ProQuestDocuments-1996-06-01第一頁.txt", "ProQuestDocuments-1996-06-01第一頁.txt"),
        # Every slip seen in Data/ before the 2026-12-01 clean-up.
        ("ProQuestDocuments--2000-01-01.第一頁.txt", "ProQuestDocuments-2000-01-01第一頁.txt"),
        ("ProQuestDocuments--2000-07-01.第一頁.txt.txt", "ProQuestDocuments-2000-07-01第一頁.txt"),
        ("ProQuestDocuments-1996-11-26第一頁.txt.txt", "ProQuestDocuments-1996-11-26第一頁.txt"),
        ("ProQuestDocuments-1996-05-31.第一頁txt", "ProQuestDocuments-1996-05-31第一頁.txt"),
        ("ProQuestDocuments-1996-07-02第一頁txt.txt", "ProQuestDocuments-1996-07-02第一頁.txt"),
        ("ProQuestDocuments-1996-05-31.第二頁.txt", "ProQuestDocuments-1996-05-31第二頁.txt"),
        # Other plausible slips.
        ("ProQuestDocuments-1996-05-31-第一頁.txt", "ProQuestDocuments-1996-05-31第一頁.txt"),
        ("ProQuestDocuments_1996-6-1 第 二 页.TXT", "ProQuestDocuments-1996-06-01第二頁.txt"),
        ("proquestdocuments---2003--01--02..第四頁..txt", "ProQuestDocuments-2003-01-02第四頁.txt"),
        ("ProQuestDocuments-2003-01-02.txt", "ProQuestDocuments-2003-01-02.txt"),
        # Not an export name, or an impossible date: only the extension is fixed.
        ("ProQuestDocuments-2026-09-10_sample.txt", "ProQuestDocuments-2026-09-10_sample.txt"),
        ("ProQuestDocuments-1996-02-30第一頁.TXT", "ProQuestDocuments-1996-02-30第一頁.txt"),
        ("export.TXT", "export.txt"),
    ],
)
def test_standard_name(name, expected):
    assert standard_name(name) == expected


def test_standard_name_is_idempotent():
    once = standard_name("ProQuestDocuments--2000-07-01.第一頁.txt.txt")
    assert standard_name(once) == once


@pytest.mark.parametrize(
    "name, expected",
    [("a.第一頁txt", "a.第一頁.txt"), ("a.txt.txt", "a.txt"), ("a第一頁txt.txt", "a第一頁.txt"), ("a.TXT", "a.txt")],
)
def test_normalized_txt_name(name, expected):
    assert normalized_txt_name(name) == expected


def test_date_from_name_reads_misspelt_names():
    assert date_from_name(Path("ProQuestDocuments--2000-07-01.第一頁.txt.txt")) == date(2000, 7, 1)
    assert date_from_name(Path("ProQuestDocuments_1996-6-1 第二頁.txt")) == date(1996, 6, 1)
    assert date_from_name(Path("export.txt")) is None


def test_source_of_uses_closest_source_folder():
    assert source_of(Path("Data/FT/1996/06/x.txt")) == "FT"
    assert source_of(Path("Data/wsj/x.txt")) == "WSJ"
    assert source_collection(Path("Data/FT/x.txt")) == "FinancialTimes"
    assert source_of(Path("Data/test/x.txt")) is None
    # The file name itself is not a folder.
    assert source_of(Path("Data/other/FT")) is None


# --------------------------------------------------------------------------
# fix_names
# --------------------------------------------------------------------------

def _touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _names(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def test_fix_names_renames_and_keeps_content(tmp_path):
    _touch(tmp_path / "FT" / "ProQuestDocuments--2000-01-01.第一頁.txt.txt", "content A")
    _touch(tmp_path / "FT" / "ProQuestDocuments-1996-06-01第一頁.txt", "content B")

    renamed = fix_names([tmp_path / "FT"], log=lambda m: None)

    assert [p.name for p in renamed] == ["ProQuestDocuments-2000-01-01第一頁.txt"]
    assert _names(tmp_path) == [
        "FT/ProQuestDocuments-1996-06-01第一頁.txt",
        "FT/ProQuestDocuments-2000-01-01第一頁.txt",
    ]
    assert (tmp_path / "FT" / "ProQuestDocuments-2000-01-01第一頁.txt").read_text(encoding="utf-8") == "content A"


def test_fix_names_dry_run_changes_nothing(tmp_path):
    _touch(tmp_path / "ProQuestDocuments--2000-01-01.第一頁.txt")
    messages = []

    renamed = fix_names([tmp_path], dry_run=True, log=messages.append)

    assert len(renamed) == 1
    assert _names(tmp_path) == ["ProQuestDocuments--2000-01-01.第一頁.txt"]
    assert messages[0].startswith("would rename")


def test_fix_names_skips_when_target_exists(tmp_path):
    _touch(tmp_path / "ProQuestDocuments-2000-01-01第一頁.txt", "kept")
    _touch(tmp_path / "ProQuestDocuments--2000-01-01.第一頁.txt", "other export")
    messages = []

    renamed = fix_names([tmp_path], log=messages.append)

    assert renamed == []
    assert len(_names(tmp_path)) == 2
    assert (tmp_path / "ProQuestDocuments-2000-01-01第一頁.txt").read_text(encoding="utf-8") == "kept"
    assert any(m.startswith("warning") for m in messages)


def test_fix_names_case_only_rename(tmp_path):
    # On Windows x.TXT and x.txt are the same file; the rename must still happen.
    _touch(tmp_path / "export.TXT")
    fix_names([tmp_path], log=lambda m: None)
    assert _names(tmp_path) == ["export.txt"]


def test_fix_names_ignores_other_files(tmp_path):
    _touch(tmp_path / "notes.md")
    _touch(tmp_path / "news.db")
    assert fix_names([tmp_path], log=lambda m: None) == []
    assert _names(tmp_path) == ["news.db", "notes.md"]


def test_fix_names_twice_is_a_no_op(tmp_path):
    _touch(tmp_path / "ProQuestDocuments--2000-01-01.第一頁.txt.txt")
    fix_names([tmp_path], log=lambda m: None)
    assert fix_names([tmp_path], log=lambda m: None) == []


# --------------------------------------------------------------------------
# organize
# --------------------------------------------------------------------------

def test_organize_moves_by_name_date_and_removes_empty_folders(tmp_path):
    root = tmp_path / "FT"
    _touch(root / "1996" / "ProQuestDocuments-1996-06-01第一頁.txt")
    _touch(root / "2000" / "ProQuestDocuments-2000-12-30第一頁.txt")

    moved, skipped = organize([root], log=lambda m: None)

    assert (moved, skipped) == (2, 0)
    assert _names(tmp_path) == [
        "FT/1996/06/ProQuestDocuments-1996-06-01第一頁.txt",
        "FT/2000/12/ProQuestDocuments-2000-12-30第一頁.txt",
    ]
    assert not any(p.is_dir() and not any(p.iterdir()) for p in root.rglob("*"))


def test_organize_uses_content_when_name_has_no_date(tmp_path, write_export):
    root = tmp_path / "WSJ"
    write_export(
        root / "export.txt",
        article("1", date(2003, 3, 2)),
        article("2", date(2003, 3, 3)),
        article("3", date(2003, 4, 1)),
    )
    organize([root], log=lambda m: None)
    assert _names(tmp_path) == ["WSJ/2003/03/export.txt"]


def test_organize_leaves_undated_files_in_place(tmp_path, write_export):
    root = tmp_path / "WSJ"
    write_export(root / "export.txt", article("1", None))
    messages = []

    moved, skipped = organize([root], log=messages.append)

    assert (moved, skipped) == (0, 1)
    assert _names(tmp_path) == ["WSJ/export.txt"]
    assert any("no date" in m for m in messages)


def test_organize_does_not_overwrite(tmp_path):
    root = tmp_path / "FT"
    _touch(root / "1996" / "06" / "ProQuestDocuments-1996-06-01第一頁.txt", "already there")
    _touch(root / "ProQuestDocuments-1996-06-01第一頁.txt", "second copy")

    moved, skipped = organize([root], log=lambda m: None)

    assert (moved, skipped) == (0, 1)
    assert (root / "1996" / "06" / "ProQuestDocuments-1996-06-01第一頁.txt").read_text(encoding="utf-8") == "already there"
    assert (root / "ProQuestDocuments-1996-06-01第一頁.txt").exists()


def test_organize_dry_run_changes_nothing(tmp_path):
    root = tmp_path / "FT"
    _touch(root / "ProQuestDocuments-1996-06-01第一頁.txt")
    assert organize([root], dry_run=True, log=lambda m: None) == (1, 0)
    assert _names(tmp_path) == ["FT/ProQuestDocuments-1996-06-01第一頁.txt"]


def test_organize_twice_is_a_no_op(tmp_path):
    root = tmp_path / "FT"
    _touch(root / "ProQuestDocuments-1996-06-01第一頁.txt")
    organize([root], log=lambda m: None)
    assert organize([root], log=lambda m: None) == (0, 0)
