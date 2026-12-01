"""Housekeeping for the raw ProQuest export files under Data/FT and Data/WSJ.

- fix_names: rename exports to the standard name
  "ProQuestDocuments-YYYY-MM-DD第N頁.txt", repairing slips made when they were
  saved ("--" for "-", a "." before 第N頁, "x.第一頁txt", "x.txt.txt", ".TXT").
- organize: move every export into <source>/<YYYY>/<MM>/ by its date.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

# Source folder name -> MongoDB collection. A file's source is the closest
# parent folder of that name, e.g. Data/FT/1996/06/x.txt -> FinancialTimes.
# The run-time mapping comes from config.yaml (sources); this is the fallback.
SOURCE_COLLECTIONS = {"FT": "FinancialTimes", "WSJ": "WSJ"}

_FILE_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

# The name every export should have; the most common one in Data/.
STANDARD_NAME = "ProQuestDocuments-{date:%Y-%m-%d}{page}.txt"
# Loose match of an export name (after the extension is stripped): any run
# of "-", "_", ".", spaces between the parts, 頁 or 页, optional page.
_EXPORT_NAME_RE = re.compile(
    r"^proquest\s*documents?[\s._-]*"
    r"(\d{4})[\s._-]+(\d{1,2})[\s._-]+(\d{1,2})[\s._-]*"
    r"(第\s*[一二三四五六七八九十\d]+\s*[頁页])?[\s._-]*$",
    re.IGNORECASE,
)

Log = Callable[[str], None]


def source_of(path: Path, sources: Iterable[str] = SOURCE_COLLECTIONS) -> str | None:
    """Return the source folder name ("FT" / "WSJ") a file lives under."""
    names = {name.upper() for name in sources}
    for part in reversed(path.parts[:-1]):
        if part.upper() in names:
            return part.upper()
    return None


def source_collection(path: Path, sources: dict[str, str] = SOURCE_COLLECTIONS) -> str | None:
    """MongoDB collection for a file, from a {folder name: collection} map."""
    by_name = {name.upper(): collection for name, collection in sources.items()}
    source = source_of(path, by_name)
    return by_name[source] if source else None


def looks_like_txt(path: Path) -> bool:
    """True for any file whose name ends in "txt", with or without the dot."""
    return path.is_file() and path.name.lower().endswith("txt")


def normalized_txt_name(name: str) -> str:
    """Return `name` with its (possibly mangled) txt extension made ".txt".

    "a.第一頁txt" -> "a.第一頁.txt", "a.txt.txt" -> "a.txt",
    "a第一頁txt.txt" -> "a第一頁.txt", "a.TXT" -> "a.txt".
    """
    stem = name
    while stem.lower().endswith(".txt"):
        stem = stem[:-4]
    if stem.lower().endswith("txt"):
        stem = stem[:-3]
    return stem.rstrip(". ") + ".txt"


def standard_name(name: str) -> str:
    """Return the standard file name for an export.

    "ProQuestDocuments--2000-01-01.第一頁.txt.txt" -> "ProQuestDocuments-2000-01-01第一頁.txt".
    Names that do not look like "ProQuestDocuments-<date><page>" (e.g.
    "x_sample.txt") only get their extension repaired.
    """
    fixed = normalized_txt_name(name)
    match = _EXPORT_NAME_RE.match(fixed[: -len(".txt")])
    if not match:
        return fixed
    year, month, day, page = match.groups()
    try:
        when = date(int(year), int(month), int(day))
    except ValueError:
        return fixed
    page = re.sub(r"\s+", "", page or "").replace("页", "頁")
    return STANDARD_NAME.format(date=when, page=page)


def iter_txt_files(roots: Iterable[Path]) -> list[Path]:
    """Every file ending in "txt" (any spelling) under the given folders."""
    files: list[Path] = []
    for root in roots:
        if root.is_dir():
            files.extend(p for p in root.rglob("*") if looks_like_txt(p))
        elif looks_like_txt(root):
            files.append(root)
    return sorted(files)


def fix_names(roots: Iterable[Path], dry_run: bool = False, log: Log = print) -> list[Path]:
    """Rename exports under `roots` to their standard_name().

    Returns the resulting paths of the files that were (or, with dry_run,
    would be) renamed. A rename that would overwrite an existing file is
    skipped with a warning.
    """
    renamed: list[Path] = []
    for path in iter_txt_files(roots):
        target = path.with_name(standard_name(path.name))
        # Compare names, not paths: Windows paths compare case-insensitively,
        # which would hide "x.TXT" -> "x.txt".
        if target.name == path.name:
            continue
        if target.exists() and not path.samefile(target):
            log(f"warning: not renaming {path}: {target.name} already exists")
            continue
        log(f"{'would rename' if dry_run else 'renamed'}: {path} -> {target.name}")
        if not dry_run:
            path.rename(target)
        renamed.append(target)
    return renamed


def date_from_name(path: Path) -> date | None:
    """The export date written in the file name, e.g. ...-1996-05-31第一頁.txt.

    Read from the standard name, so slips such as "1996--05-31" still count.
    """
    match = _FILE_DATE_RE.search(standard_name(path.name))
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _date_from_content(path: Path) -> date | None:
    """Most common publication month among the file's records (day 1)."""
    from newsdb.parser import parse_file  # local import: parser is heavier

    months = Counter(
        (d.year, d.month) for r in parse_file(path) if (d := r.get("publication_date"))
    )
    if not months:
        return None
    (year, month), _ = months.most_common(1)[0]
    return date(year, month, 1)


def organize(roots: Iterable[Path], dry_run: bool = False, log: Log = print) -> tuple[int, int]:
    """Move each export under a source root into <root>/<YYYY>/<MM>/.

    The date comes from the file name; when the name has none, from the
    most common publication month of the records inside. Returns
    (moved, skipped). Folders left empty by the moves are removed.
    """
    moved = skipped = 0
    for root in roots:
        if not root.is_dir():
            log(f"warning: {root} is not a folder, skipping")
            continue
        for path in iter_txt_files([root]):
            file_date = date_from_name(path) or _date_from_content(path)
            if file_date is None:
                log(f"warning: no date in the name or content of {path}, left in place")
                skipped += 1
                continue
            target = root / f"{file_date.year:04d}" / f"{file_date.month:02d}" / path.name
            if target == path:
                continue
            if target.exists():
                log(f"warning: not moving {path}: {target} already exists")
                skipped += 1
                continue
            if not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                path.rename(target)
            moved += 1
        if not dry_run:
            _remove_empty_dirs(root)
    return moved, skipped


def _remove_empty_dirs(root: Path) -> None:
    for folder in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
