"""Counts, sizes and data-quality figures for FT and WSJ, by year or month.

Three places can be measured:
  - files:  the raw exports under Data/FT and Data/WSJ (parses them)
  - sqlite: the `news` table of a SQLite database
  - mongo:  the FinancialTimes and WSJ collections
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Iterable

from newsdb.files import SOURCE_COLLECTIONS, date_from_name, iter_txt_files, standard_name
from newsdb.parser import DEFAULT_PLACEHOLDERS, empty_text_pattern, is_empty_full_text, parse_file

# Fallback for SQLite: source -> text identifying it in publication_title.
DEFAULT_TITLES = {"FT": "Financial Times", "WSJ": "Wall Street Journal"}
OTHER = "其他"

ALL = "全部"


# --------------------------------------------------------------------------
# Date range
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class DateRange:
    """Half-open [start, end); either side may be open (None)."""

    start: date | None = None
    end: date | None = None

    def __contains__(self, day: date | None) -> bool:
        if day is None:
            return self.start is None and self.end is None
        return (self.start is None or day >= self.start) and (self.end is None or day < self.end)

    @property
    def is_open(self) -> bool:
        return self.start is None and self.end is None

    def describe(self) -> str:
        if self.is_open:
            return "全部日期"
        start = self.start.isoformat() if self.start else "最早"
        end = (date.fromordinal(self.end.toordinal() - 1)).isoformat() if self.end else "最新"
        return f"{start} ~ {end}"


_PERIOD_RE = re.compile(r"^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?$")


def _next_month(year: int, month: int) -> date:
    return date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)


def _period_bounds(text: str) -> tuple[date, date]:
    """"1996" / "1996-06" / "1996-06-15" -> [first day, day after last day)."""
    match = _PERIOD_RE.match(text.strip())
    if not match:
        raise ValueError(f"日期格式要是 YYYY、YYYY-MM 或 YYYY-MM-DD：{text!r}")
    year, month, day = (int(g) if g else None for g in match.groups())
    if month is None:
        return date(year, 1, 1), date(year + 1, 1, 1)
    if day is None:
        return date(year, month, 1), _next_month(year, month)
    start = date(year, month, day)
    return start, date.fromordinal(start.toordinal() + 1)


def build_range(year: int | None, month: int | None, start: str | None, end: str | None) -> DateRange:
    """Turn --year/--month or --from/--to into a DateRange (--to is inclusive)."""
    if month is not None and year is None:
        raise ValueError("--month 要搭配 --year 使用")
    if year is not None and (start or end):
        raise ValueError("--year/--month 和 --from/--to 只能擇一")
    if year is not None:
        return DateRange(*_period_bounds(f"{year}-{month}" if month else str(year)))
    return DateRange(
        _period_bounds(start)[0] if start else None,
        _period_bounds(end)[1] if end else None,
    )


def period_key(day: date | None, by: str | None) -> str:
    if by is None:
        return ALL
    if day is None:
        return "日期不明"
    return f"{day.year:04d}" if by == "year" else f"{day.year:04d}-{day.month:02d}"


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------

@dataclass
class Bucket:
    files: int | None = None          # raw export files (files mode only)
    file_bytes: int | None = None     # their size on disk
    records: int = 0
    unique: int | None = None         # distinct proquest_id (files mode only)
    empty: int = 0                    # no body ("無法使用。" / blank)
    text_bytes: int = 0               # UTF-8 size of the non-empty full_text
    first: date | None = None
    last: date | None = None
    _ids: set = field(default_factory=set, repr=False)

    def add_date(self, day: date | None) -> None:
        if day is None:
            return
        self.first = day if self.first is None or day < self.first else self.first
        self.last = day if self.last is None or day > self.last else self.last

    def merge(self, other: "Bucket") -> None:
        for name in ("files", "file_bytes", "unique"):
            mine, theirs = getattr(self, name), getattr(other, name)
            if theirs is not None:
                setattr(self, name, (mine or 0) + theirs)
        self.records += other.records
        self.empty += other.empty
        self.text_bytes += other.text_bytes
        self.add_date(other.first)
        self.add_date(other.last)


@dataclass
class Report:
    where: str
    date_range: DateRange
    sources: list[str] = field(default_factory=lambda: list(SOURCE_COLLECTIONS))  # display order
    # (source, period) -> Bucket; source is a configured name or "其他"
    buckets: dict[tuple[str, str], Bucket] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def bucket(self, source: str, period: str) -> Bucket:
        return self.buckets.setdefault((source, period), Bucket())


# --------------------------------------------------------------------------
# Collectors
# --------------------------------------------------------------------------

def from_files(
    data_dir: Path,
    date_range: DateRange,
    by: str | None,
    sources: Iterable[str] = SOURCE_COLLECTIONS,
    placeholders: tuple[str, ...] = DEFAULT_PLACEHOLDERS,
) -> Report:
    """Parse the raw exports under data_dir/<source>/. Files are picked by the
    date in their name; records are then counted by their own publication date."""
    names = [name.upper() for name in sources]
    report = Report(f"原始檔 {data_dir}", date_range, names)
    misnamed = undated = failed = undated_records = 0
    for source in names:
        for path in iter_txt_files([data_dir / source]):
            if standard_name(path.name) != path.name:
                misnamed += 1
            file_day = date_from_name(path)
            if file_day is None:
                undated += 1
            elif file_day not in date_range:
                continue
            fb = report.bucket(source, period_key(file_day, by))
            fb.files = (fb.files or 0) + 1
            fb.file_bytes = (fb.file_bytes or 0) + path.stat().st_size
            try:
                records = parse_file(path)
            except Exception as exc:  # noqa: BLE001 - report and keep going
                report.notes.append(f"無法解析 {path}: {exc}")
                failed += 1
                continue
            for record in records:
                day = record.get("publication_date")
                if day is None:
                    undated_records += 1
                if day not in date_range:
                    continue
                b = report.bucket(source, period_key(day, by))
                b.records += 1
                if record.get("proquest_id"):
                    b._ids.add(record["proquest_id"])
                b.add_date(day)
                text = record.get("full_text")
                if is_empty_full_text(text, placeholders):
                    b.empty += 1
                else:
                    b.text_bytes += len(text.encode("utf-8"))
    for b in report.buckets.values():
        b.unique = len(b._ids)
    if misnamed:
        report.notes.append(f"檔名不正規的檔案 {misnamed} 個（匯入、fix-names 或 organize 時會自動改名）")
    if undated:
        report.notes.append(f"檔名沒有日期的檔案 {undated} 個（一律納入，依內容日期計算筆數）")
    if undated_records:
        report.notes.append(f"出版日期無法解析的文章 {undated_records} 篇（指定日期範圍時不計入）")
    if failed:
        report.notes.append(f"解析失敗的檔案 {failed} 個")
    return report


def _compact(text: str | None) -> str:
    return re.sub(r"\s+", "", text or "").lower()


def _sqlite_source(title: str | None, titles: dict[str, str]) -> str:
    compact = _compact(title)
    for source, marker in titles.items():
        if _compact(marker) and _compact(marker) in compact:
            return source
    return OTHER


def from_sqlite(
    path: Path,
    date_range: DateRange,
    by: str | None,
    titles: dict[str, str] = DEFAULT_TITLES,
    placeholders: tuple[str, ...] = DEFAULT_PLACEHOLDERS,
) -> Report:
    """Read the `news` table. The source is told apart by publication_title
    (titles: source -> text it contains, spaces ignored)."""
    import sqlite3

    if not path.exists():
        raise FileNotFoundError(f"找不到 SQLite 檔案 {path}")
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    conn.create_function(
        "is_empty_text", 1, lambda text: is_empty_full_text(text, placeholders), deterministic=True
    )
    report = Report(f"SQLite {path}（檔案 {human_bytes(path.stat().st_size)}）", date_range, list(titles))
    where, params = [], []
    if date_range.start:
        where.append("publication_date >= ?")
        params.append(date_range.start.isoformat())
    if date_range.end:
        where.append("publication_date < ?")
        params.append(date_range.end.isoformat())
    sql = (
        "SELECT publication_title, publication_date, is_empty_text(full_text), "
        "COALESCE(length(CAST(full_text AS BLOB)), 0) FROM news"
        + (" WHERE " + " AND ".join(where) if where else "")
    )
    undated = 0
    try:
        for title, raw_day, empty, size in conn.execute(sql, params):
            try:
                day = date.fromisoformat(raw_day) if raw_day else None
            except ValueError:  # databases written before dates were parsed
                day = None
            if day is None:
                undated += 1
            b = report.bucket(_sqlite_source(title, titles), period_key(day, by))
            b.records += 1
            b.add_date(day)
            if empty:
                b.empty += 1
            else:
                b.text_bytes += size
    finally:
        conn.close()
    if undated:
        report.notes.append(f"publication_date 為空或不是 YYYY-MM-DD 的文章 {undated} 篇")
    return report


def from_mongo(
    mdb,
    date_range: DateRange,
    by: str | None,
    collections: dict[str, str] = SOURCE_COLLECTIONS,
) -> Report:
    """Aggregate each source's collection on the server (source -> collection).
    The empty-text rule is the one mdb was opened with."""
    report = Report(f"MongoDB {mdb.db.name}", date_range, list(collections))
    match: dict = {}
    if date_range.start or date_range.end:
        cond = {}
        if date_range.start:
            cond["$gte"] = datetime.combine(date_range.start, time.min, tzinfo=timezone.utc)
        if date_range.end:
            cond["$lt"] = datetime.combine(date_range.end, time.min, tzinfo=timezone.utc)
        match["publication_date"] = cond
    if by is None:
        group_id = ALL
    else:
        fmt = "%Y" if by == "year" else "%Y-%m"
        group_id = {
            "$cond": [
                {"$eq": [{"$type": "$publication_date"}, "date"]},
                {"$dateToString": {"format": fmt, "date": "$publication_date"}},
                "日期不明",
            ]
        }
    text = {"$ifNull": ["$full_text", ""]}
    # Same rule as MongoNewsDB.empty_filter.
    is_empty = {"$regexMatch": {"input": text, "regex": empty_text_pattern(mdb.placeholders), "options": "i"}}
    pipeline = [
        {"$match": match},
        {
            "$group": {
                "_id": group_id,
                "records": {"$sum": 1},
                "empty": {"$sum": {"$cond": [is_empty, 1, 0]}},
                "text_bytes": {"$sum": {"$cond": [is_empty, 0, {"$strLenBytes": text}]}},
                "first": {"$min": "$publication_date"},
                "last": {"$max": "$publication_date"},
            }
        },
    ]
    for source, collection in collections.items():
        for row in mdb.db[collection].aggregate(pipeline):
            b = report.bucket(source, row["_id"])
            b.records, b.empty, b.text_bytes = row["records"], row["empty"], row["text_bytes"]
            b.add_date(_as_date(row.get("first")))
            b.add_date(_as_date(row.get("last")))
        try:
            size = mdb.db.command("collStats", collection).get("storageSize")
            if size:
                report.notes.append(f"{collection} collection 佔用空間 {human_bytes(size)}（全部日期）")
        except Exception:  # noqa: BLE001 - collStats is optional (permissions / server version)
            pass
    return report


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def human_bytes(size: int | None) -> str:
    if size is None:
        return "-"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def _num(value: int | None) -> str:
    return "-" if value is None else f"{value:,}"


def render(report: Report) -> str:
    """Plain-text table: one block per source plus a 合計 block."""
    show_files = any(b.files is not None for b in report.buckets.values())
    show_unique = any(b.unique is not None for b in report.buckets.values())
    header = ["來源", "期間"]
    if show_files:
        header += ["檔案數", "檔案容量"]
    header += ["文章數"]
    if show_unique:
        header += ["不重複", "重複"]
    header += ["空內文", "有內文", "內文容量", "最早", "最晚"]

    def row(source: str, period: str, b: Bucket) -> list[str]:
        cells = [source, period]
        if show_files:
            cells += [_num(b.files), human_bytes(b.file_bytes)]
        cells += [_num(b.records)]
        if show_unique:
            cells += [_num(b.unique), _num(None if b.unique is None else b.records - b.unique)]
        cells += [
            _num(b.empty),
            _num(b.records - b.empty),
            human_bytes(b.text_bytes),
            b.first.isoformat() if b.first else "-",
            b.last.isoformat() if b.last else "-",
        ]
        return cells

    sources = [s for s in [*report.sources, OTHER] if any(k[0] == s for k in report.buckets)]
    rows: list[list[str]] = []
    total = Bucket()
    for source in sources:
        subtotal = Bucket()
        periods = sorted(p for s, p in report.buckets if s == source)
        for period in periods:
            b = report.buckets[(source, period)]
            subtotal.merge(b)
            rows.append(row(source, period, b))
        if len(periods) > 1:
            rows.append(row(source, "小計", subtotal))
        total.merge(subtotal)
    if len(sources) > 1:
        rows.append(row("合計", ALL, total))

    widths = [max(_width(r[i]) for r in [header, *rows]) for i in range(len(header))]
    lines = [f"{report.where}　日期：{report.date_range.describe()}", ""]
    for r in [header, *rows]:
        lines.append("  ".join(_pad(cell, w, i >= 2) for i, (cell, w) in enumerate(zip(r, widths))))
    if not rows:
        lines.append("（這個日期範圍沒有資料）")
    if report.notes:
        lines.append("")
        lines += [f"* {n}" for n in report.notes]
    return "\n".join(lines)


def _width(text: str) -> int:
    # CJK characters take two terminal columns.
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in text)


def _pad(text: str, width: int, right: bool) -> str:
    gap = " " * (width - _width(text))
    return gap + text if right else text + gap
