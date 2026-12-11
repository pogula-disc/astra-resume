"""Reusable local candidate records. Each queued batch keeps its own source snapshot."""
import json
import time
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field

from . import candidate
from .batches import Batch, JobList, Posting
from .model import Strict
from .manual import ManualProfile

Revision = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Identifier = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class Approval(Strict):
    revision: Revision
    confirmed: Literal[True]
    profile_id: Identifier | None = None
    previous_revision: Revision | None = None


class Save(Approval):
    resume: str = Field(min_length=1, max_length=80000)


class SaveManual(Approval):
    manual: ManualProfile
    import_source: str | None = Field(default=None, min_length=1, max_length=80000)


class Generate(JobList):
    revision: Revision


class Resume(Strict):
    """One independent resume. Grouped postings and deferred processing use the bulk route."""
    revision: Revision
    request_id: Identifier
    generated: Literal[True]
    posting: Posting
    processing: Literal["standard", "fast"] = "standard"
    effort: Literal["low", "medium", "high", "xhigh"] = "low"

    def submission(self):
        return Generate(**self.model_dump(exclude={"posting"}), postings=[self.posting], keep_details=True)


class Remove(Strict):
    confirmed: Literal[True]
    revision: Revision


class Profiles:
    def __init__(self, db):
        self.db = db
        db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, revision TEXT UNIQUE NOT NULL,
                source TEXT NOT NULL, details TEXT NOT NULL, selected TEXT NOT NULL,
                confirmed INTEGER NOT NULL, used REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS batch_profiles (batch TEXT PRIMARY KEY, profile TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS profile_batches ON batch_profiles(profile);
            CREATE TABLE IF NOT EXISTS profile_migrations (name TEXT PRIMARY KEY);
        """)
        self.import_history()
        self.refresh_client_labels()

    def refresh_client_labels(self):
        """Refresh cached headings once, preserving approval only for punctuation fixes."""
        migration = "client-parentheses"
        if self.db.execute("SELECT 1 FROM profile_migrations WHERE name=?", (migration,)).fetchone():
            return
        with self.db:
            for row in self.db.execute("SELECT * FROM profiles WHERE details LIKE '%(%'").fetchall():
                old = json.loads(row["details"])
                if "manual" in old:
                    continue
                facts, selected = candidate.extract(row["source"])
                if old == facts or self.by_revision(facts["revision"]):
                    continue
                # Never silently approve a different interpretation of the source.
                old["revision"] = facts["revision"]
                for role in old["roles"]:
                    role["client"] = candidate.client_label(role["client"])
                if old == facts and selected == json.loads(row["selected"]):
                    self.write(row["id"], row["name"], row["source"], facts, selected,
                               row["confirmed"], row["used"])
            self.db.execute("INSERT INTO profile_migrations VALUES (?)", (migration,))

    def import_history(self):
        # Run once even on an empty database. Never resurrect a deliberately removed profile.
        if self.db.execute("SELECT 1 FROM profile_migrations WHERE name='originals'").fetchone():
            return
        with self.db:
            for row in self.db.execute("SELECT id,common,created FROM batches ORDER BY created DESC"):
                try:
                    data = json.loads(row["common"])
                    if data.get("calibration") or not data.get("resume"):
                        continue
                    source = candidate.prepare(data["resume"])
                    facts, selected = candidate.extract(source)
                except (ValueError, TypeError, AttributeError):
                    continue
                existing = self.by_revision(facts["revision"])
                key = existing["id"] if existing else uuid4().hex
                if not existing:
                    name = facts["name"] or data.get("candidate") or "Unnamed candidate"
                    self.write(key, name, source, facts, selected, False, row["created"])
                self.db.execute("INSERT INTO batch_profiles VALUES (?,?)", (row["id"], key))
            self.db.execute("INSERT INTO profile_migrations VALUES ('originals')")

    def write(self, key, name, source, facts, selected, confirmed, used):
        self.db.execute("""INSERT INTO profiles(id,name,revision,source,details,selected,confirmed,used)
            VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,revision=excluded.revision,source=excluded.source,
                details=excluded.details,selected=excluded.selected,
                confirmed=excluded.confirmed,used=excluded.used""",
            (key, name, facts["revision"], source, json.dumps(facts), json.dumps(selected), confirmed, used))

    def by_revision(self, revision):
        return self.db.execute("SELECT id FROM profiles WHERE revision=?", (revision,)).fetchone()

    def row(self, key, revision=None):
        row = self.db.execute("SELECT * FROM profiles WHERE id=?", (key,)).fetchone()
        if not row:
            raise ValueError("This candidate profile is unavailable. Reload the page to refresh the list.")
        if revision is not None and row["revision"] != revision:
            raise ValueError("This profile changed in another session. Reload it before continuing.")
        return row

    def summaries(self):
        return [dict(id=r["id"], name=r["name"], confirmed=bool(r["confirmed"]), used=r["used"])
                for r in self.db.execute("SELECT id,name,confirmed,used FROM profiles ORDER BY used DESC, name")]

    def detail(self, key):
        row = self.row(key)
        return dict(**json.loads(row["details"]), id=key, confirmed=bool(row["confirmed"]), source=row["source"])

    def draft(self, text):
        source = candidate.prepare(text)
        facts, selected = candidate.extract(source)
        existing = self.by_revision(facts["revision"])
        with self.db:
            if existing:
                key = existing["id"]
                self.db.execute("UPDATE profiles SET used=? WHERE id=?", (time.time(), key))
            else:
                key = uuid4().hex
                self.write(key, facts["name"] or "Unnamed candidate", source, facts, selected, False, time.time())
        return key

    def save(self, body):
        if isinstance(body, SaveManual):
            facts, selected = body.manual.details(), []
            if facts["revision"] != body.revision:
                raise ValueError("The candidate details changed. Review them again before saving.")
            # Keep the import editor separate from the approved, structured job snapshot.
            if body.import_source:
                facts["import_source"] = body.import_source
            source = body.manual.source()
        else:
            facts, selected = candidate.verified(body.resume, body.revision, metadata_only=True)
            source = body.resume
        existing = self.by_revision(body.revision)
        if body.profile_id:
            if not body.previous_revision:
                raise ValueError("Reload the candidate before editing this profile.")
            key = body.profile_id
            current = self.row(key)
            if current["revision"] != body.revision:
                self.row(key, body.previous_revision)
            if existing and existing["id"] != key:
                raise ValueError("These details already belong to another profile. Select it from Saved candidates.")
        else:
            # Identical content is safe to reuse. Names alone never authorize an overwrite.
            key = existing["id"] if existing else uuid4().hex
            if existing and isinstance(body, SaveManual):
                return key
        with self.db:
            self.write(key, facts["name"], source, facts, selected, True, time.time())
        return key

    def batch(self, key, body):
        row = self.row(key, body.revision)
        if not row["confirmed"]:
            raise ValueError("Review and confirm this imported source once before generating resumes.")
        batch = Batch(**body.model_dump(exclude={"revision"}), candidate=row["name"],
                      resume=row["source"], selected=json.loads(row["selected"]))
        manual = json.loads(row["details"]).get("manual")
        if manual:
            batch._manual = ManualProfile.model_validate(manual)
        return batch

    def link(self, batch, key, *, touch=True):
        # Called inside the submission transaction.
        self.row(key)
        self.db.execute("INSERT INTO batch_profiles VALUES (?,?)", (batch, key))
        if touch:
            self.db.execute("UPDATE profiles SET used=? WHERE id=?", (time.time(), key))

    def remove(self, key, revision):
        self.row(key, revision)
        with self.db:
            self.db.execute("DELETE FROM batch_profiles WHERE profile=?", (key,))
            self.db.execute("DELETE FROM profiles WHERE id=?", (key,))
