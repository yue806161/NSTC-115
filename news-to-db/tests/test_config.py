"""config.yaml loading, and the commands picking their defaults from it."""
import sqlite3
from datetime import date
from pathlib import Path

import pytest
import yaml

import main
from conftest import article
from newsdb.config import DEFAULTS, load_config

REPO_CONFIG = Path(__file__).resolve().parents[1] / "config.yaml"


def write_config(path: Path, data: dict) -> Path:
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

def test_shipped_config_matches_built_in_defaults():
    # The repo's config.yaml is valid and documents the same values the code
    # falls back to; change both together.
    with open(REPO_CONFIG, encoding="utf-8") as f:
        assert yaml.safe_load(f) == DEFAULTS
    cfg = load_config(REPO_CONFIG)
    assert list(cfg.sources) == ["FT", "WSJ"]


def test_missing_default_file_uses_defaults(tmp_path):
    cfg = load_config()  # conftest points the default at tmp_path/config.yaml
    assert cfg["mongo"]["db"] == "115_Text_Project"
    assert cfg.file is None
    assert cfg.base_dir == tmp_path


def test_partial_file_is_merged_over_defaults(tmp_path):
    path = write_config(tmp_path / "c.yaml", {"mongo": {"db": "other"}, "import": {"db": "sqlite"}})
    cfg = load_config(path)
    assert cfg["mongo"]["db"] == "other"
    assert cfg["mongo"]["timeout_ms"] == 5000          # kept from the defaults
    assert cfg["import"] == {"db": "sqlite", "keep_empty": False, "fix_names": True}


def test_paths_resolve_against_the_config_folder(tmp_path, monkeypatch):
    folder = tmp_path / "settings"
    folder.mkdir()
    path = write_config(folder / "c.yaml", {"paths": {"data_dir": "../raw", "sqlite_path": "db/x.db"}})
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    cfg = load_config(path)

    assert cfg.data_dir.resolve() == (tmp_path / "raw").resolve()
    assert cfg.sqlite_path.resolve() == (folder / "db" / "x.db").resolve()


def test_paths_are_shown_relative_to_the_current_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = load_config()
    assert cfg.data_dir == Path("Data")
    assert cfg.source_dirs == [Path("Data/FT"), Path("Data/WSJ")]


def test_sources_are_replaced_not_merged(tmp_path):
    path = write_config(tmp_path / "c.yaml", {"sources": {"nyt": {"collection": "NYTimes", "title": "New York Times"}}})
    sources = load_config(path).sources
    assert list(sources) == ["NYT"]
    assert sources["NYT"].collection == "NYTimes"


@pytest.mark.parametrize(
    "data, message",
    [
        ({"sources": {}}, "sources"),
        ({"sources": {"FT": {"title": "x"}}}, "collection"),
        ({"import": {"db": "postgres"}}, "import.db"),
        ({"stats": {"db": "both"}}, "stats.db"),
    ],
)
def test_invalid_config(tmp_path, data, message):
    path = write_config(tmp_path / "c.yaml", data)
    with pytest.raises(ValueError, match=message):
        load_config(path)


def test_explicit_missing_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "nope.yaml")


def test_broken_yaml(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("paths: [unclosed", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML"):
        load_config(path)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

@pytest.fixture
def project(tmp_path, write_export, monkeypatch):
    """Exports kept under raw/ (not Data/); commands run from another folder."""
    write_export(
        tmp_path / "raw" / "FT" / "ProQuestDocuments-2000-01-05第一頁.txt",
        article("1", date(2000, 1, 5)),
        article("2", date(2000, 1, 5), full_text="無法使用。"),
        article("3", date(2000, 1, 5), full_text="Company Amount"),
    )
    write_export(
        tmp_path / "raw" / "NYT" / "ProQuestDocuments-2000-01-06第一頁.txt",
        article("n1", date(2000, 1, 6), publication="The New York Times"),
    )
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    monkeypatch.chdir(run_dir)
    return tmp_path


def ids(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as conn:
        return {row[0] for row in conn.execute("SELECT proquest_id FROM news")}


def test_import_uses_config_paths_and_defaults(project):
    cfg = write_config(project / "c.yaml", {
        "paths": {"data_dir": "raw", "sqlite_path": "out/news.db"},
        "import": {"db": "sqlite"},
    })
    assert main.main(["--config", str(cfg)]) == 0
    # Only the configured sources (FT, WSJ) are read; NYT is not one of them.
    assert ids(project / "out" / "news.db") == {"1", "3"}


def test_config_can_add_a_source(project, capsys):
    cfg = write_config(project / "c.yaml", {
        "paths": {"data_dir": "raw", "sqlite_path": "out/news.db"},
        "sources": {
            "FT": {"collection": "FinancialTimes", "title": "Financial Times"},
            "NYT": {"collection": "NYTimes", "title": "New York Times"},
        },
        "import": {"db": "sqlite"},
    })
    assert main.main(["--config", str(cfg)]) == 0
    assert ids(project / "out" / "news.db") == {"1", "3", "n1"}

    capsys.readouterr()
    assert main.main(["stats", "--config", str(cfg), "--db", "sqlite"]) == 0
    sources = [line.split()[0] for line in capsys.readouterr().out.splitlines()[2:] if line.strip()]
    assert sources[:3] == ["來源", "FT", "NYT"]


def test_command_line_wins_over_config(project):
    cfg = write_config(project / "c.yaml", {
        "paths": {"data_dir": "raw", "sqlite_path": "out/news.db"},
        "import": {"db": "sqlite", "keep_empty": True},
    })
    main.main(["--config", str(cfg), "--no-keep-empty", "--sqlite-path", "cli.db"])
    assert ids(Path("cli.db")) == {"1", "3"}
    assert not (project / "out" / "news.db").exists()

    main.main(["--config", str(cfg)])
    assert ids(project / "out" / "news.db") == {"1", "2", "3"}


def test_configured_placeholders_reach_every_command(project, capsys):
    cfg = write_config(project / "c.yaml", {
        "paths": {"data_dir": "raw", "sqlite_path": "out/news.db"},
        "empty_full_text": {"placeholders": ["無法使用", "Company Amount"]},
        "import": {"db": "sqlite", "keep_empty": True},
        "clean_empty": {"db": "sqlite"},
    })
    main.main(["--config", str(cfg)])
    capsys.readouterr()

    main.main(["stats", "--config", str(cfg)])
    ft_row = next(line.split() for line in capsys.readouterr().out.splitlines() if line.startswith("FT"))
    assert ft_row[5] == "3" and ft_row[8] == "2"   # 文章數, 空內文

    assert main.main(["clean-empty", "--config", str(cfg)]) == 0
    assert ids(project / "out" / "news.db") == {"1"}


def test_bad_config_is_reported(project, capsys):
    assert main.main(["stats", "--config", str(project / "nope.yaml")]) == 2
    assert "找不到設定檔" in capsys.readouterr().err
