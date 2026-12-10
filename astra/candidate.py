"""Extract a local confirmation sheet. Only source-backed responsibility IDs reach the queue."""
from hashlib import sha256
import json
import re
from typing import Literal

from pydantic import Field

from .batches import Batch, Submission
from .layout import ACTION, BULLET, CLIENT, DATE, LOOKUP, META, RESP, ROLE, TITLE, heading, inspect

EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[\w-]+")
PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}(?!\d)")
LINKEDIN = re.compile(r"(?i)(?:https?://)?(?:[\w-]+\.)?linkedin\.com/[^\s|<>()]+")
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
WHEN = rf"(?:(?:{MONTH}[ .’'/-]*|\d{{1,2}}[/.-])(?:\d{{4}}|\d{{2}})|(?:19|20)\d{{2}})"
PERIOD = re.compile(rf"(?i)\b{WHEN}(?:\s*(?:–|—|-|to|through|until)\s*(?:{WHEN}|present|current|now|till date|ongoing))?\b")
EDUCATION = re.compile(r"(?i)\b(?:education(?:al)?|academics?|schooling|degrees?)\b")
POSITION = re.compile(r"(?i)\b(?:developer|engineer|architect|consultant|analyst|manager|specialist|administrator|programmer|lead|director|intern|scientist|designer|SRE|SDE|officer|coordinator|tester)\b")
OTHER = re.compile(r"(?i)^(?:environment|tools|technologies(?: used)?|tech stack|project(?: description| overview| details)?|description|overview|team size|domain|location|duration|dates?|period)\s*[:–—-]")
DIVIDE = re.compile(r"\s*[|\t]\s*|\s+[–—-]\s+|\s+(?=(?i:role|title|job title|location|duration|dates?|client|employer|company)\s*:)")


def unique(items):
    return list(dict.fromkeys(x for x in items if x))


def field_values(pattern, text):
    return unique(m.group().rstrip(".,;") for m in pattern.finditer(text))


def section_key(line):
    key = heading(line)
    if key in LOOKUP:
        return key
    if ":" in line:
        return heading(line.split(":", 1)[0])
    return ""


def candidate_name(lines):
    for raw in lines:
        line = raw.strip(" #*\t")
        key = section_key(line)
        if key in LOOKUP and key not in ("contact", "contact information", "contact details", "personal information", "personal details"):
            break
        first = re.split(r"[|\t]|\s{2,}", line)[0].strip()
        first = re.sub(r"(?i)^(?:full )?name\s*:\s*", "", first)
        if (first and len(first) <= 160 and key not in LOOKUP and not CLIENT.match(line)
                and heading(first) not in ("resume", "résumé", "curriculum vitae", "cv")
                and not (ROLE.match(first) or META.match(first) or EMAIL.search(first) or PHONE.search(first)
                         or LINKEDIN.search(first) or re.search(r"(?i)https?://|www\.", first))):
            return first
    return ""


def header_details(lines, name):
    extras = []
    for raw in lines:
        if CLIENT.match(raw) or section_key(raw) in LOOKUP:
            break
        for part in re.split(r"[|\t]", raw):
            value = part.strip(" #*")
            if (value and name != re.sub(r"(?i)^(?:full )?name\s*:\s*", "", value)
                    and not any(pattern.search(value) for pattern in (EMAIL, PHONE, LINKEDIN))):
                extras.append(value)
    return unique(extras)


def client_label(value):
    """Close a truncated trailing qualifier, leaving balanced names untouched."""
    if value.count("(") <= value.count(")"):
        return value
    # Multiple client/employer labels can share one heading.
    parts = value.split(" / ")
    for i, part in enumerate(parts):
        if part.count("(") == part.count(")") + 1 and part.rpartition("(")[2].strip():
            parts[i] = part.rstrip() + ")" + part[len(part.rstrip()):]
    return " / ".join(parts)


def role_details(lines, duties):
    clients, titles, dates, unknown = [], [], [], []
    for line in lines:
        if not (OTHER.match(line) and not re.match(r"(?i)^(duration|dates?|period)", line)):
            dates.extend(field_values(PERIOD, line))
        # Remove empty date wrappers such as (Jan 2024 – Present). A closing
        # parenthesis on a location or company abbreviation belongs to the name.
        undated = re.sub(r"\(\s*\)", "", PERIOD.sub("", line))
        for part in DIVIDE.split(undated):
            part = part.strip(" ,–—-\t")
            if not part or OTHER.match(part):
                continue
            if CLIENT.match(part):
                clients.append(CLIENT.sub("", part).strip())
            elif ROLE.match(part):
                titles.append(ROLE.sub("", part).strip())
            elif POSITION.search(part):
                pair = re.split(r"(?i)\s+(?:at|@)\s+|,\s+", part, maxsplit=1)
                titles.append(pair[0])
                if len(pair) > 1:
                    unknown.append(pair[1])
            elif not META.match(part) and len(part.split()) <= 10:
                unknown.append(part)
    return dict(client=client_label(" / ".join(unique(clients) or unknown[:1])), title=" / ".join(unique(titles)),
                dates=" / ".join(unique(dates)), details=lines, responsibilities=duties)


def prepare(source):
    """Separate inline responsibility labels before displaying the text for approval."""
    lines = []
    for line in source.split("\n"):
        label, sep, rest = line.partition(":")
        if sep and rest.strip() and RESP.fullmatch(heading(label)):
            lines.extend([label + sep, rest.strip()])
        else:
            lines.append(line)
    return "\n".join(lines)


def extract(source):
    rows = inspect(source)
    lines = [row["text"] for row in rows]
    selected, roles, education, headers, duties = [], [], [], [], []
    section = ""
    in_education = False
    explicit = False
    blocked = False
    has_heading = any(LOOKUP.get(section_key(s)) == "experience" for s in lines)

    def flush():
        if headers or duties:
            roles.append(role_details(headers.copy(), duties.copy()))
        headers.clear()
        duties.clear()

    nonempty = [row for row in rows if row["text"].strip()]
    for index, row in enumerate(nonempty):
        raw = row["text"].strip()
        following = nonempty[index+1]["text"].strip() if index+1 < len(nonempty) else ""
        line = BULLET.sub("", raw).strip()
        key = section_key(raw)
        if key in LOOKUP:
            flush()
            section = LOOKUP[key]
            in_education = bool(EDUCATION.search(key) and section == "locked")
            if in_education and heading(raw) != key:
                education.append(raw)
            explicit = blocked = False
            continue
        if CLIENT.match(line) and (section == "experience" or not has_heading):
            section, in_education = "experience", False
        if in_education:
            education.append(raw)
        if section != "experience":
            continue
        if RESP.fullmatch(heading(raw)):
            explicit, blocked = True, False
            continue
        # Recognize a bare company line before a role or date. Do not fold it into
        # the previous client's responsibilities, even under a Responsibilities label.
        action = ACTION.match(line)
        bullet = BULLET.match(raw)
        company_line = (not action and not bullet and not line.endswith((".", ":"))
                        and not OTHER.match(line) and len(line.split()) <= 10
                        and (ROLE.match(following) or TITLE.search(following) or DATE.search(following)))
        starts = CLIENT.match(line) or ROLE.match(line) or company_line
        dated = DATE.search(line)
        position = TITLE.search(line) or (POSITION.search(line) and not action and not bullet
                                         and len(line.split()) <= 8 and not line.endswith("."))
        metadata = starts or dated or position or META.match(line)
        if re.match(r"(?i)^(?:environment|tools|technologies used|tech stack|project description|project overview|description)\s*[:–—-]", line):
            blocked, explicit = True, False
        if blocked and bullet and action:
            blocked = False
        if (row["allowed"] == "responsibility" and not metadata and not blocked
                and (row["selected"] or explicit or (duties and line[:1].islower()))):
            selected.append(row["id"])
            duties.append(raw)
            continue
        new_client = CLIENT.match(line) and any(
            CLIENT.match(h) and not re.match(r"(?i)^employer", h) for h in headers
        ) and not re.match(r"(?i)^employer", line)
        boundary = starts or position or (dated and not bullet and not action)
        if new_client or (duties and boundary):
            flush()
        if boundary:
            explicit = blocked = False
        headers.append(raw)
    flush()
    name = candidate_name(lines)
    profile = dict(name=name, header=header_details(lines,name), email=field_values(EMAIL, source),
                   phone=field_values(PHONE, source), linkedin=field_values(LINKEDIN, source),
                   education=education, roles=roles, count=len(selected))
    # Bind approval to the exact text and interpretation, including locked sections.
    profile["revision"] = sha256(json.dumps([source, profile, selected], ensure_ascii=False).encode()).hexdigest()
    return profile, selected


def verified(source, revision, *, metadata_only=False):
    profile, selected = extract(source)
    if revision != profile["revision"]:
        raise ValueError("The source changed. Check the updated candidate details and confirm again.")
    if not profile["name"]:
        raise ValueError("Put the candidate name on its own line at the top of the source resume.")
    if not selected and not (metadata_only and profile["roles"]):
        raise ValueError("No responsibilities found. Add an Experience heading, a role and responsibility bullets.")
    return profile, selected


class Confirmation(Submission):
    # Only the server derives edit targets. No user-supplied line selection is accepted.
    confirmed: Literal[True]
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    calibration: Literal[False] = False

    def batch(self):
        profile, selected = verified(self.resume, self.revision, metadata_only=self.fictional)
        fields = self.model_dump(exclude={"revision", "confirmed"})
        return Batch(**fields, candidate=profile["name"], selected=selected)
