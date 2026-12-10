"""Map source lines to a small set of editable slots. Everything else stays local to assembly."""
import re
from dataclasses import dataclass

HEADINGS = {
    "summary": "professional summary|summary of experience|professional overview|summary|career summary|executive summary|summary of qualifications",
    "skills": "technical skills|technical skills summary|technical competencies and skills|skills summary|skills|technical expertise|technical competencies|technology skills|technical proficiencies|core technical skills|technical skill set|technical skillset|technologies",
    "experience": "experience|consulting experience|employment experience details|professional history|professional engagements|employment details|employment record|work experience details|professional experiences|work experiences|professional experience|work experience|employment|employment experience|professional background|employment history|work history|career history|relevant experience|professional work experience|client experience|project experience",
    "locked": "academics|education and training|educational qualification|academic qualification|academic profile|education & training|education qualifications|education history|educational history|academic credentials|certifications and training|certifications & training|licenses|personal projects and interests|professional achievements|other experience|additional experience|personal information|contact details|professional certifications|education and certifications|education & certifications|academic details|academic history|educational details|education details|professional development|honours|additional skills|about me|profile|personal profile|professional profile|contact|contact information|education|educational background|educational qualifications|academic qualifications|academic background|qualifications|certifications|certificates|projects|personal projects|selected projects|awards|achievements|publications|languages spoken|interests|references|additional information|personal details|career objective|objective|volunteering|volunteer experience|training|honors|leadership|patents|links|professional affiliations|skills and certifications",
}
LOOKUP = {name: kind for kind, names in HEADINGS.items() for name in names.split("|")}
RESP = re.compile(r"(?i)(?:(?:key|main|primary|job|project|professional) )?(?:roles?\s*(?:and|&|/)\s*)?(?:responsibilities|duties|contributions|accomplishments|responsibility|responsibilities and achievements)")
BULLET = re.compile(r"^\s*(?:[•▪●◦‣●\uf0b7]|[-*–—]|\d+[.)])\s*")
PRIVATE = re.compile(r"(?i)[^\s|<>@]+@[^\s|<>@]+|@|(?:https?://|www\.|linkedin\.com/|github\.com/)\S+|(?:\+?\d[ ()\-.]*){10,15}(?!\d)")
DATE = re.compile(r"(?i)\b(?:19|20)\d{2}\b|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b\d{1,2}/\d{2}\b|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s*['’.-]?\s*\d{2}\b")
META = re.compile(r"(?i)^(?:(?:end )?(?:client|customer|company|employer|organization)(?: name| #?\d+)?|job title|job role|role|title|designation|position|location|duration|employment dates|dates?|period|project(?: name| description| overview| details| title)?|description|overview|domain|tools|technologies used|environment|tech(?:nical|nology)? stack|team size|school|university|college|degree|gpa|email|phone|mobile|address|name|visa|linkedin|portfolio|profile|education|certification)\b\s*(?:[:|–—-]|$)")
TITLE = re.compile(r"(?i)^(?:(?:sr\.?|jr\.?|senior|lead|staff|principal|associate|junior|software|systems?|data|cloud|platform|full[- ]stack|backend|front[- ]?end|application|technical|java|python|integration|devops|machine learning|ai|it|test|qa|engineering)\s+){0,6}(?:engineer|developer|architect|manager|analyst|consultant|specialist|programmer|intern|sde|director)\b|\b(?:bachelor|master|ph\.?d|university|college)\b")



CLIENT = re.compile(r"(?i)^\s*(?:end\s+)?(?:client|customer|employer|company|organization)(?:\s+(?:name|#?\d+))?\s*[:–—-]")
ROLE = re.compile(r"(?i)^\s*(?:job title|job role|role|title|designation|position)\s*[:–—-]")
ACTION = re.compile(r"(?i)^(?:built|designed|developed|implemented|integrated|led|managed|created|maintained|worked|supported|delivered|optimized|improved|reduced|automated|deployed|configured|collaborated|tested|wrote|migrated|architected|provided|performed|responsible for|involved in|partnered|troubleshot|resolved|monitored|used|analyzed|engineered|established|maintain|build|design|develop|support|manage)\b")


def heading(line):
    return " ".join(line.strip(" #\t:*_–-").lower().split())


def protected(line, kind=""):
    value = BULLET.sub("", line).strip()
    narrative = kind == "summary" and len(value.split()) >= 6 and "|" not in value
    return bool(PRIVATE.search(value) or DATE.search(value) or META.search(value)
                or (TITLE.search(value) and not narrative) or heading(value) in LOOKUP or RESP.fullmatch(heading(value)))


def inspect(source):
    if re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", source):
        raise ValueError("Remove control characters from the resume.")
    if not source.strip() or len(source) > 80000 or len(source.splitlines()) > 1800:
        raise ValueError("Use a nonempty resume up to 80,000 characters and 1,800 lines.")
    rows = []
    # Some consulting resumes start directly with a client label.
    has_experience_heading = any(LOOKUP.get(heading(s)) == "experience" for s in source.splitlines())
    section, responsibilities = "locked", False
    for i, line in enumerate(source.split("\n")):
        key = heading(line)
        allowed, selected = "", False
        prefix = heading(line.split(":", 1)[0])
        if section == "skills" and prefix == "technologies" and key != prefix:
            allowed, selected = ("", False) if protected(line) else ("skills", True)
        elif prefix in LOOKUP and ":" in line and key not in LOOKUP:
            # Mixed heading/content lines are immutable. Avoid leaking a new section
            # into the preceding editable one.
            section, responsibilities = LOOKUP[prefix], False
        elif CLIENT.match(line) and (section == "experience" or not has_experience_heading):
            section, responsibilities = "experience", False
        elif key in LOOKUP:
            section, responsibilities = LOOKUP[key], False
        elif RESP.fullmatch(key):
            responsibilities = section == "experience"
        elif (line.strip().endswith(":") and not BULLET.match(line)
              and section != "skills" and not META.match(line.strip())):
            section, responsibilities = "locked", False
        elif line.strip():
            if protected(line, section):
                responsibilities = False
            elif section in ("summary", "skills"):
                allowed, selected = section, True
            elif section == "experience":
                allowed = "responsibility"
                selected = bool(BULLET.match(line) or ACTION.match(line.strip()) or (responsibilities and len(line.split()) >= 6))
                if not selected:
                    responsibilities = False
        rows.append(dict(id=i, text=line, allowed=allowed, selected=selected))
    return rows


@dataclass(frozen=True)
class Slot:
    id: int
    kind: str
    end: int
    original: tuple[str, ...]


class Layout:
    def __init__(self, source, selected):
        rows = inspect(source)
        ids = set(selected)
        if not ids or not ids <= {r["id"] for r in rows if r["allowed"]}:
            raise ValueError("Select eligible summary, skills or responsibility lines. Check section headings.")
        self.lines = tuple(r["text"] for r in rows)
        self.slots = {}
        start = 0
        while start < len(rows):
            if start not in ids:
                start += 1
                continue
            kind = rows[start]["allowed"]
            end = start + 1
            while end in ids and rows[end]["allowed"] == kind:
                end += 1
            self.slots[start] = Slot(start, kind, end, self.lines[start:end])
            start = end

    def blocks(self, changes):
        if changes.keys() - self.slots.keys():
            raise ValueError("An edit targeted a locked line.")
        i = 0
        while i < len(self.lines):
            slot = self.slots.get(i)
            if slot:
                yield i, slot.kind, changes.get(i, slot.original)
                i = slot.end
            else:
                yield i, "locked", (self.lines[i],)
                i += 1

    def render(self, changes):
        return "\n".join(line for _, _, lines in self.blocks(changes) for line in lines)

    def for_model(self, changes):
        return [dict(id=i, kind=kind, lines=[PRIVATE.sub("[contact]", s) for s in lines])
                for i, kind, lines in self.blocks(changes) if any(lines)]
