"""Load ProQuest news exports (Data/FT, Data/WSJ) into MongoDB and/or SQLite,
and keep the raw files and the databases tidy.

Commands (the command name may be left out for import):
    python main.py [import] [paths ...]   parse and upsert into the database
    python main.py fix-names [paths ...]  rename exports to ProQuestDocuments-YYYY-MM-DD第N頁.txt
    python main.py organize [paths ...]   move exports into <source>/<YYYY>/<MM>/
    python main.py clean-empty            delete articles with no body ("無法使用。")
    python main.py stats                  counts / sizes per source, by year or month

Defaults (folders, databases, sources) come from config.yaml next to this
file; options given on the command line win. Full guide: COMMANDS.md.

Examples:
    python main.py                                  # import Data/FT and Data/WSJ
    python main.py Data/FT --db sqlite
    python main.py organize --dry-run
    python main.py clean-empty --db both
    python main.py stats --year 2000 --by month
    python main.py stats --config other.yaml
"""
from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

from newsdb.config import Config, load_config
from newsdb.files import (
    fix_names,
    iter_txt_files,
    looks_like_txt,
    organize,
    source_collection,
    standard_name,
)
from newsdb.parser import is_empty_full_text, parse_file

COMMANDS = ("import", "fix-names", "organize", "clean-empty", "stats")


def warn(message: str) -> None:
    print(message, file=sys.stderr)


def log(message: str) -> None:
    (warn if message.startswith("warning") else print)(message)


def _pick(cli_value, config_value):
    """A command-line value wins over the config file."""
    return config_value if cli_value is None else cli_value


def open_mongo(args: argparse.Namespace, cfg: Config):
    from newsdb.db.mongo_db import MongoNewsDB

    return MongoNewsDB(
        uri=_pick(args.mongo_uri, cfg["mongo"]["uri"]),
        db_name=_pick(args.mongo_db, cfg["mongo"]["db"]),
        server_selection_timeout_ms=cfg["mongo"]["timeout_ms"],
        placeholders=cfg.placeholders,
    )


def sqlite_path(args: argparse.Namespace, cfg: Config) -> Path:
    return Path(args.sqlite_path) if args.sqlite_path else cfg.sqlite_path


def default_paths(paths: list[str], cfg: Config) -> list[Path]:
    """Paths from the command line, else every configured source folder."""
    return [Path(p) for p in paths] if paths else cfg.source_dirs


# --------------------------------------------------------------------------
# import
# --------------------------------------------------------------------------

def collect_txt_files(inputs: list[str | Path]) -> list[Path]:
    """Resolve each input (file, directory or wildcard) to export files.

    Files whose name or extension is mangled ("x.第一頁txt") are included;
    the caller renames them before parsing.
    """
    files: list[Path] = []
    for raw in inputs:
        raw = str(raw)
        # Expand wildcards ourselves: PowerShell/cmd don't glob for programs.
        if any(ch in raw for ch in "*?["):
            matches = sorted(Path(m) for m in glob.glob(raw, recursive=True))
            if not matches:
                warn(f"warning: no files match {raw}, skipping")
            files.extend(m for m in matches if m.is_file())
            continue
        path = Path(raw)
        if path.is_dir():
            files.extend(iter_txt_files([path]))
        elif path.is_file():
            files.append(path)
        else:
            warn(f"warning: {path} not found, skipping")
    # A file can be reached through two inputs (Data/FT and Data/FT/1996).
    return sorted(dict.fromkeys(files))


def fix_collected(files: list[Path]) -> list[Path]:
    """Give each file its standard name in place and return the new paths."""
    fixed: list[Path] = []
    for path in files:
        if looks_like_txt(path) and standard_name(path.name) != path.name:
            renamed = fix_names([path], log=log)
            fixed.append(renamed[0] if renamed else path)
        else:
            fixed.append(path)
    return fixed


def cmd_import(args: argparse.Namespace, cfg: Config) -> int:
    db_choice = _pick(args.db, cfg["import"]["db"])
    keep_empty = _pick(args.keep_empty, cfg["import"]["keep_empty"])
    collections = {name: s.collection for name, s in cfg.sources.items()}

    txt_files = collect_txt_files(default_paths(args.inputs, cfg))
    if _pick(args.fix_names, cfg["import"]["fix_names"]):
        txt_files = fix_collected(txt_files)
    if not txt_files:
        warn("No .txt files found to parse.")
        return 1
    print(f"Found {len(txt_files)} .txt file(s)")

    records: list[dict] = []
    by_collection: dict[str, list[dict]] = {}
    unknown_source: list[Path] = []
    skipped_empty = 0
    for path in txt_files:
        try:
            file_records = parse_file(path)
        except Exception as exc:  # noqa: BLE001 - keep ingesting the rest of the files
            warn(f"warning: failed to parse {path}: {exc}")
            continue
        if not keep_empty:
            kept = [r for r in file_records if not is_empty_full_text(r.get("full_text"), cfg.placeholders)]
            skipped_empty += len(file_records) - len(kept)
            file_records = kept
        print(f"  {path}: {len(file_records)} records")
        records.extend(file_records)
        collection = source_collection(path, collections)
        if collection:
            by_collection.setdefault(collection, []).extend(file_records)
        else:
            unknown_source.append(path)

    unique_ids = {r["proquest_id"] for r in records if r.get("proquest_id")}
    print(
        f"Parsed {len(records)} records total, "
        f"{len(unique_ids)} unique by proquest_id "
        f"({len(records) - len(unique_ids)} duplicate)"
    )
    if skipped_empty:
        print(f"Skipped {skipped_empty} records with no full text (無法使用。/ blank)")

    bad_dates = sorted(
        {r["publication_date_raw"] for r in records
         if r.get("publication_date_raw") and not r.get("publication_date")}
    )
    if bad_dates:
        warn(
            f"warning: {len(bad_dates)} publication date format(s) could not be parsed "
            f"(raw text kept, date left empty): {bad_dates[:5]}"
        )

    failed = False

    if db_choice in ("mongo", "both"):
        with open_mongo(args, cfg) as mdb:
            if not mdb.ping():
                warn(f"MongoDB: could not reach {mdb.uri}, nothing written")
                failed = True
            else:
                for collection, coll_records in sorted(by_collection.items()):
                    written = mdb.upsert_records(coll_records, collection)
                    total = mdb.count(collection)
                    print(
                        f"MongoDB {mdb.db.name}.{collection}: wrote {written} records "
                        f"(collection now has {total} documents)"
                    )
                for path in unknown_source:
                    warn(
                        f"warning: {path} is not under a source folder "
                        f"({', '.join(cfg.sources)}), not written to MongoDB"
                    )
                    failed = True

    if db_choice in ("sqlite", "both"):
        from newsdb.db.sqlite_db import SQLiteNewsDB

        path = sqlite_path(args, cfg)
        with SQLiteNewsDB(path, placeholders=cfg.placeholders) as db:
            written = db.upsert_records(records)
            total = db.count()
        print(f"SQLite: upserted {written} records into {path} (table now has {total} rows)")

    return 1 if failed else 0


# --------------------------------------------------------------------------
# fix-names / organize
# --------------------------------------------------------------------------

def cmd_fix_names(args: argparse.Namespace, cfg: Config) -> int:
    renamed = fix_names(default_paths(args.paths, cfg), dry_run=args.dry_run, log=log)
    verb = "would rename" if args.dry_run else "renamed"
    print(f"{verb} {len(renamed)} file(s)")
    return 0


def cmd_organize(args: argparse.Namespace, cfg: Config) -> int:
    roots = default_paths(args.paths, cfg)
    # Names first, so every export is moved under its final name.
    renamed = fix_names(roots, dry_run=args.dry_run, log=log)
    moved, skipped = organize(roots, dry_run=args.dry_run, log=log)
    verb = "would " if args.dry_run else ""
    print(
        f"{verb}rename {len(renamed)} file(s), "
        f"{verb}move {moved} file(s) into <source>/<YYYY>/<MM>/"
        + (f", {skipped} left in place" if skipped else "")
    )
    return 1 if skipped else 0


# --------------------------------------------------------------------------
# clean-empty
# --------------------------------------------------------------------------

def cmd_clean_empty(args: argparse.Namespace, cfg: Config) -> int:
    db_choice = _pick(args.db, cfg["clean_empty"]["db"])
    failed = False
    verb = "would delete" if args.dry_run else "deleted"

    if db_choice in ("mongo", "both"):
        with open_mongo(args, cfg) as mdb:
            if not mdb.ping():
                warn(f"MongoDB: could not reach {mdb.uri}, nothing deleted")
                failed = True
            else:
                for source in cfg.sources.values():
                    collection = source.collection
                    n = mdb.count_empty(collection) if args.dry_run else mdb.delete_empty(collection)
                    print(
                        f"MongoDB {mdb.db.name}.{collection}: {verb} {n} empty article(s) "
                        f"({mdb.count(collection)} documents now)"
                    )

    if db_choice in ("sqlite", "both"):
        from newsdb.db.sqlite_db import SQLiteNewsDB

        path = sqlite_path(args, cfg)
        if not path.exists():
            warn(f"SQLite: {path} not found")
            return 1
        with SQLiteNewsDB(path, placeholders=cfg.placeholders) as db:
            n = db.count_empty() if args.dry_run else db.delete_empty()
            print(f"SQLite {path}: {verb} {n} empty article(s) ({db.count()} rows now)")

    return 1 if failed else 0


# --------------------------------------------------------------------------
# stats
# --------------------------------------------------------------------------

def cmd_stats(args: argparse.Namespace, cfg: Config) -> int:
    from newsdb import stats

    try:
        date_range = stats.build_range(args.year, args.month, args.date_from, args.date_to)
    except ValueError as exc:
        warn(f"error: {exc}")
        return 2

    db_choice = _pick(args.db, cfg["stats"]["db"])
    if db_choice == "files":
        data_dir = Path(args.data_dir) if args.data_dir else cfg.data_dir
        report = stats.from_files(data_dir, date_range, args.by, list(cfg.sources), cfg.placeholders)
    elif db_choice == "sqlite":
        titles = {name: s.title for name, s in cfg.sources.items()}
        try:
            report = stats.from_sqlite(sqlite_path(args, cfg), date_range, args.by, titles, cfg.placeholders)
        except FileNotFoundError as exc:
            warn(f"error: {exc}")
            return 1
    else:
        collections = {name: s.collection for name, s in cfg.sources.items()}
        with open_mongo(args, cfg) as mdb:
            if not mdb.ping():
                warn(f"MongoDB: could not reach {mdb.uri}")
                return 1
            report = stats.from_mongo(mdb, date_range, args.by, collections)
    print(stats.render(report))
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _add_config_option(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", default=None, help="settings file (default: config.yaml next to main.py)")


def _add_db_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--sqlite-path", default=None, help="SQLite file (default: paths.sqlite_path)")
    p.add_argument("--mongo-uri", default=None, help="MongoDB URI (default: mongo.uri, $MONGODB_URI, localhost)")
    p.add_argument("--mongo-db", default=None, help="MongoDB database (default: mongo.db)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", metavar="command")

    p = sub.add_parser("import", help="parse exports and upsert them into the database (default)")
    p.add_argument("inputs", nargs="*", help="export file(s), folders or wildcards (default: every source folder)")
    p.add_argument("--db", choices=["mongo", "sqlite", "both"], default=None, help="target database (default: import.db)")
    _add_db_options(p)
    p.add_argument("--keep-empty", action=argparse.BooleanOptionalAction, default=None,
                   help="also import articles with no full text (default: import.keep_empty)")
    p.add_argument("--fix-names", action=argparse.BooleanOptionalAction, default=None,
                   help="rename files to the standard name first (default: import.fix_names)")
    _add_config_option(p)
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("fix-names",
                       help="rename exports to ProQuestDocuments-YYYY-MM-DD第N頁.txt (fixes --, .txt.txt, ...)")
    p.add_argument("paths", nargs="*", help="folders or files (default: every source folder)")
    p.add_argument("--dry-run", action="store_true", help="only list what would be renamed")
    _add_config_option(p)
    p.set_defaults(func=cmd_fix_names)

    p = sub.add_parser("organize", help="fix file names, then move exports into <source>/<YYYY>/<MM>/")
    p.add_argument("paths", nargs="*", help="source folders to organize (default: every source folder)")
    p.add_argument("--dry-run", action="store_true", help="only report what would change")
    _add_config_option(p)
    p.set_defaults(func=cmd_organize)

    p = sub.add_parser("clean-empty", help="delete articles whose full text is blank or 無法使用。")
    p.add_argument("--db", choices=["mongo", "sqlite", "both"], default=None,
                   help="database to clean (default: clean_empty.db)")
    _add_db_options(p)
    p.add_argument("--dry-run", action="store_true", help="only count, delete nothing")
    _add_config_option(p)
    p.set_defaults(func=cmd_clean_empty)

    p = sub.add_parser("stats", help="article counts, sizes and status per source")
    p.add_argument("--db", choices=["files", "sqlite", "mongo"], default=None,
                   help="what to measure: raw exports, SQLite or MongoDB (default: stats.db)")
    p.add_argument("--data-dir", default=None, help="folder holding the source folders (default: paths.data_dir)")
    _add_db_options(p)
    p.add_argument("--year", type=int, help="only this year, e.g. 2000")
    p.add_argument("--month", type=int, choices=range(1, 13), metavar="1-12", help="only this month (with --year)")
    p.add_argument("--from", dest="date_from", metavar="YYYY[-MM[-DD]]", help="from this date (inclusive)")
    p.add_argument("--to", dest="date_to", metavar="YYYY[-MM[-DD]]", help="to this date (inclusive)")
    p.add_argument("--by", choices=["year", "month"], help="one row per year or per month")
    _add_config_option(p)
    p.set_defaults(func=cmd_stats)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # Keep the original interface: no command name means import.
    if not argv or (argv[0] not in COMMANDS and argv[0] not in ("-h", "--help")):
        argv.insert(0, "import")
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
    except (OSError, ValueError) as exc:
        warn(f"error: {exc}")
        return 2
    return args.func(args, cfg)


if __name__ == "__main__":
    raise SystemExit(main())
