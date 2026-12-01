"""Command-level tests: run main.main() against temporary folders and SQLite."""
import sqlite3
from datetime import date

import pytest

import main
from conftest import article

FT_FILE = "ProQuestDocuments--2000-01-05.第一頁.txt.txt"


@pytest.fixture
def project(tmp_path, write_export, monkeypatch):
    """A Data/ folder like the real one, with the cwd set to its parent."""
    monkeypatch.chdir(tmp_path)
    write_export(
        tmp_path / "Data" / "FT" / "2000" / FT_FILE,
        article("1", date(2000, 1, 5), full_text="Real body."),
        article("2", date(2000, 1, 5), full_text="無法使用。"),
        article("3", date(2000, 2, 1), full_text="Another body."),
    )
    write_export(
        tmp_path / "Data" / "WSJ" / "2003" / "ProQuestDocuments-2003-01-02第一頁.txt",
        article("w1", date(2003, 1, 2), full_text="Body.", publication="Wall Street Journal, Eastern edition"),
        article("w2", date(2003, 1, 2), full_text="  ", publication="Wall Street Journal, Eastern edition"),
    )
    return tmp_path


def rows(db_path):
    with sqlite3.connect(db_path) as conn:
        return dict(conn.execute("SELECT proquest_id, full_text FROM news"))


# --------------------------------------------------------------------------
# import
# --------------------------------------------------------------------------

def test_import_is_the_default_command(project):
    assert main.main(["Data", "--db", "sqlite", "--sqlite-path", "out.db"]) == 0
    assert set(rows("out.db")) == {"1", "3", "w1"}


def test_import_skips_empty_and_renames_first(project, capsys):
    assert main.main(["import", "--db", "sqlite", "--sqlite-path", "out.db"]) == 0
    out = capsys.readouterr().out
    assert "Skipped 2 records with no full text" in out
    assert (project / "Data" / "FT" / "2000" / "ProQuestDocuments-2000-01-05第一頁.txt").exists()
    assert not (project / "Data" / "FT" / "2000" / FT_FILE).exists()


def test_import_keep_empty(project):
    main.main(["--db", "sqlite", "--sqlite-path", "out.db", "--keep-empty"])
    assert set(rows("out.db")) == {"1", "2", "3", "w1", "w2"}


def test_import_no_fix_names_still_reads_mangled_files(project):
    main.main(["--db", "sqlite", "--sqlite-path", "out.db", "--no-fix-names"])
    # ".txt.txt" still ends in .txt, so it is parsed but keeps its name.
    assert (project / "Data" / "FT" / "2000" / FT_FILE).exists()
    assert "1" in rows("out.db")


def test_import_twice_does_not_duplicate(project):
    main.main(["--db", "sqlite", "--sqlite-path", "out.db"])
    main.main(["--db", "sqlite", "--sqlite-path", "out.db"])
    assert len(rows("out.db")) == 3


def test_import_reports_missing_inputs(project, capsys):
    assert main.main(["Data/nothing", "--db", "sqlite", "--sqlite-path", "out.db"]) == 1
    assert "No .txt files found" in capsys.readouterr().err


# --------------------------------------------------------------------------
# fix-names / organize
# --------------------------------------------------------------------------

def test_fix_names_command(project, capsys):
    assert main.main(["fix-names", "--dry-run"]) == 0
    assert "would rename 1 file(s)" in capsys.readouterr().out
    assert (project / "Data" / "FT" / "2000" / FT_FILE).exists()

    assert main.main(["fix-names"]) == 0
    assert (project / "Data" / "FT" / "2000" / "ProQuestDocuments-2000-01-05第一頁.txt").exists()


def test_organize_command(project):
    assert main.main(["organize"]) == 0
    files = sorted(p.relative_to(project).as_posix() for p in (project / "Data").rglob("*") if p.is_file())
    assert files == [
        "Data/FT/2000/01/ProQuestDocuments-2000-01-05第一頁.txt",
        "Data/WSJ/2003/01/ProQuestDocuments-2003-01-02第一頁.txt",
    ]
    # Import still finds everything in the nested folders.
    main.main(["--db", "sqlite", "--sqlite-path", "out.db"])
    assert set(rows("out.db")) == {"1", "3", "w1"}


# --------------------------------------------------------------------------
# clean-empty
# --------------------------------------------------------------------------

def test_clean_empty_sqlite(project, capsys):
    main.main(["--db", "sqlite", "--sqlite-path", "out.db", "--keep-empty"])
    capsys.readouterr()

    assert main.main(["clean-empty", "--db", "sqlite", "--sqlite-path", "out.db", "--dry-run"]) == 0
    assert "would delete 2 empty article(s)" in capsys.readouterr().out
    assert len(rows("out.db")) == 5

    assert main.main(["clean-empty", "--db", "sqlite", "--sqlite-path", "out.db"]) == 0
    assert "deleted 2 empty article(s) (3 rows now)" in capsys.readouterr().out
    assert set(rows("out.db")) == {"1", "3", "w1"}


def test_clean_empty_missing_sqlite(project):
    assert main.main(["clean-empty", "--db", "sqlite", "--sqlite-path", "nope.db"]) == 1
    assert not (project / "nope.db").exists()


# --------------------------------------------------------------------------
# stats
# --------------------------------------------------------------------------

def test_stats_files(project, capsys):
    assert main.main(["stats", "--year", "2000", "--month", "1"]) == 0
    out = capsys.readouterr().out
    assert "2000-01-01 ~ 2000-01-31" in out
    ft_row = next(line.split() for line in out.splitlines() if line.startswith("FT"))
    # 來源 期間 檔案數 檔案容量(2 cells) 文章數 不重複 重複 空內文 有內文 ...
    assert ft_row[5:10] == ["2", "2", "0", "1", "1"]


def test_stats_sqlite_matches_files(project, capsys):
    main.main(["--db", "sqlite", "--sqlite-path", "out.db", "--keep-empty"])
    capsys.readouterr()
    assert main.main(["stats", "--db", "sqlite", "--sqlite-path", "out.db", "--by", "year"]) == 0
    out = capsys.readouterr().out
    table = {tuple(line.split()[:2]): line.split() for line in out.splitlines() if line[:2] in ("FT", "WS", "合計")}
    # 來源 期間 文章數 空內文 有內文 ...
    assert table[("FT", "2000")][2:5] == ["3", "1", "2"]
    assert table[("WSJ", "2003")][2:5] == ["2", "1", "1"]


@pytest.mark.parametrize("argv", [["stats", "--month", "3"], ["stats", "--year", "2000", "--from", "2000"]])
def test_stats_rejects_bad_ranges(project, argv, capsys):
    assert main.main(argv) == 2
    assert "error" in capsys.readouterr().err


def test_stats_missing_sqlite(project):
    assert main.main(["stats", "--db", "sqlite", "--sqlite-path", "nope.db"]) == 1
