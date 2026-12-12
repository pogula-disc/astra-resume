"""Local batch inputs and portable filenames. No model call is needed for naming."""
import csv
from datetime import date
import io
import re
import unicodedata
from typing import Literal

from pydantic import AliasChoices, Field, PrivateAttr, field_validator, model_validator

from .model import EFFORT, MODEL, Strict
from .manual import ManualProfile
from .pricing import ModelName, Processing

LIMIT = 60
EMPTY = {"", "-", "none", "null", "unknown", "n/a", "na", "not specified", "not provided", "confidential"}


class Generation(Strict):
    model: ModelName = MODEL
    rounds: int = Field(default=3, ge=1, le=5)
    single: bool = True
    match: bool = False
    hybrid: bool = False
    simulation: bool = False
    fictional: bool = Field(default=False, validation_alias=AliasChoices("generated", "fictional"))
    keep_details: bool = False
    improve: bool = False
    refine: bool = False  # Existing requests retain their original call limit.
    effort: Literal["low", "medium", "high", "xhigh"] = EFFORT

    @model_validator(mode="after")
    def validate_workflow(self):
        if getattr(self, "processing", None) == "economy":
            if not self.fictional or not hasattr(self, "postings") or self.model != MODEL:
                raise ValueError("Economy is available only for Astra on the Batch processing page.")
            if "improve" in self.model_fields_set and not self.improve:
                raise ValueError("Economy includes automatic corrections.")
        if self.fictional:
            if self.match or self.hybrid or self.simulation or self.refine:
                raise ValueError("Refresh the dashboard to use the resume generator.")
            batch = getattr(self, "processing", None) == "batch"
            if "improve" not in self.model_fields_set:
                self.improve = not batch
            if self.improve and batch:
                raise ValueError("Batch supports one pass. Omit improve or set it to false.")
            if "effort" not in self.model_fields_set:
                self.effort = "low"
            self.single = True
        if self.simulation and (self.single or self.match or self.hybrid or self.refine or self.model != MODEL
                                or getattr(self, "processing", None) == "batch"):
            raise ValueError("JD-first tests require Astra and Standard or Fast processing.")
        if self.hybrid and (not self.match or self.single or self.model != MODEL or self.effort != EFFORT
                            or getattr(self, "processing", None) == "batch" or getattr(self, "calibration", False)):
            raise ValueError("Sol + Astra needs real Job match, Astra Extra High and Standard or Fast processing.")
        return self


class Rerun(Generation):
    tailor_overview: bool = False
    request_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    processing: Processing = "standard"
    single: bool = False


class Options(Generation):
    _manual: ManualProfile | None = PrivateAttr(default=None)
    resume: str = Field(min_length=1, max_length=80000)
    calibration: bool = False

    @property
    def generation_source(self):
        return self._manual if self._manual is not None else self.resume


class Job(Options):
    _as_of: date | None = PrivateAttr(default=None)
    _fast: bool = PrivateAttr(default=False)
    _previous: dict | None = PrivateAttr(default=None)
    selected: list[int]
    job: str = Field(min_length=1, max_length=45000)
    single: bool = False  # Existing direct API callers use separate review rounds.


class Posting(Strict):
    title: str = Field(max_length=200)
    client: str = Field(default="", max_length=200)
    job: str = Field(min_length=1, max_length=45000)

    @field_validator("title", "job")
    @classmethod
    def required(cls, value):
        if not value.strip():
            raise ValueError("A title and job description are required.")
        return value.strip()

    @field_validator("client")
    @classmethod
    def optional(cls, value):
        return "" if value.strip().casefold() in EMPTY else value.strip()


class JobList(Generation):
    tailor_overview: bool = False
    processing: Processing = "standard"
    request_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    postings: list[Posting] = Field(min_length=1, max_length=LIMIT)


class Submission(JobList, Options):
    # Preserve the field order used by existing queue request fingerprints.
    pass


class Batch(Submission):
    candidate: str = Field(min_length=1, max_length=160)
    selected: list[int]


class Controls(Strict):
    parallel: int | None = Field(default=None, ge=1, le=LIMIT)
    paused: bool | None = None


def component(value, limit):
    value = unicodedata.normalize("NFC", value)
    value = "".join(c if c.isprintable() else " " for c in value)
    value = re.sub(r'[<>:"/\\|?*]+', " ", value)
    value = " ".join(value.split()).strip(" .-_")
    return value.encode()[:limit].decode(errors="ignore").rstrip(" .-_")


def filename(name, posting, used):
    parts = [component(name, 55), component(posting.title, 90)]
    if not all(parts):
        raise ValueError("Enter a candidate name and job title with usable filename characters.")
    client = component(posting.client, 55)
    if client:
        parts.append(client)
    base = " - ".join(parts)
    stem, n = base, 1
    while stem.casefold() in used:
        n += 1
        stem = f"{base} ({n})"
    used.add(stem.casefold())
    return stem


def parse_csv(raw):
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        names = {s.strip().lower().replace(" ", "_"): s for s in reader.fieldnames or []}
        job = names.get("job_description") or names.get("job") or names.get("description")
        if not job:
            raise ValueError("The CSV needs a job_description column. Download the template for an example.")
        rows = []
        for row in reader:
            if None in row:
                raise ValueError(f"Check CSV quoting near line {reader.line_num}.")
            if not any((s or "").strip() for s in row.values()):
                continue
            text = (row.get(job) or "").strip()
            if not text or len(text) > 45000:
                raise ValueError(f"Check the job description near CSV line {reader.line_num}.")
            rows.append(dict(job=text, title=row.get(names.get("title") or names.get("job_title")) or "",
                             client=row.get(names.get("client") or names.get("company")) or ""))
            if len(rows) > LIMIT:
                raise ValueError("Import at most 60 postings at a time.")
        if not rows:
            raise ValueError("The CSV has no job postings.")
        return rows
    except (UnicodeError, csv.Error):
        raise ValueError("Use UTF-8 CSV with quoted multiline descriptions.") from None
