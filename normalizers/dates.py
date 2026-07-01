import re
from datetime import datetime
from typing import Optional


_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


def normalize_date(raw_date: Optional[str]) -> Optional[str]:
    """
    Normalize a date string into the ISO format YYYY-MM-DD.
    Returns None for values that cannot be parsed as dates.
    """
    if raw_date is None:
        return None

    text = str(raw_date).strip()
    if not text:
        return None

    patterns = [
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%m/%d/%Y",
        "%m-%d-%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
    ]

    for pattern in patterns:
        try:
            parsed = datetime.strptime(text, pattern)
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            continue

    month_name_match = re.match(r"^(?P<month>[A-Za-z]+)\s+(?P<day>\d{1,2}),\s*(?P<year>\d{4})$", text)
    if month_name_match:
        month = _MONTHS.get(month_name_match.group("month").lower())
        if month is not None:
            try:
                parsed = datetime(
                    int(month_name_match.group("year")),
                    month,
                    int(month_name_match.group("day")),
                )
                return parsed.strftime("%Y-%m-%d")
            except ValueError:
                return None

    day_month_match = re.match(r"^(?P<day>\d{1,2})\s+(?P<month>[A-Za-z]+)\s+(?P<year>\d{4})$", text)
    if day_month_match:
        month = _MONTHS.get(day_month_match.group("month").lower())
        if month is not None:
            try:
                parsed = datetime(
                    int(day_month_match.group("year")),
                    month,
                    int(day_month_match.group("day")),
                )
                return parsed.strftime("%Y-%m-%d")
            except ValueError:
                return None

    return None
