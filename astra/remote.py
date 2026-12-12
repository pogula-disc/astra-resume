"""Optional OpenAI Batch transport for independent single-pass rewrites.

One local group maps to one provider batch. A committed submission marker
precedes the billable POST. If its reply is lost, only read operations follow.
"""
import asyncio
import json
import os
import re
import time
from uuid import uuid4

import httpx

from . import pricing
from .engine import workflow
from .model import LEGACY_ASTRA, ServiceError, parse, request_model, request_parts, check_status

API = "https://api.openai.com/v1"
POLL = 60
TERMINAL = {"completed", "failed", "expired", "cancelled"}
SCHEMA = """CREATE TABLE IF NOT EXISTS remote_groups (
  id TEXT PRIMARY KEY, phase TEXT, input_id TEXT, remote_id TEXT,
  cancel INTEGER DEFAULT 0, created REAL, misses INTEGER DEFAULT 0
)"""


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", value):
        raise ValueError("Invalid provider identifier.")
    return value


def steps_for(job):
    if not job.single:
        raise ValueError("Batch processing requires Quick mode.")
    return workflow(job.generation_source, job.job, job.selected, job.rounds, job.calibration, True, job._previous,
                    fictional=job.fictional, keep_details=job.keep_details, improve=False, as_of=job._as_of)


def request_line(key, job):
    steps = steps_for(job)
    try:
        _, schema, instructions, data = next(steps)
        body, _ = request_parts(schema, instructions, data, job.effort, job.model, cache=False)
        return json.dumps(dict(custom_id=key, method="POST", url="/v1/responses", body=body),
                          ensure_ascii=False, separators=(",", ":"))
    finally:
        steps.close()


def validated(job, body):
    # A provider batch accepted before the candidate requirement can still return results.
    if job.fictional and not job.keep_details:
        from .fictional import example_steps
        steps = example_steps(job.job)
    else:
        steps = steps_for(job)
    try:
        _, schema, _, _ = next(steps)
        try:
            steps.send(parse(schema, body))
        except StopIteration as finished:
            return finished.value
        raise ValueError("Unexpected follow-up request.")
    finally:
        steps.close()


def safe_code(data):
    code = (data or {}).get("code")
    return code if isinstance(code, str) and re.fullmatch(r"[a-zA-Z_0-9-]{1,80}", code) else "unknown_error"


class RemoteBatches:
    def __init__(self, queue):
        self.q = queue
        self.db = queue.db
        self.db.execute(SCHEMA)
        self.tasks = {}
        self.wakes = {}

    def group(self, gid):
        return self.db.execute("SELECT * FROM remote_groups WHERE id=?", (gid,)).fetchone()

    def members(self, gid):
        rows = self.db.execute("SELECT id,info FROM jobs WHERE state='running' AND result IS NULL")
        return {key: info for key, raw in rows if (info := json.loads(raw)).get("group") == gid}

    def set_phase(self, gid, phase, **fields):
        if not fields.keys() <= {"remote_id","input_id","misses"}:
            raise ValueError("Unknown remote state.")
        columns = "".join(", " + name + "=?" for name in fields)
        with self.db:
            self.db.execute("UPDATE remote_groups SET phase=?" + columns + " WHERE id=?",
                            (phase, *fields.values(), gid))

    def announce(self, gid, phase, detail=""):
        group = self.group(gid)
        for key, info in self.members(gid).items():
            if group["phase"] == "new":
                info["model"] = request_model(info.get("model"))
            if info["phase"] != phase:
                info["events"] = (info["events"] + [[time.time(), phase]])[-40:]
            info.update(phase=phase, detail=detail, remote_id=group["remote_id"],
                        cancelling=bool(group["cancel"]), calls=int(bool(group["remote_id"])), maximum=1)
            self.q.update(key, info)

    def end(self, gid, state, message):
        for key, info in self.members(gid).items():
            self.q.finish(key, state, info, message)
        self.set_phase(gid, "done")

    def pump(self, paused):
        if not paused:
            pending = {}
            for key, batch, raw in self.db.execute("SELECT id,batch,info FROM jobs WHERE state='queued' ORDER BY rowid"):
                info = json.loads(raw)
                if info.get("processing") == "batch":
                    pending.setdefault(batch, []).append((key,info))
            for rows in pending.values():
                gid, now = uuid4().hex, time.time()
                with self.db:
                    self.db.execute("INSERT INTO remote_groups(id,phase,created) VALUES (?,'new',?)", (gid,now))
                    for key, info in rows:
                        info.update(group=gid, phase="Preparing OpenAI Batch", updated=now)
                        self.db.execute("UPDATE jobs SET state='running',started=?,info=? WHERE id=?",
                                        (now,json.dumps(info),key))
        for (gid,) in self.db.execute("SELECT id FROM remote_groups WHERE phase!='done'").fetchall():
            if gid not in self.tasks:
                self.wakes[gid] = asyncio.Event()
                self.tasks[gid] = asyncio.create_task(self.watch(gid))

    def resume(self):
        for gid, wake in self.wakes.items():
            if self.group(gid)["phase"] in ("new", "uploaded"):
                wake.set()

    def cancel(self, key):
        row = self.q.row(key)
        gid = json.loads(row["info"]).get("group")
        if row["state"] != "running" or not gid or row["result"]:
            raise ValueError("This job has no active OpenAI batch.")
        with self.db:
            self.db.execute("UPDATE remote_groups SET cancel=1 WHERE id=?", (gid,))
        self.announce(gid, "Cancellation requested for the entire OpenAI batch")
        if gid in self.wakes:
            self.wakes[gid].set()

    def detach(self, gid):
        """Called inside the job deletion transaction. Never cancel a sibling's work."""
        group = self.group(gid)
        if not group or group["phase"] == "done":
            return
        remaining = self.members(gid)
        if group["phase"] in ("new", "uploaded"):
            # An uploaded input may still include the removed job. Rebuild before billing.
            self.db.execute("UPDATE remote_groups SET phase=?, input_id=NULL WHERE id=?",
                            ("new" if remaining else "done", gid))
        elif not remaining:
            # Keep the submission marker so an in-flight POST can be reconciled safely.
            self.db.execute("UPDATE remote_groups SET cancel=1 WHERE id=?", (gid,))
        if gid in self.wakes:
            self.wakes[gid].set()

    async def close(self):
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def watch(self, gid):
        try:
            while self.group(gid)["phase"] != "done":
                self.wakes[gid].clear()
                try:
                    key = os.getenv("OPENAI_API_KEY","").strip()
                    group = self.group(gid)
                    if group["cancel"] and group["phase"] in ("new", "uploaded"):
                        self.end(gid, "cancelled", "Cancelled before remote submission")
                    elif not key:
                        self.announce(gid, "Restore the API key and restart to sync this batch")
                    else:
                        async with httpx.AsyncClient(base_url=API+"/", timeout=httpx.Timeout(180,connect=15),
                                                    headers={"Authorization":"Bearer "+key}) as client:
                            await self.advance(client, gid)
                except httpx.HTTPStatusError as exc:
                    code = exc.response.status_code
                    group = self.group(gid)
                    if code in (401,403,429):
                        self.q.pause_for_api_error(f"HTTP {code}")
                    if group["phase"] in ("new","uploaded") and 400 <= code < 500:
                        self.end(gid, "failed", f"Batch upload rejected (HTTP {code}). Check Files and Batches access.")
                    elif code == 404 and group["remote_id"]:
                        self.end(gid, "interrupted", "OpenAI batch or output file unavailable. Check project and expiry before retrying.")
                    else:
                        self.announce(gid, f"OpenAI HTTP {code}. Checking again in one minute.")
                except (httpx.HTTPError, ValueError, KeyError, TypeError, ServiceError):
                    self.announce(gid, "Waiting to reconnect or verify the OpenAI batch", "Next check in one minute")
                if self.group(gid)["phase"] != "done":
                    try:
                        await asyncio.wait_for(self.wakes[gid].wait(), POLL)
                    except asyncio.TimeoutError:
                        pass
        except Exception:
            self.announce(gid, "Batch sync interrupted. Restart the app to reconnect.")
        finally:
            self.tasks.pop(gid, None)
            self.wakes.pop(gid, None)

    async def advance(self, client, gid):
        group = self.group(gid)
        members = self.members(gid)
        if not members and not (group["cancel"] and group["phase"] in ("submitting", "submitted")):
            self.set_phase(gid, "done")
            return
        if group["phase"] in ("new","uploaded"):
            if group["cancel"]:
                self.end(gid, "cancelled", "Cancelled before remote submission")
                return
            if self.q.settings()["pause"]:
                self.announce(gid, "Waiting for queue to resume")
                return
            # Only rebuild files that have never reached the billable submission step.
            if group["phase"] == "uploaded" and any(i.get("model") == LEGACY_ASTRA for i in members.values()):
                self.set_phase(gid, "new", input_id=None)
                group = self.group(gid)
        if group["phase"] == "new":
            self.announce(gid, "Uploading the OpenAI Batch input")
            try:
                lines = [request_line(key, self.q.job(key)) for key in members]
            except (ValueError, ServiceError):
                self.end(gid, "failed", "Could not prepare Batch input. Check the selected resume lines and settings.")
                return
            data = ("\n".join(lines)+"\n").encode()
            if len(data) > 200_000_000:
                self.end(gid, "failed", "Input exceeds the Batch file limit. Split the postings.")
                return
            response = await client.post("files", data={"purpose":"batch","expires_after[anchor]":"created_at",
                                                       "expires_after[seconds]":"172800"},
                                         files={"file":("requests.jsonl",data,"application/jsonl")})
            if members.keys() != self.members(gid).keys():
                # Deletion raced the upload. detach already woke this worker.
                return
            response.raise_for_status()
            self.set_phase(gid, "uploaded", input_id=identifier(response.json()["id"]))
            group = self.group(gid)
            if group["cancel"] or self.q.settings()["pause"]:
                self.wakes[gid].set()
                return
        if group["phase"] == "uploaded":
            self.set_phase(gid, "submitting")
            self.announce(gid, "Submitting OpenAI Batch")
            response = await client.post("batches", json={
                "input_file_id":group["input_id"], "endpoint":"/v1/responses", "completion_window":"24h",
                "metadata":{"astra_group":gid},
                "output_expires_after":{"anchor":"created_at","seconds":604800}})
            if 400 <= response.status_code < 500 and response.status_code != 408:
                code = response.status_code
                self.q.pause_for_api_error(f"HTTP {code}")
                self.end(gid, "failed", f"OpenAI rejected Batch creation (HTTP {code}). Check model and Batch permissions.")
                return
            response.raise_for_status()
            remote = response.json()
            self.set_phase(gid, "submitted", remote_id=identifier(remote["id"]))
        elif group["phase"] == "submitting":
            # The POST may have succeeded even if its response was lost. Never replay it.
            remote = await self.find_submission(client, gid, group["input_id"])
            if remote is None:
                misses = group["misses"] + 1
                if misses >= 5:
                    self.end(gid, "interrupted", "Submission unconfirmed. Check OpenAI Batches for input "+
                             group["input_id"]+" before a paid retry.")
                else:
                    self.set_phase(gid, "submitting", misses=misses)
                    self.announce(gid, "Verifying an uncertain submission. No automatic resubmission.")
                return
            self.set_phase(gid, "submitted", remote_id=identifier(remote["id"]))
        else:
            response = await client.get("batches/"+identifier(group["remote_id"]))
            response.raise_for_status()
            remote = response.json()

        group = self.group(gid)
        if group["cancel"] and remote["status"] not in TERMINAL | {"cancelling"}:
            response = await client.post("batches/"+identifier(group["remote_id"])+"/cancel")
            response.raise_for_status()
            remote = response.json()
        state = remote["status"]
        if state in TERMINAL | {"cancelling"} and not self.members(gid):
            self.set_phase(gid, "done")
            return
        counts = remote.get("request_counts") or {}
        detail = f"{counts.get('completed',0)} completed · {counts.get('failed',0)} failed across this OpenAI batch"
        self.announce(gid, "OpenAI Batch · "+state.replace("_"," "), detail)
        if state in TERMINAL:
            await self.collect(client, gid, remote)

    async def find_submission(self, client, gid, input_id):
        params = {"limit":100}
        while True:
            response = await client.get("batches",params=params)
            response.raise_for_status()
            page = response.json()
            for remote in page["data"]:
                if (remote.get("metadata") or {}).get("astra_group")==gid and remote.get("input_file_id")==input_id:
                    return remote
            if not page.get("has_more") or not page.get("last_id"):
                return None
            params["after"] = page["last_id"]

    async def collect(self, client, gid, remote):
        # Output ordering is unspecified. A completed job is excluded on every subsequent sync.
        pending = self.members(gid)
        for field in ("output_file_id","error_file_id"):
            if not remote.get(field):
                continue
            path = "files/"+identifier(remote[field])+"/content"
            async with client.stream("GET",path) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    key = record.get("custom_id") if isinstance(record,dict) else None
                    if not isinstance(key,str) or key not in pending:
                        continue
                    info = pending.pop(key)
                    try:
                        item = record.get("response") or {}
                        if record.get("error") or not item:
                            raise ServiceError("Batch request failed · "+safe_code(record.get("error")))
                        body = item.get("body") or {}
                        pricing.record(info, body.get("usage") or {})
                        check_status(item["status_code"])
                        result = validated(self.q.job(key),body)
                    except (ServiceError, ValueError, TypeError, KeyError, AttributeError) as exc:
                        reason = str(exc) if isinstance(exc,ServiceError) else "Invalid or unverified Batch result."
                        self.q.finish(key,"cancelled" if remote["status"]=="cancelled" else "failed",info,reason)
                    else:
                        await self.q.complete(key,info,result)
        errors = (remote.get("errors") or {}).get("data") or []
        reason = "OpenAI Batch "+remote["status"]+" without a usable result for this posting."
        if errors:
            reason += " "+safe_code(errors[0])
        self.end(gid,"cancelled" if remote["status"]=="cancelled" else "failed",reason)
