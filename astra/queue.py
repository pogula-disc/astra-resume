"""A single local server owns the durable queue. HTTP requests never own generation tasks."""
import asyncio
from dataclasses import dataclass
from datetime import date
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import time
import threading
from uuid import uuid4
import zipfile

from . import candidate, display, files, progress, dates, pricing
from .remote import RemoteBatches
from .economy import Economy, WINDOW
from .profiles import Profiles
from .batches import LIMIT, Batch, Job, Posting, filename
from .fictional import CANDIDATE_REQUIRED, fixed_details
from .layout import Layout, PRIVATE, inspect
from .model import AXES, LEGACY_ASTRA, TARGET, ServiceError, request_model
from .manual import ManualProfile

PDF_LOCK = threading.Lock()
ACTIVE = ("queued", "running")
RETRYABLE = ("failed", "cancelled", "interrupted")
SUFFIX = {"docx": ".docx", "pdf": ".pdf", "txt": ".txt", "report": " - evaluation.txt"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, parallel INTEGER, pause TEXT);
INSERT OR IGNORE INTO settings VALUES (1, 4, '');
CREATE TABLE IF NOT EXISTS batches (
    id TEXT PRIMARY KEY, created REAL, fingerprint TEXT, common TEXT, folder TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, batch TEXT REFERENCES batches(id), title TEXT, client TEXT,
    description TEXT, stem TEXT, state TEXT, started REAL, ended REAL, info TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS test_drafts (job TEXT PRIMARY KEY, draft TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS job_state ON jobs(state);
CREATE INDEX IF NOT EXISTS job_batch ON jobs(batch);
"""


def status(phase):
    return dict(phase=phase, detail="", calls=0, maximum=0, tokens=0, characters=0,
                formats=[], score=None, warning="", events=[], updated=time.time())


def posting_digest(description):
    return hashlib.sha256(" ".join(description.casefold().split()).encode()).digest()


def documents(result):
    data = {"txt": result["resume"].encode(), "report": result["report"].encode()}
    warnings = []
    for fmt, render in (("docx", files.word), ("pdf", files.pdf)):
        try:
            if fmt == "pdf":
                with PDF_LOCK:
                    data[fmt] = render(result["resume"])
            else:
                data[fmt] = render(result["resume"])
        except Exception:
            warnings.append(f"{fmt.upper()} export unavailable. Check special characters or use another format.")
    return data, warnings


class Queue:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.exports = self.root / "exports"
        self.exports.mkdir(mode=0o700, exist_ok=True)
        # An OS-backed SQLite lock is released even after a crash. Two servers must
        # never recover each other's active work or submit the same paid requests.
        self.owner = sqlite3.connect(self.root / "owner.sqlite", timeout=0)
        try:
            self.owner.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            self.owner.close()
            raise RuntimeError("Another Astra server is already using this data folder.") from None
        self.db = sqlite3.connect(self.root / "queue.sqlite")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.tasks = {}
        self.legacy_reasons = {}
        self.closing = False
        self.unmoved = dates.organize(self.db, self.exports)
        self.profiles = Profiles(self.db)
        self.remote = RemoteBatches(self)
        self.economy = Economy(self)
        self.recover()

    def recover(self):
        with self.db:
            for row in self.db.execute("SELECT id,info,result FROM jobs WHERE state='running'").fetchall():
                info = json.loads(row["info"])
                if info.get("simulation") and not row["result"]:
                    if self.restore_test(row["id"], info):
                        continue
                if row["result"]:
                    # A completed model response was checkpointed before export.
                    self.save(row["id"], info, *documents(json.loads(row["result"])))
                elif info.get("economy_id") and info["calls"] == 1:
                    # Resume polling the accepted response, never repeat a paid POST.
                    continue
                elif not info.get("group"):
                    self.finish(row["id"], "interrupted", info, "Server stopped during generation. Retry manually.")

    def retire_old_submissions(self):
        # Leave submitted provider batches alone. Stop unassigned jobs before billing.
        note = "Choose a candidate to generate a resume from this posting."
        retired_batch = "This batch was never submitted. Create an Economy batch or use Rerun."

        def retired(info):
            return not info.get("fictional") or not info.get("keep_details")

        for key, raw in self.db.execute("SELECT id,info FROM jobs WHERE state='queued'").fetchall():
            info = json.loads(raw)
            if retired(info):
                self.finish(key, "interrupted", info, note)
            elif info.get("processing") == "batch":
                self.finish(key, "interrupted", info, retired_batch)
        for gid, in self.db.execute("SELECT id FROM remote_groups WHERE phase IN ('new','uploaded')").fetchall():
            if any(retired(item) for item in self.remote.members(gid).values()):
                self.remote.end(gid, "interrupted", note)
            else:
                self.remote.end(gid, "interrupted", retired_batch)

    def has_waiting(self):
        return bool(self.db.execute("SELECT 1 FROM jobs WHERE state='queued' LIMIT 1").fetchone())

    def settings(self):
        return dict(self.db.execute("SELECT parallel,pause FROM settings").fetchone())

    def configure(self, controls):
        with self.db:
            if controls.parallel is not None:
                self.db.execute("UPDATE settings SET parallel=?", (controls.parallel,))
            if controls.paused is not None:
                self.db.execute("UPDATE settings SET pause=?", ("Paused by you" if controls.paused else "",))
        if controls.paused is False:
            self.remote.resume()
        self.pump()

    def capacity(self, count):
        active = self.db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]
        if active + count > LIMIT:
            raise ValueError(f"{active} jobs are active. Add at most {LIMIT-active} more or wait for space.")

    def submit(self, batch, *, previous=None, profile_id=None):
        if batch.fictional and not batch.keep_details:
            raise ValueError(CANDIDATE_REQUIRED)
        if batch.refine and not batch.match:
            raise ValueError("Automatic corrections require Job match.")
        if batch.match and (batch.single or batch.calibration):
            raise ValueError("Job match requires Standard or Fast processing with real source evidence.")
        if batch.processing == "batch" and not batch.single:
            raise ValueError("OpenAI Batch uses Quick mode. Select Standard or Fast for separate review rounds.")
        key = batch.request_id
        # Preserve request fingerprints from before these opt-in flags existed.
        flags = ("match", "refine", "hybrid", "simulation", "tailor_overview", "fictional", "keep_details", "improve")
        omit = {k for k in flags if not getattr(batch, k)}
        payload = batch.model_dump_json(exclude=omit) + (previous["id"] if previous else "")
        if batch._manual:
            payload += batch._manual.model_dump_json()
        digest = hashlib.sha256(payload.encode()).hexdigest()
        existing = self.db.execute("SELECT fingerprint FROM batches WHERE id=?", (key,)).fetchone()
        if existing:
            if existing[0] != digest:
                raise ValueError("This request ID already belongs to another submission.")
            return key
        common = batch.model_dump(exclude={"postings", "request_id", "tailor_overview"})
        if batch._manual:
            common["manual"] = batch._manual.model_dump()
        if batch.simulation or batch.fictional:
            common["calibration"] = True
        if batch.tailor_overview or batch.simulation:
            overview = {r["id"] for r in inspect(batch.resume) if r["allowed"] in ("summary", "skills")}
            common["selected"] = sorted(overview.union(batch.selected))
        if not batch.fictional:
            Layout(batch.resume, common["selected"])
        elif fixed_details(batch.generation_source)["header"][0] != batch.candidate:
            raise ValueError("The candidate name must match the resume.")
        if previous:
            common["previous"] = previous
        now = time.time()
        folder = dates.new_folder(now, key)
        parent = self.exports / folder.split("/")[0]
        if parent.is_symlink():
            raise ValueError("The date folder must be a local directory.")
        parent.mkdir(mode=0o700, exist_ok=True)
        used = set()
        # Repeated content is informational. Only a replay of the same request
        # ID, handled above, should ever return an existing job.
        seen = set()
        if profile_id:
            seen.update(posting_digest(r[0]) for r in self.db.execute(
                "SELECT j.description FROM jobs j JOIN batch_profiles p ON p.batch=j.batch WHERE p.profile=?",
                (profile_id,)))
        with self.db:
            self.capacity(len(batch.postings))
            self.db.execute("INSERT INTO batches VALUES (?,?,?,?,?)",
                            (key, now, digest, json.dumps(common), folder))
            if profile_id:
                self.profiles.link(key, profile_id, touch=previous is None)
            for posting in batch.postings:
                stem = filename(batch.candidate, posting, used)
                info = dict(status("Waiting for a worker"), model=batch.model, processing=batch.processing,
                            bulk=len(batch.postings) > 1 or batch.processing in ("batch", "economy"),
                            effort=batch.effort, hybrid=batch.hybrid, simulation=batch.simulation or batch.fictional,
                            fictional=batch.fictional, keep_details=batch.keep_details, queued_at=now)
                fingerprint = posting_digest(posting.job)
                if fingerprint in seen:
                    info["duplicate"] = True
                seen.add(fingerprint)
                if batch.processing == "economy":
                    info["deadline"] = now + WINDOW
                if previous:
                    info.update(previous_id=previous["id"], previous_score=previous["score"])
                self.db.execute("""INSERT INTO jobs(id,batch,title,client,description,stem,state,info)
                                   VALUES (?,?,?,?,?,?,'queued',?)""",
                                (uuid4().hex, key, posting.title, posting.client, posting.job, stem,
                                 json.dumps(info)))
        self.pump()
        return key

    def row(self, key):
        row = self.db.execute("""SELECT j.*, b.common,b.folder,p.profile AS profile_id FROM jobs j
                                 JOIN batches b ON j.batch=b.id LEFT JOIN batch_profiles p ON p.batch=j.batch
                                 WHERE j.id=?""", (key,)).fetchone()
        if not row:
            raise ValueError("Job not found.")
        return row

    def job_ids(self, batch):
        """Return the submission order, even when titles repeat or workers finish out of order."""
        return [row[0] for row in self.db.execute("SELECT id FROM jobs WHERE batch=? ORDER BY rowid", (batch,))]

    def progress(self, ids, include_postings=False):
        """Only fetch the jobs visible on the generation page. Avoid sending the full history."""
        now = time.time()
        jobs = {}
        fields = ",title,client,description" if include_postings else ""
        params = ",".join("?" for _ in ids)
        rows = self.db.execute(f"""SELECT id,batch,state,started,info{fields}
                                   FROM jobs WHERE id IN ({params})""", ids)
        candidates = {}
        for row in rows:
            info = json.loads(row["info"])
            state = row["state"]
            item = dict(batch=row["batch"], state=state, score=info.get("score"))
            if info.get("duplicate"):
                item["duplicate"] = True
            if state in ACTIVE and "deadline" in info:
                item["deadline"] = info["deadline"]
            if state == "running":
                item.update(elapsed=max(0, now - row["started"]), calls=info.get("calls", 0),
                            phase=info["phase"], processing=info.get("processing"))
                if info.get("timings"):
                    item["draft_score"] = info["timings"][0].get("score")
            if include_postings:
                batch = row["batch"]
                if batch not in candidates:
                    raw = self.db.execute("SELECT common FROM batches WHERE id=?", (batch,)).fetchone()[0]
                    candidates[batch] = json.loads(raw)["candidate"]
                bulk = info.get("bulk")
                if bulk is None:
                    bulk = info.get("processing") in ("batch", "economy") or len(self.job_ids(batch)) > 1
                item.update(title=row["title"], client=row["client"], job=row["description"],
                            candidate=candidates[batch], bulk=bulk)
            jobs[row["id"]] = item
        return dict(jobs=jobs, paused=bool(self.settings()["pause"]))

    def dashboard(self):
        rows = []
        for r in self.db.execute("""SELECT j.id,j.batch,title,client,stem,state,started,ended,info,
                                    COUNT(*) OVER (PARTITION BY j.batch) AS siblings,
                                    b.folder,b.created,p.profile AS profile_id FROM jobs j JOIN batches b ON j.batch=b.id
                                    LEFT JOIN batch_profiles p ON p.batch=j.batch
                                    ORDER BY b.created DESC,j.rowid"""):
            item = dict(r)
            item.update(json.loads(item.pop("info")))
            item.pop("economy_id", None)
            item["day"] = item["folder"][:10]
            item.setdefault("model", LEGACY_ASTRA)
            item.setdefault("processing", "standard")
            # Original multi-posting jobs predate the bulk flag.
            size = item.pop("siblings")
            item.setdefault("bulk", size > 1 or item["processing"] in ("batch", "economy"))
            # Older saved jobs stored only the minimum of the three dimensions.
            target = 100 if item.get("simulation") else TARGET
            item["target_met"] = None
            if item["state"] == "done" and item.get("score") is not None:
                scores = item.get("scores")
                item["target_met"] = (all(scores.get(axis, -1) >= target for axis in AXES)
                                      if scores else item["score"] >= target)
            if item.get("changed") is False and not item.get("reason"):
                # Older jobs only recorded the decision in the full report.
                key = item["id"]
                if key not in self.legacy_reasons:
                    saved = self.db.execute("SELECT result FROM jobs WHERE id=?", (key,)).fetchone()[0]
                    self.legacy_reasons[key] = json.loads(saved or "{}").get("stop", "")
                item["reason"] = self.legacy_reasons[key]
            rows.append(display.dashboard(item))
        return dict(jobs=rows, profiles=self.profiles.summaries(), target=TARGET, now=time.time(),
                    directory=str(self.exports), unmoved=self.unmoved, **self.settings())

    def update(self, key, info):
        info["updated"] = time.time()
        with self.db:
            self.db.execute("UPDATE jobs SET info=? WHERE id=?", (json.dumps(info), key))

    def finish(self, key, state, info, message):
        info.update(phase=message, updated=time.time())
        with self.db:
            self.db.execute("DELETE FROM test_drafts WHERE job=?", (key,))
            self.db.execute("UPDATE jobs SET state=?,ended=?,info=? WHERE id=?",
                            (state, time.time(), json.dumps(info), key))

    def cancel(self, key):
        row = self.row(key)
        if row["state"] not in ACTIVE or row["result"]:
            raise ValueError("This job is already finished or saving.")
        if json.loads(row["info"]).get("group"):
            raise ValueError("Submitted OpenAI batches can only be cancelled as a group.")
        info = json.loads(row["info"])
        self.finish(key, "cancelled", info, "Cancelled")
        self.economy.cancel(key, info)
        if key in self.tasks:
            self.tasks[key].cancel()
        self.pump()

    def rerun(self, key, settings):
        row = self.row(key)
        if settings.fictional:
            if row["state"] not in ("done", *RETRYABLE):
                raise ValueError("Wait until the existing job finishes.")
            common = json.loads(row["common"])
            if not settings.keep_details or not common.get("keep_details"):
                raise ValueError(CANDIDATE_REQUIRED)
            batch = Batch(**settings.model_dump(), resume=common["resume"],
                          candidate=common["candidate"], selected=[],
                          postings=[Posting(title=row["title"], client=row["client"], job=row["description"])])
            if common.get("manual"):
                batch._manual = ManualProfile.model_validate(common["manual"])
            return self.submit(batch, previous=dict(id=key, score=json.loads(row["info"]).get("score"), writing={}),
                               profile_id=row["profile_id"])
        if row["state"] != "done" or not row["result"]:
            raise ValueError("Only completed resumes can be rerun.")
        common, result = json.loads(row["common"]), json.loads(row["result"])
        if settings.simulation and (common.get("simulation") or not result.get("calibration")):
            # Always start from the confirmed snapshot. Never copy previous fictional claims into a profile.
            source = common["resume"]
            _, duties = candidate.extract(source)
            batch = Batch(**settings.model_dump(), resume=source, candidate=common["candidate"],
                          selected=duties, postings=[Posting(title=row["title"], client=row["client"],
                                                             job=row["description"])])
            return self.submit(batch, previous=dict(id=key, score=result["after"], writing={}),
                               profile_id=row["profile_id"])
        if common.get("calibration") or result.get("calibration"):
            raise ValueError("Reuse the saved source and confirm candidate details first.")

        # Keep the original duty scope. Only an explicit overview request adds summary and skills.
        source = common["resume"]
        _, duties = candidate.extract(source)
        selected = sorted(set(duties).intersection(common["selected"]))
        if not selected:
            raise ValueError("No confirmed responsibilities were found. Use Reuse source resume and check the role headings.")
        layout = Layout(source, selected)
        edits = {e["line"]-1: e for e in result["edits"] if e["kind"] == "responsibility"}
        # Earlier wording and deductions guide the writer only. The original supplies all evidence.
        prior = dict(
            bullets=[dict(id=i, lines=[PRIVATE.sub("[contact]", s) for s in edits[i]["after"]])
                     for i in layout.slots if i in edits],
            gaps=[dict(dimension=d["dimension"], gap=PRIVATE.sub("[contact]", d["gap"])[:450])
                  for d in sorted(result["final"]["deductions"], key=lambda d: -d["points"])
                  if d["closure"] == "rewrite"][:12],
        )
        batch = Batch(**settings.model_dump(), resume=source, candidate=common["candidate"],
                      selected=selected, postings=[Posting(title=row["title"], client=row["client"],
                                                          job=row["description"])])
        return self.submit(batch, previous=dict(id=key, score=result["after"], writing=prior),
                           profile_id=row["profile_id"])

    def delete(self, key):
        row = self.row(key)
        info = json.loads(row["info"])
        group = info.get("group") if row["state"] == "running" else None
        # Preflight every tracked path. Never recursively remove a shared batch or date directory.
        folder = self.exports / row["folder"]
        if (not folder.is_relative_to(self.exports) or folder == self.exports
                or ".." in folder.parts or Path(row["stem"]).name != row["stem"]):
            raise ValueError("Invalid saved export path.")
        paths = []
        try:
            for fmt in info.get("formats", []):
                if fmt not in SUFFIX:
                    raise ValueError("Unknown saved format.")
                parent = folder / "reports" if fmt == "report" else folder
                path = parent / (row["stem"] + SUFFIX[fmt])
                if (parent.resolve() != parent or path.is_symlink()
                        or (path.exists() and not path.is_file())):
                    raise ValueError("An export path was replaced or redirected. Check the saved folder before deleting.")
                paths.append(path)
            for path in paths:
                path.unlink(missing_ok=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError("Could not finish removing the exports. Check file permissions and retry deletion.") from exc
        with self.db:
            self.db.execute("DELETE FROM test_drafts WHERE job=?", (key,))
            self.db.execute("DELETE FROM jobs WHERE id=?", (key,))
            if group:
                self.remote.detach(group)
            self.legacy_reasons.pop(key, None)
            removed = self.db.execute("""DELETE FROM batches WHERE id=?
                               AND NOT EXISTS (SELECT 1 FROM jobs WHERE batch=?)""",
                            (row["batch"], row["batch"]))
            if removed.rowcount:
                self.db.execute("DELETE FROM batch_profiles WHERE batch=?", (row["batch"],))
        if row["state"] in ACTIVE:
            self.economy.cancel(key, info)
        if key in self.tasks:
            self.tasks[key].cancel()

    def retry(self, key):
        row = self.row(key)
        if row["state"] not in RETRYABLE:
            raise ValueError("Only failed, cancelled or interrupted jobs can be retried.")
        self.capacity(1)
        previous = json.loads(row["info"])
        common = json.loads(row["common"])
        if common.get("fictional") and not common.get("keep_details"):
            raise ValueError(CANDIDATE_REQUIRED)
        info = dict(status("Waiting to retry"), model=request_model(common.get("model")),
                    processing=common.get("processing", "standard"), effort=common.get("effort"),
                    hybrid=common.get("hybrid", False), simulation=common.get("simulation", False) or common.get("fictional", False),
                    fictional=common.get("fictional", False), keep_details=common.get("keep_details", False),
                    queued_at=time.time())
        if info["processing"] == "economy":
            info["deadline"] = info["queued_at"] + WINDOW
        for field in ("bulk","duplicate","previous_id","previous_score","tokens","usd","priced_calls","input_tokens","output_tokens","cached_tokens","cache_write_tokens"):
            if field in previous:
                info[field] = previous[field]
        info["prior_calls"] = previous.get("prior_calls", 0) + previous.get("calls", 0)
        with self.db:
            self.db.execute("UPDATE jobs SET state='queued',started=NULL,ended=NULL,info=? WHERE id=?",
                            (json.dumps(info), key))
        self.pump()

    def pump(self):
        if self.closing:
            return
        config = self.settings()
        self.remote.pump(paused=bool(config["pause"]))
        self.economy.pump(paused=bool(config["pause"]))
        room = config["parallel"] - len(self.tasks)
        if config["pause"] or room <= 0:
            return
        pending = self.db.execute("SELECT id,info FROM jobs WHERE state='queued' ORDER BY rowid").fetchall()
        for row in pending:
            key = row["id"]
            info = json.loads(row["info"])
            if key in self.tasks or info.get("processing") in ("batch", "economy"):
                continue
            info.update(phase="Starting", model=request_model(info.get("model")))
            info.setdefault("processing", "standard")
            with self.db:
                self.db.execute("UPDATE jobs SET state='running',started=?,info=? WHERE id=?",
                                (time.time(), json.dumps(info), key))
            task = asyncio.create_task(self.process(key))
            self.tasks[key] = task
            task.add_done_callback(lambda done, k=key: self.release(k, done))
            room -= 1
            if room <= 0:
                break

    def release(self, key, task):
        self.tasks.pop(key, None)
        if not task.cancelled() and task.exception():
            # Pause if a local persistence failure escaped the normal error path.
            with self.db:
                self.db.execute("UPDATE settings SET pause='Local storage error. Check disk space and restart.'")
        self.pump()

    def event(self, key, info, kind, **data):
        now = time.time()
        timings = info.setdefault("timings", [])
        current = timings[-1] if timings else None
        if kind == "call":
            if current:
                current.setdefault("ended", now)
            timings.append(dict(title=data["title"], started=now, model=data.get("model", info["model"]),
                                effort=data.get("effort", info.get("effort"))))
            info.update(phase=data["title"], calls=data["number"], maximum=data["maximum"],
                        characters=0, detail="Sending request")
        elif kind == "section":
            info.update(phase=data["title"])
        elif kind in ("connected", "accepted"):
            info["detail"] = "OpenAI connected" if kind == "connected" else "OpenAI accepted the request"
        elif kind == "receiving":
            if current:
                current.setdefault("first_text", now)
            info.update(characters=data["characters"], detail="Receiving output")
            if time.time() - info["updated"] < 1:
                return
        elif kind == "checking":
            usage = data.get("usage") or {"total_tokens": data.get("tokens")}
            reported = data.get("tier")
            tier = {"default": "standard", "priority": "fast"}.get(reported, reported)
            if current:
                current.update(ended=now, tier=tier, output=usage.get("output_tokens"),
                               reasoning=(usage.get("output_tokens_details") or {}).get("reasoning_tokens"))
            cost = pricing.record(info, usage, tier=tier, model=current.get("model") if current else None)
            if current:
                current["usd"] = cost
            info.update(phase="Checking resume" if info.get("simulation") else "Checking evidence and protected lines",
                        characters=data.get("characters", 0), detail="Response received")
        if kind != "receiving":
            info["events"].append([time.time(), info["detail"] if kind in ("connected","accepted") else info["phase"]])
        self.update(key, info)

    def pause_for_api_error(self, message):
        if any(f"HTTP {code}" in message for code in (401, 403, 404, 429)):
            with self.db:
                self.db.execute("UPDATE settings SET pause=?", ("Check OpenAI access, billing or rate limits before resuming. " + message,))

    def job(self, key):
        row = self.row(key)
        common = json.loads(row["common"])
        common.pop("candidate")
        common["model"] = request_model(common.get("model"))
        processing = common.pop("processing", "standard")
        previous = common.pop("previous", None)
        manual = common.pop("manual", None)
        # Older jobs without this flag were submitted under the one-call default.
        common.setdefault("improve", False)
        job = Job(job=row["description"], **common)
        # A Batch result can arrive in a different month from its request.
        queued_at = json.loads(row["info"]).get("queued_at") or row["started"]
        if queued_at is not None:
            job._as_of = date.fromtimestamp(queued_at)
        if manual:
            job._manual = ManualProfile.model_validate(manual)
        job._fast = processing == "fast"
        if previous:
            job._previous = previous["writing"]
        return job.model_copy(update={"job": f"Target job title: {row['title']}\n{job.job}"})

    def checkpoint_test(self, key, result, info=None):
        # Keep interim drafts separate from completed results so cancellation still works.
        if info is not None and result.get("fictional") and info.get("timings"):
            info["timings"][0]["score"] = result["after"]
        with self.db:
            self.db.execute("""INSERT OR REPLACE INTO test_drafts
                               SELECT id, ? FROM jobs WHERE id=? AND state='running'""", (json.dumps(result), key))

    def restore_test(self, key, info):
        row = self.db.execute("SELECT draft FROM test_drafts WHERE job=?", (key,)).fetchone()
        if not row or self.row(key)["result"]:
            return False
        result = json.loads(row["draft"])
        self.record_result(key, info, result)
        self.save(key, info, *documents(result))
        return True

    def record_result(self, key, info, result):
        # Save the validated result before export. Recovery never needs a second paid call.
        self.pause_for_api_error(result["stop"])
        if result["stop"].startswith("Interrupted"):
            info["warning"] = result["stop"]
        if result.get("correction_warning"):
            info["warning"] = result["correction_warning"]
        if result.get("coverage_warning"):
            info["warning"] = (info.get("warning", "") + " " + result["coverage_warning"]).strip()
        info["reason"] = result["stop"]
        if "fit" in result:
            info["fit"] = result["fit"]["counts"]
        if info.get("timings"):
            info["timings"][-1].setdefault("ended", time.time())
            if result.get("fictional"):
                for number, timing in enumerate(info["timings"], 1):
                    scores = result.get("score_stages", {}).get(f"Pass {number}")
                    timing["score"] = min(scores.values()) if scores else None
                    timing["saved"] = number == result.get("saved_pass")
        info.update(phase="Saving files", detail="", score=result["after"], before=result["before"], scores=result["scores"],
                    changed=bool(result["edits"]), updated=time.time())
        with self.db:
            self.db.execute("UPDATE jobs SET result=?,info=? WHERE id=?",
                            (json.dumps(result, ensure_ascii=False), json.dumps(info), key))
            self.db.execute("DELETE FROM test_drafts WHERE job=?", (key,))

    async def complete(self, key, info, result):
        if not self.db.execute("SELECT 1 FROM jobs WHERE id=? AND state='running'", (key,)).fetchone():
            return
        self.record_result(key, info, result)
        data, warnings = await asyncio.to_thread(documents, result)
        # A shared batch can still be rendering documents when one of its jobs is deleted.
        if self.db.execute("SELECT 1 FROM jobs WHERE id=?", (key,)).fetchone():
            self.save(key, info, data, warnings)

    async def process(self, key):
        info = json.loads(self.row(key)["info"])
        try:
            options = {}
            if info.get("simulation"):
                options["checkpoint"] = lambda result: self.checkpoint_test(key, result, info)
            result = await progress.execute(self.job(key), lambda kind, **data: self.event(key, info, kind, **data),
                                            **options)
            await self.complete(key, info, result)
        except (ValueError, ServiceError) as exc:
            self.pause_for_api_error(str(exc))
            if not self.restore_test(key, info):
                self.finish(key, "failed", info, str(exc))
        except Exception:
            if not self.restore_test(key, info):
                self.finish(key, "failed", info, "Local processing failed. Check the input and available disk space.")

    def save(self, key, info, data, warnings):
        row = self.row(key)
        folder = self.exports / row["folder"]
        if info.get("warning"):
            warnings.append(info["warning"])
        if not info.get("changed") and not info.get("simulation"):
            warnings.append("Original retained. Review the report before using this file.")
        for fmt, content in data.items():
            if fmt in info["formats"]:
                continue
            parent = folder / "reports" if fmt == "report" else folder
            path = parent / (row["stem"] + SUFFIX[fmt])
            try:
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                parent.mkdir(mode=0o700, exist_ok=True)
                if not parent.resolve().is_relative_to(self.exports):
                    raise OSError("Invalid export directory")
                # Publish a complete file without replacing an existing one.
                tmp = parent / ("." + uuid4().hex)
                try:
                    with tmp.open("xb") as output:
                        output.write(content)
                    os.link(tmp, path)
                finally:
                    tmp.unlink(missing_ok=True)
                info["formats"].append(fmt)
                self.update(key, info)
            except OSError:
                warnings.append(f"Could not save {fmt}. Check the export folder and disk space.")
        info["warning"] = " ".join(warnings)
        self.finish(key, "done", info, "Review needed" if warnings else "Ready for review")

    def file(self, key, fmt):
        return self.export_path(self.row(key), fmt)

    def export_path(self, row, fmt):
        if fmt not in SUFFIX or fmt not in json.loads(row["info"])["formats"]:
            raise ValueError("This format is unavailable.")
        path = self.exports / row["folder"] / ("reports" if fmt == "report" else "") / (row["stem"] + SUFFIX[fmt])
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(self.exports):
            raise ValueError("The saved file is missing or has moved.")
        return path

    def download(self, key, fmt):
        row = self.row(key)
        path = self.export_path(row, fmt)
        corrected = display.corrected_resume(json.loads(row["result"])) if row["result"] else None
        return SavedExport(path, fmt, corrected)

    def archive(self, keys, fmt):
        if fmt not in SUFFIX and fmt != "all":
            raise ValueError("Unknown download format.")
        entries = []
        for key in dict.fromkeys(keys):
            row = self.row(key)
            corrected = display.corrected_resume(json.loads(row["result"])) if row["result"] else None
            for ext in json.loads(row["info"])["formats"]:
                if fmt in ("all", ext):
                    path = self.export_path(row, ext)
                    parent = display.folder(row["folder"])
                    if ext == "report":
                        parent += "/reports"
                    name = parent + "/" + display.stem(row["stem"]) + SUFFIX[ext]
                    entries.append((SavedExport(path, ext, corrected), name))
        if not entries:
            raise ValueError("No matching exports are ready.")
        return entries

    async def close(self):
        self.closing = True
        await self.economy.close()
        await self.remote.close()
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.recover()
        self.db.close()
        self.owner.close()


@dataclass(frozen=True)
class SavedExport:
    path: Path
    fmt: str
    corrected: str | None

    def replacement(self):
        """Return a corrected copy when needed. None streams the original file as is."""
        if self.fmt == "report":
            return display.text_bytes(self.path, is_report=True)
        if self.corrected is None:
            return None
        if self.fmt == "txt":
            return display.text_bytes(self.path)
        if self.fmt == "docx":
            return files.word(self.corrected)
        if self.fmt == "pdf":
            with PDF_LOCK:
                return files.pdf(self.corrected)
        return None


def compress(entries):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for source, name in entries:
            data = source.replacement()
            if data is None:
                archive.write(source.path, name)
            else:
                archive.writestr(name, data)
    return out.getvalue()
