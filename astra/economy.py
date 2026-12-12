"""Two-hour background drafts with an immediate, time-bounded Standard correction."""
import asyncio
import json
import os
import re
import time

import httpx

from . import model
from .fictional import generate
from .model import InvalidOutput, ServiceError
from .progress import CALL_TIMEOUT

WINDOW = 2 * 60 * 60
POLL = 12
EXPIRED = "The two-hour Economy deadline was reached."
UNCERTAIN = "Could not confirm the background submission. Check OpenAI usage before retrying."


def headers():
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise ServiceError("Restore the API key to retrieve this background request.")
    return {"Authorization": "Bearer " + key}


def response_url(response_id):
    if not isinstance(response_id, str) or not re.fullmatch(r"resp_[A-Za-z0-9_-]+", response_id):
        raise ServiceError(UNCERTAIN)
    return model.URL + "/" + response_id


async def cancel_request(client, response_id):
    try:
        await client.post(response_url(response_id) + "/cancel", headers=headers(), timeout=10)
    except (httpx.HTTPError, ServiceError):
        # The user may have removed the job. Never repeat a generation to recover it.
        pass


class Economy:
    def __init__(self, queue):
        self.q = queue
        self.tasks = {}
        self.submitting = set()
        self.cancellations = set()
        self.slots = asyncio.Semaphore(4)
        self.timer = None
        self.client = None

    def pump(self, paused):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        wake = None
        rows = self.q.db.execute("SELECT id,state,info FROM jobs WHERE state IN ('queued','running')").fetchall()
        for key, state, raw in rows:
            if key in self.tasks:
                continue
            info = json.loads(raw)
            if info.get("processing") != "economy":
                continue
            remaining = info["deadline"] - time.time()
            if state == "queued" and remaining <= 0:
                self.q.finish(key, "failed", info, EXPIRED + " No request was sent.")
                continue
            if state == "queued" and paused:
                wake = remaining if wake is None else min(wake, remaining)
                continue
            task = asyncio.create_task(self.run(key, info))
            self.tasks[key] = task
            task.add_done_callback(lambda done, k=key: self.release(k, done))
        if wake is not None:
            self.timer = asyncio.get_running_loop().call_later(wake, self.q.pump)

    def release(self, key, task):
        self.tasks.pop(key, None)
        if not task.cancelled() and task.exception():
            with self.q.db:
                self.q.db.execute("UPDATE settings SET pause='Local storage error. Check disk space and restart.'")
            return
        self.q.pump()

    def stop_remote(self, info):
        if info.get("economy_id") and info.get("calls") == 1 and not info["timings"][0].get("ended"):
            task = asyncio.create_task(cancel_request(self.connection(), info["economy_id"]))
            self.cancellations.add(task)
            task.add_done_callback(self.cancellations.discard)

    def cancel(self, key, info):
        # If the creation POST is in flight, collect its ID and cancel on arrival.
        if key in self.tasks and key not in self.submitting:
            self.tasks[key].cancel()
        self.stop_remote(info)

    async def close(self):
        if self.timer:
            self.timer.cancel()
        tasks = list(self.tasks.values())
        for key, task in self.tasks.items():
            if key not in self.submitting:
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*self.cancellations, return_exceptions=True)
        if self.client:
            await self.client.aclose()

    def running(self, key):
        return self.q.db.execute("SELECT 1 FROM jobs WHERE id=? AND state='running'", (key,)).fetchone()

    def connection(self):
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=httpx.Timeout(CALL_TIMEOUT, connect=15))
        return self.client

    def phase(self, key, info, phase):
        if phase != info["phase"]:
            info.update(phase=phase, detail="")
            info["events"] = (info["events"] + [[time.time(), phase]])[-40:]
            self.q.update(key, info)

    async def start(self, client, key, info, job, step):
        title, schema, instructions, data = step
        # Bound concurrent POSTs, never hold a submission slot while polling.
        async with self.slots:
            if self.q.closing or self.q.settings()["pause"]:
                raise asyncio.CancelledError
            if time.time() >= info["deadline"]:
                raise TimeoutError
            with self.q.db:
                self.q.db.execute("UPDATE jobs SET state='running',started=? WHERE id=?", (time.time(), key))
            body, auth = model.request_parts(schema, instructions, data, job.effort, job.model)
            body.update(background=True, service_tier="default", background_options={"completion_window": "2h"})
            self.q.event(key, info, "call", number=1, maximum=2, title=title, model=job.model, effort=job.effort)
            self.submitting.add(key)
            try:
                response = await client.post(model.URL, headers=auth, json=body, timeout=30)
                model.check_status(response.status_code)
                result = response.json()
                response_url(result.get("id"))
                info["economy_id"] = result["id"]
            except (httpx.HTTPError, ValueError, AttributeError):
                raise ServiceError(UNCERTAIN) from None
            finally:
                self.submitting.discard(key)
            if not self.running(key):
                self.stop_remote(info)
                raise asyncio.CancelledError
            self.phase(key, info, "Economy request accepted")
            if self.q.closing:
                raise asyncio.CancelledError
            return result

    async def retrieve(self, client, key, info, result):
        url = response_url(info["economy_id"])
        while result is None or result.get("status") in ("queued", "in_progress"):
            if result is not None:
                phase = "Waiting for OpenAI" if result["status"] == "queued" else "Writing in the background"
                self.phase(key, info, phase)
                await asyncio.sleep(min(POLL, max(1, (info["deadline"] - time.time()) / 2)))
            if time.time() >= info["deadline"]:
                raise TimeoutError
            try:
                if not os.getenv("OPENAI_API_KEY", "").strip():
                    self.phase(key, info, "Restore the API key and restart to retrieve this resume")
                    await asyncio.sleep(POLL)
                    result = None
                    continue
                response = await client.get(url, headers=headers(), timeout=20)
                if response.status_code in (408, 429) or response.status_code >= 500:
                    raise ValueError
                model.check_status(response.status_code)
                result = response.json()
                if not isinstance(result, dict) or result.get("id") != info["economy_id"]:
                    raise ValueError
            except (ValueError, httpx.HTTPError):
                self.phase(key, info, "Reconnecting to the same Economy request")
                await asyncio.sleep(POLL)
                result = None
        return result

    async def generate(self, client, key, info):
        job = self.q.job(key)
        steps = generate(job.generation_source, job.job, keep_details=True, improve=True, as_of=job._as_of,
                         checkpoint=lambda result: self.q.checkpoint_test(key, result, info))
        try:
            step = next(steps)
            result = None
            remaining = info["deadline"] - time.time()
            if remaining <= 0:
                raise TimeoutError
            async with asyncio.timeout(remaining):
                if not info.get("economy_id"):
                    result = await self.start(client, key, info, job, step)
                result = await self.retrieve(client, key, info, result)
            if not info["timings"][0].get("ended"):
                self.q.event(key, info, "checking", usage=result.get("usage") or {}, tier="economy")
            try:
                answer = model.parse(step[1], result)
            except InvalidOutput as exc:
                correction = steps.throw(exc)
            else:
                correction = steps.send(answer)
            # Each draft can start its correction immediately. No group barrier
            # and no second discounted window, even for a schema repair.
            title, schema, instructions, data = correction
            if time.time() >= info["deadline"]:
                steps.throw(ServiceError(EXPIRED))
            self.q.event(key, info, "call", number=2, maximum=2, title=title + " · Standard",
                         model=job.model, effort=job.effort)

            def emit(kind, **values):
                if kind == "checking" and not values.get("tier"):
                    values["tier"] = "standard"
                self.q.event(key, info, kind, **values)

            try:
                remaining = info["deadline"] - time.time()
                if remaining <= 0:
                    raise TimeoutError
                async with asyncio.timeout(min(remaining, CALL_TIMEOUT)):
                    answer = await model.stream_ask(client, schema, instructions, data, job.effort, emit, job.model)
            except TimeoutError:
                steps.throw(ServiceError(EXPIRED if remaining <= CALL_TIMEOUT else "Standard correction timed out."))
            except ServiceError as exc:
                steps.throw(exc)
            else:
                steps.send(answer)
            raise ServiceError("Unexpected third request.")
        except StopIteration as done:
            return done.value
        finally:
            steps.close()

    async def run(self, key, info):
        try:
            result = await self.generate(self.connection(), key, info)
            await self.q.complete(key, info, result)
            return
        except TimeoutError:
            self.stop_remote(info)
            message = EXPIRED
        except (ServiceError, ValueError) as exc:
            message = str(exc)
        except Exception:
            message = "Economy processing failed. Check the request and local storage."
        row = self.q.db.execute("SELECT info FROM jobs WHERE id=? AND state IN ('queued','running')", (key,)).fetchone()
        if row and json.loads(row["info"])["queued_at"] == info["queued_at"]:
            self.q.pause_for_api_error(message)
            if not self.q.restore_test(key, info):
                self.q.finish(key, "failed", info, message)
