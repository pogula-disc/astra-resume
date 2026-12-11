"""Translate an import preview into editable fields without changing its saved revision."""
import re

from .candidate import LINKEDIN, PERIOD, WHEN, section_key
from .layout import BULLET, CLIENT, LOOKUP

_CURRENT = r"present|current|now|till date|ongoing"
_RANGE = re.compile(rf"({WHEN})\s*(?:–|—|-|to|through|until)\s*({WHEN}|{_CURRENT})", re.I)
_PLACE = re.compile(r"(.+?)\s+\(([^()]+)\)$")
_LOCATION = re.compile(r"(?:client\s+|school\s+)?location\s*[:–—-]\s*(.+)", re.I)
_SITE = re.compile(r"(?i)(?:https?://|www\.|github\.com/|gitlab\.com/)[^\s|<>]+")
_SHORT = r"(?:ph\.?d|[bm]\.?(?:a|s|sc|ba|ca|tech|eng|e|ed|fa))"
_DEGREE = re.compile(
    r"^(?:bachelor|master|associate|doctor)(?:['’]?s)?\b|"
    rf"^(?:{_SHORT}|diploma|certificate)\b", re.I)
_SCHOOL = re.compile(r"\b(?:university|college|institute|school|polytechnic|academy)\b", re.I)
_FIELD = re.compile(r"^(?:major|field of study)\s*:", re.I)
_TRIM = " \t|,;:–—-"


def _dates(value, *, education=False):
    match = _RANGE.fullmatch(value)
    if match:
        start, end = match.groups()
        if not education and re.fullmatch(_CURRENT, end, re.I):
            end = "Present"
        return dict(start=start, end=end)
    # Keep a single graduation date in the end field. Never invent a missing date.
    return dict(start="", end=value) if education else dict(start=value, end="")


def _place(label):
    match = _PLACE.fullmatch(label.strip())
    if match:
        name, suffix = match.groups()
        # Keep parenthesized employer acronyms and multiple client labels intact.
        if " / " not in label and ("," in suffix or not suffix.isupper() or suffix in ("UK", "USA")):
            return name, suffix.strip()
    return label, ""


def _work(role):
    client, location = _place(role["client"])
    if not location:
        for line in role.get("details", []):
            match = re.search(r"(?:^|[|\t]|\s)\s*(?:client\s+)?location\s*[:–—-]\s*([^|\t]+)", line, re.I)
            if match:
                location = PERIOD.sub("", match[1]).strip(_TRIM)
                break
    return dict(client=client, location=location, title=role["title"], **_dates(role["dates"]))


def _degree(text):
    # "Bachelor of Science in Computing" and "Bachelor of Computing" use different separators.
    match = re.match(r"(.+?)(?:\s+in\s+|,\s*|\s*:\s*)(.+)$", text, re.I)
    if not match:
        match = re.match(r"((?:bachelor|master|associate|doctor)(?:['’]?s)?)\s+of\s+(.+)$", text, re.I)
        if match and match[2].lower() in ("arts", "science", "sciences", "engineering", "technology"):
            match = None
    if not match:
        match = re.fullmatch(rf"({_SHORT}\.?)\s+(.+)", text, re.I)
    return (match[1].strip(), match[2].strip()) if match else (text, "")


def _education_parts(line):
    for value in re.split(r"[|\t]|\s+[–—-]\s+", line):
        part = value.strip(_TRIM)
        if not part:
            continue
        first, _, last = part.partition(",")
        last = last.strip()
        if ((_DEGREE.match(first) and _SCHOOL.search(last))
                or (_SCHOOL.search(first) and _DEGREE.match(last))):
            yield first.strip()
            yield last
        else:
            yield part


def _education(lines):
    """Pair a school line with its degree, accepting either order and inline dates."""
    entries, entry = [], {}

    def finish():
        if entry:
            entries.append(entry.copy())
            entry.clear()

    for raw in lines:
        line = re.sub(r"^education\s*:\s*", "", BULLET.sub("", raw), flags=re.I)
        date = PERIOD.search(line)
        if date:
            line = (line[:date.start()] + line[date.end():]).replace("()", "")
        parts = list(_education_parts(line))
        if (parts and entry.get("degree") and entry.get("school")
                and not (_LOCATION.fullmatch(parts[0]) or _FIELD.match(parts[0]))):
            finish()
        for part in parts:
            location = _LOCATION.fullmatch(part)
            if location:
                entry["location"] = location[1]
                continue
            degree = re.sub(r"^degree\s*:\s*", "", part, flags=re.I)
            if _DEGREE.match(degree) or degree != part:
                if entry.get("degree"):
                    finish()
                entry["degree"], entry["field"] = _degree(degree)
            elif _FIELD.match(part):
                entry["field"] = part.split(":", 1)[1].strip()
            elif "school" in entry and not _SCHOOL.search(part) and "," in part:
                entry["location"] = part
            elif "school" in entry and entry.get("degree") and not entry["field"] and not _SCHOOL.search(part):
                entry["field"] = part
            else:
                if "school" in entry:
                    finish()
                school = re.sub(r"^(?:university|school|college)\s*:\s*", "", part, flags=re.I)
                school, place = _place(school)
                if not place:
                    match = re.fullmatch(r"(.+?),\s*([^,]+,\s*[A-Z]{2})", school)
                    if match:
                        school, place = match.groups()
                entry["school"] = school
                if place:
                    entry["location"] = place
        if date:
            entry.update(_dates(date[0], education=True))
    finish()
    return entries


def _contact(source):
    location = website = ""
    profile = []
    section = "contact"
    for raw in source.splitlines():
        line = raw.strip()
        if not line:
            continue
        key = section_key(line)
        if key in LOOKUP:
            if key in ("profile", "personal profile", "professional profile"):
                section = "profile"
            elif key in ("contact", "contact information", "contact details", "personal information",
                         "personal details", "links"):
                section = "contact"
            else:
                section = ""
            line = line.partition(":")[2].strip()
        if CLIENT.match(line):
            section = ""
        if not line:
            continue
        if section == "profile":
            profile.append(line)
        if section != "contact":
            continue
        for part in re.split(r"[|\t]", line):
            part = part.strip()
            match = _LOCATION.fullmatch(part)
            if match:
                location = match[1]
            elif not location and re.fullmatch(r"[\w .’'-]+,\s*[A-Z]{2}(?: \d{5})?", part):
                location = part
            if not website:
                site = _SITE.search(LINKEDIN.sub("", part))
                if site:
                    website = site[0].rstrip(".,;)")
                elif re.match(r"^(?:website|portfolio|github)\s*:", part, re.I):
                    website = part.split(":", 1)[1].strip()
    return dict(location=location, website=website, profile="\n".join(profile))


def fields(facts, source):
    """Partial imports can be edited before ManualProfile requires a name and client."""
    contact = {key: next(iter(facts[key]), "") for key in ("email", "phone", "linkedin")}
    return dict(name=facts["name"], **contact, **_contact(source),
                roles=[_work(role) for role in facts["roles"]],
                education=_education(facts["education"]))
