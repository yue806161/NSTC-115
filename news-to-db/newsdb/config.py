"""Load config.yaml: paths, sources, MongoDB and per-command defaults."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config.yaml"

# Used for any key the file leaves out.
DEFAULTS: dict = {
    "paths": {"data_dir": "Data", "sqlite_path": "Data/sqlite/news.db"},
    "sources": {
        "FT": {"collection": "FinancialTimes", "title": "Financial Times"},
        "WSJ": {"collection": "WSJ", "title": "Wall Street Journal"},
    },
    "mongo": {"uri": None, "db": "115_Text_Project", "timeout_ms": 5000},
    "empty_full_text": {"placeholders": ["無法使用", "无法使用", "Not available"]},
    "import": {"db": "mongo", "keep_empty": False, "fix_names": True},
    "clean_empty": {"db": "mongo"},
    "stats": {"db": "files"},
}

_DB_CHOICES = {
    "import": {"mongo", "sqlite", "both"},
    "clean_empty": {"mongo", "sqlite", "both"},
    "stats": {"files", "sqlite", "mongo"},
}


@dataclass(frozen=True)
class Source:
    name: str          # folder name, e.g. "FT"
    collection: str    # MongoDB collection
    title: str         # text identifying it in publication_title


class Config(dict):
    """The merged settings, with paths resolved against the file's folder."""

    def __init__(self, data: dict, base_dir: Path, path: Path | None = None):
        super().__init__(data)
        self.base_dir = base_dir
        self.file = path

    def path(self, value: str | Path) -> Path:
        """Resolve against the config file's folder; shown relative to the
        current folder when it lies inside it (shorter messages)."""
        p = Path(value)
        p = p if p.is_absolute() else (self.base_dir / p).resolve()
        try:
            return p.relative_to(Path.cwd().resolve())
        except ValueError:
            return p

    @property
    def data_dir(self) -> Path:
        return self.path(self["paths"]["data_dir"])

    @property
    def sqlite_path(self) -> Path:
        return self.path(self["paths"]["sqlite_path"])

    @property
    def sources(self) -> dict[str, Source]:
        return {
            name.upper(): Source(name.upper(), spec["collection"], spec.get("title") or name)
            for name, spec in self["sources"].items()
        }

    @property
    def source_dirs(self) -> list[Path]:
        return [self.data_dir / name for name in self.sources]

    @property
    def placeholders(self) -> tuple[str, ...]:
        return tuple(self["empty_full_text"]["placeholders"] or ())


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict) and key != "sources":
            out[key] = _merge(out[key], value)
        else:  # "sources" is replaced as a whole so a source can be removed
            out[key] = copy.deepcopy(value)
    return out


def _validate(data: dict, where: str) -> None:
    if not data["sources"]:
        raise ValueError(f"{where}: sources 不能是空的")
    for name, spec in data["sources"].items():
        if not isinstance(spec, dict) or not spec.get("collection"):
            raise ValueError(f"{where}: sources.{name} 要有 collection")
    for section, choices in _DB_CHOICES.items():
        if data[section]["db"] not in choices:
            raise ValueError(f"{where}: {section}.db 要是 {' / '.join(sorted(choices))} 其中之一")


def load_config(path: str | Path | None = None) -> Config:
    """Read `path` (default: config.yaml next to main.py) over DEFAULTS.

    A missing default file is fine (built-in defaults); a missing file
    given explicitly is an error.
    """
    file = Path(path).resolve() if path else DEFAULT_CONFIG
    if file.exists():
        with open(file, encoding="utf-8") as f:
            try:
                user = yaml.safe_load(f) or {}
            except yaml.YAMLError as exc:
                raise ValueError(f"{file}: YAML 格式錯誤：{exc}") from exc
        if not isinstance(user, dict):
            raise ValueError(f"{file}: 內容要是 YAML 對照表")
    elif path:
        raise FileNotFoundError(f"找不到設定檔 {file}")
    else:
        user = {}
    data = _merge(DEFAULTS, user)
    _validate(data, str(file))
    return Config(data, file.parent, file if file.exists() else None)
