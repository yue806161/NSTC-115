"""Load config.yaml and the command-line options shared by every stage."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import yaml

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config.yaml"


class Config(dict):
    """The parsed YAML, plus `path()` to resolve paths relative to the file."""

    def __init__(self, data: dict, base_dir: Path):
        super().__init__(data)
        self.base_dir = base_dir

    def path(self, value: str | None) -> Path | None:
        if value is None:
            return None
        p = Path(value)
        return p if p.is_absolute() else (self.base_dir / p).resolve()


def load_config(path: str | Path | None = None) -> Config:
    path = Path(path or DEFAULT_CONFIG).resolve()
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return Config(data, path.parent)


def base_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--config", default=None, help="Path to config.yaml")
    parser.add_argument("--limit", type=int, default=None, help="Process at most N articles")
    parser.add_argument(
        "--source", choices=["FT", "WSJ", "all"], default="all", help="Newspaper to process"
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Reprocess articles that already have results (default: skip them)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Required to write results to MongoDB; without it a mongo output is a dry run",
    )
    return parser


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
