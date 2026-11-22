"""Parse publication dates. Copied from news-to-db so this repo stands alone."""
from __future__ import annotations

import re
from datetime import date, datetime

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_TEXT_DATE_RE = re.compile(r"^([A-Za-z]{3,9})\.?(\d{1,2}),?(\d{4})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def to_date(value) -> date | None:
    """Accept a date, datetime (Mongo), ISO text (new SQLite) or "Aug 11, 2026"
    (older SQLite files that kept the raw ProQuest text). Spaces inside the
    text ("Aug 11 , 2026") are ignored. Returns None for partial dates."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = re.sub(r"\s+", "", str(value))
    try:
        m = _ISO_DATE_RE.match(text)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = _TEXT_DATE_RE.match(text)
        if m:
            month = _MONTHS.get(m.group(1)[:3].lower())
            return date(int(m.group(3)), month, int(m.group(2))) if month else None
    except ValueError:
        return None
    return None
