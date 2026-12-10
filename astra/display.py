"""Present old exports using current labels without renaming or overwriting user files."""
import re

from .candidate import client_label

OLD_PREFIX = "TEST ONLY - "
OLD_LABELS = {
    "Writing and scoring the fictional resume": "Writing and scoring the resume",
    "Writing fictional responsibilities": "Writing responsibilities",
    "Checking test output": "Checking resume",
    "No usable fictional draft": "No usable resume",
    "No usable test responsibilities": "No usable responsibilities",
    "Choose Rerun to create a fictional test.": "Choose Rerun to generate a resume.",
    "Recovered the first test after interruption.": "Recovered the first resume after interruption.",
    "saved test draft": "saved draft",
    "a complete test could be scored": "a complete resume could be scored",
    "Missing test blocks": "Missing sections",
    "Self-assessed test": "Self-assessed resume",
    "Unscored test": "Unscored resume",
    "Unfinished test draft": "Unfinished draft",
    "Graded test": "Scored resume",
}


def stem(value):
    return value.removeprefix(OLD_PREFIX)


def folder(value):
    return re.sub(r"^(\d{4}-\d\d-\d\d/)TEST-(?=\d{6}_[0-9a-f]{8}$)", r"\1", value)


def label(value):
    for old, new in OLD_LABELS.items():
        value = value.replace(old, new)
    return value


def dashboard(item):
    item["generated"] = item.get("fictional", False)
    item["stem"] = stem(item["stem"])
    item["folder"] = folder(item["folder"])
    for key in ("phase", "detail", "warning", "reason"):
        if item.get(key):
            item[key] = label(item[key])
    for timing in item.get("timings", []):
        if timing.get("title"):
            timing["title"] = label(timing["title"])
    for event in item.get("events", []):
        event[1] = label(event[1])
    return item


def client_headings(text):
    """Repair only client lines, retaining line endings and all surrounding prose."""
    return re.sub(r"(?im)^[ \t]*Client[ \t]*:[^|\r\n]*", lambda m: client_label(m.group()), text)


def corrected_resume(result):
    original = result["resume"]
    corrected = client_headings(original)
    return corrected if corrected != original else None


def report(text):
    # Only change app-authored headings and notices. Preserve the embedded resume verbatim.
    old = "Fictional grading exercise. Do not submit."
    unscored = "Unscored fictional test draft. Do not submit."
    notice = "Fictional calibration exercise. May contain invented claims. Do not submit."
    if not any(marker in text for marker in (old, unscored, notice)):
        return text
    if text.startswith(unscored):
        # This report has no heading before the resume. Only its first two lines are app labels.
        lines = text.splitlines(keepends=True)
        lines[0] = lines[0].replace(unscored, "Unscored resume", 1)
        if len(lines) > 1:
            lines[1] = label(lines[1])
        return "".join(lines)
    parts = re.split(r"(?m)^(Complete fictional resume|12\. Complete resume)(?=\r?$)", text, maxsplit=1)
    head = parts[0].replace(old, "Resume score report", 1).replace(notice, "", 1)
    if len(parts) == 1:
        return head
    heading = "Complete resume" if parts[1] == "Complete fictional resume" else parts[1]
    return label(head) + heading + parts[2]


def text_bytes(path, *, is_report=False):
    original = path.read_bytes()
    try:
        text = client_headings(original.decode("utf-8"))
        return (report(text) if is_report else text).encode("utf-8")
    except UnicodeDecodeError:
        return original


def preview_warning(value):
    # Routine scoring decisions belong in Review. Keep recovery and export errors visible.
    for message in ("Request limit reached. See the remaining deductions.",
                    "Wording was unchanged. Kept the first score.",
                    "The second pass did not improve the score. Saved the first draft.",
                    "Round limit reached. The saved test draft still has fixable gaps.",
                    "Round limit reached. The saved draft still has fixable gaps."):
        value = value.replace(message, "")
    return label(value.strip())
