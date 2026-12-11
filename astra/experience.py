"""Calendar-month work history shared by candidate previews and resume generation."""
from datetime import date
import re

_MONTHS = ("january", "february", "march", "april", "may", "june",
           "july", "august", "september", "october", "november", "december")
_NAMES = {name: i for i, name in enumerate(_MONTHS)}
_NAMES.update({name[:3]: i for i, name in enumerate(_MONTHS)}, sept=8)
_MONTH = "(?:" + "|".join(_NAMES) + ")"
_YEAR = r"(?:19|20)\d{2}"
_ISO = rf"{_YEAR}-\d{{2}}(?!\d)(?:-\d{{2}}(?!\d))?"
_US = r"\d{1,2}/\d{1,2}/\d{4}"
WHEN = rf"(?:{_ISO}|{_US}|(?:{_MONTH}[ .’'/-]*|\d{{1,2}}[/.-])(?:\d{{4}}|\d{{2}})|{_YEAR})"
CURRENT = r"present|current|now|till date|to date|ongoing"
_SEP = r"\s*(?:–|—|-|to|through|until)\s*"
PERIOD = re.compile(rf"\b{WHEN}(?:{_SEP}(?:{WHEN}|{CURRENT}))?\b", re.I)
RANGE = re.compile(rf"({WHEN}){_SEP}({WHEN}|{CURRENT})", re.I)


def _bounds(value, today):
    """Earliest and latest possible month. Only a bare year is imprecise."""
    if re.fullmatch(CURRENT, value, re.I):
        year, month = today.year, today.month
    elif re.fullmatch(_YEAR, value):
        first = int(value) * 12
        return first, first + 11
    elif re.fullmatch(_ISO, value):
        parsed = date.fromisoformat(value if len(value) == 10 else value + "-01")
        year, month = parsed.year, parsed.month
    elif re.fullmatch(_US, value):
        month, day, year = map(int, value.split("/"))
        date(year, month, day)  # Validate even though experience is counted in months.
    else:
        token, year_text = re.fullmatch(r"([a-z]+|\d{1,2})[ .’'/-]*(\d{4}|\d{2})", value, re.I).groups()
        month = int(token) if token.isdigit() else _NAMES[token.lower()] + 1
        year = int(year_text)
        if len(year_text) == 2:
            year += 1900 if year >= 69 else 2000
    start = date(year, month, 1)
    index = start.year * 12 + start.month - 1
    return index, index


def _covered(periods):
    """Count the union of inclusive intervals, including repeated and concurrent jobs."""
    count = 0
    last = -1
    for start, end in sorted(periods):
        count += max(0, end - max(start - 1, last))
        last = max(last, end)
    return count


def _duration(months):
    years, remainder = divmod(months, 12)
    return " and ".join(f"{n} {unit}" + ("s" if n != 1 else "")
                        for n, unit in ((years, "year"), (remainder, "month")) if n)


def total_experience(roles, as_of=None):
    """Return a career-wide duration, or None if a complete timeline is unavailable."""
    today = as_of or date.today()
    current = today.year * 12 + today.month - 1
    shortest, longest = [], []
    for role in roles:
        # Imported roles may contain more than one employment period.
        for part in role["dates"].split(" / "):
            match = RANGE.fullmatch(part.strip())
            if not match:
                return None
            try:
                start_min, start_max = _bounds(match[1], today)
                end_min, end_max = _bounds(match[2], today)
            except ValueError:
                return None
            if start_min > current:
                continue
            if start_min > end_max:
                return None
            longest.append((start_min, min(current, end_max)))
            shortest.append((start_max, min(current, end_min)))
    low, high = _covered(shortest), _covered(longest)
    if not high:
        return None
    if low == high:
        return _duration(high)
    # Month information was omitted. Round the midpoint of the possible totals
    # to whole years and explicitly qualify it, never imply month precision.
    years = (low + high + 12) // 24
    return "about " + _duration(years * 12) if years else "less than 1 year"
