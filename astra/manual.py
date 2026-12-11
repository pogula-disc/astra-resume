"""Structured local candidate records. Never infer fields from the preview text."""
from hashlib import sha256
from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from .layout import PRIVATE
from .model import Strict

Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160, pattern=r"^[^\p{C}\p{Zl}\p{Zp}]*$")]
Link = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500, pattern=r"^[^\s\p{C}]*$")]


def joined(*items, sep=" | "):
    return sep.join(item for item in items if item)


class Period(Strict):
    start: Line = ""
    end: Line = ""

    @property
    def dates(self):
        return joined(self.start, self.end, sep=" – ")


class Work(Period):
    client: Line
    location: Line = ""
    title: Line = ""

    @property
    def label(self):
        if not self.location:
            return self.client
        place = self.location
        if not (place.startswith("(") and place.endswith(")")):
            place = f"({place})"
        return f"{self.client} {place}"


class Education(Period):
    school: Line = ""
    degree: Line = ""
    field: Line = ""
    location: Line = ""

    @property
    def line(self):
        return joined(joined(self.degree, self.field, sep=", "),
                      joined(self.school, self.location, sep=", "), self.dates)


class ManualProfile(Strict):
    name: Line
    email: Line = ""
    phone: Line = ""
    location: Line = ""
    linkedin: Link = ""
    website: Link = ""
    profile: str = Field(default="", max_length=3000, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$")
    roles: list[Work] = Field(min_length=1, max_length=60)
    education: list[Education] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def check_details(self):
        if not self.name:
            raise ValueError("Enter a candidate name.")
        for i, role in enumerate(self.roles, 1):
            if not role.client:
                raise ValueError(f"Enter a client or employer for role {i}.")
            if PRIVATE.search(role.label) or PRIVATE.search(role.dates):
                raise ValueError(f"Move contact details out of role {i}.")
        for i, entry in enumerate(self.education, 1):
            if not (entry.degree or entry.field or entry.school):
                raise ValueError(f"Add a degree, field or school for education entry {i}.")
            if PRIVATE.search(entry.line):
                raise ValueError(f"Move contact details out of education entry {i}.")
        if len(self.source()) > 80000:
            raise ValueError("Shorten the candidate details to 80,000 characters.")
        return self

    def fixed(self):
        contact = joined(self.location, self.email, self.phone, self.linkedin, self.website)
        header = [self.name]
        if contact:
            header.append(contact)
        if self.profile.strip():
            header.extend(["Profile", *self.profile.strip().splitlines()])
        return dict(header=header, titles=[role.title for role in self.roles],
                    roles=[dict(client=r.label, dates=r.dates) for r in self.roles],
                    education=[entry.line for entry in self.education])

    def source(self):
        fixed = self.fixed()
        lines = [*fixed["header"], "", "Professional Experience"]
        for role in self.roles:
            lines.append("Client: " + role.label)
            if role.title or role.dates:
                lines.append(joined(role.title, role.dates))
        if self.education:
            lines.extend(["", "Education", *fixed["education"]])
        return "\n".join(lines)

    def details(self):
        fields = self.model_dump()
        revision = sha256(b"manual-v1:" + self.model_dump_json().encode()).hexdigest()
        return dict(name=self.name, revision=revision, manual=fields,
                    header=list(filter(None, (self.location, self.website))),
                    email=[self.email] if self.email else [], phone=[self.phone] if self.phone else [],
                    linkedin=[self.linkedin] if self.linkedin else [], education=self.fixed()["education"],
                    roles=[dict(client=r.label, title=r.title, dates=r.dates) for r in self.roles], count=0)
