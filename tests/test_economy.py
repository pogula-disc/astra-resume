"""Offline provider and clock tests for the batch-only Economy workflow."""
import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import httpx

from astra import economy, fictional
from astra.batches import Batch, Controls
from astra.queue import Queue
from tests.test_live import frame
from tests.test_queue import payload, until


def submission(count=1):
    return Batch(**payload(count), generated=True, keep_details=True, processing="economy")


def completed(response_id, *, corrected=False, invalid=False):
    answer = fictional.example_answer()
    if corrected:
        answer.review.deductions = []
        answer.summary = "Python engineer specializing in card payments. " + answer.summary
    content = '{"unknown":"discard_me"}' if invalid else answer.model_dump_json()
    return dict(id=response_id, status="completed", service_tier="default",
                usage=dict(input_tokens=4000, output_tokens=3000, total_tokens=7000),
                output=[dict(type="message", content=[dict(type="output_text", text=content)])])


class EconomyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="offline"))
        self.enterContext(patch.object(economy, "POLL", .01))
        factory = httpx.AsyncClient
        self.enterContext(patch.object(httpx, "AsyncClient", side_effect=lambda **kw:
            factory(transport=httpx.MockTransport(self.respond), **kw)))
        self.posts, self.gets, self.corrections, self.cancelled = [], [], [], []
        self.pending = set()
        self.submission_gate = None
        self.lost_reply = False
        self.invalid = self.delay = self.perfect = self.transient = False
        self.q = Queue(self.home)

    async def asyncTearDown(self):
        await self.q.close()

    async def respond(self, request):
        path = request.url.path
        if path.endswith("/cancel"):
            self.cancelled.append(path.split("/")[-2])
            return httpx.Response(200, json={})
        if request.method == "GET":
            key = path.split("/")[-1]
            self.gets.append(key)
            if self.transient:
                self.transient = False
                return httpx.Response(503)
            if key in self.pending:
                return httpx.Response(200, json=dict(id=key, status="in_progress"))
            return httpx.Response(200, json=completed(key, corrected=self.perfect, invalid=self.invalid))
        body = json.loads(request.content)
        if body.get("background"):
            self.posts.append(body)
            if self.submission_gate:
                await self.submission_gate.wait()
            if self.lost_reply:
                raise httpx.ReadTimeout("lost submission response")
            return httpx.Response(200, json=dict(id="resp_" + str(len(self.posts)), status="queued"))
        self.corrections.append(body)
        if self.delay:
            await asyncio.sleep(20)
        result = completed("resp_next", corrected=True)
        return httpx.Response(200, content=frame("response.completed", response=result))

    def submit(self, batch=None):
        return self.q.job_ids(self.q.submit(batch or submission()))

    def info(self, key):
        return json.loads(self.q.row(key)["info"])

    async def idle(self):
        await until(lambda: not self.q.economy.tasks and not self.q.economy.cancellations)

    async def test_correction_starts_while_sibling_pending_and_uses_standard_rates(self):
        self.pending.add("resp_2")
        first, second = self.submit(submission(2))
        await until(lambda: self.q.row(first)["state"] == "done")
        self.assertEqual(self.q.row(second)["state"], "running")
        draft, other = self.posts
        self.assertEqual(draft["model"], "gpt-6.3-astra")
        self.assertEqual(draft["reasoning"]["effort"], "low")
        self.assertEqual(draft["background_options"], {"completion_window":"2h"})
        self.assertFalse(draft.get("stream") or draft["store"])
        self.assertEqual(draft["service_tier"], "default")
        self.assertEqual(draft["input"][:2], other["input"][:2])
        self.assertNotEqual(draft["input"][2], other["input"][2])
        correction, = self.corrections
        self.assertEqual(correction["service_tier"], "default")
        self.assertTrue(correction["stream"])
        self.assertNotIn("background_options", correction)
        self.assertIn("previous_test", correction["input"][-1]["content"][0]["text"])
        saved = self.info(first)
        self.assertEqual([t["tier"] for t in saved["timings"]], ["economy", "standard"])
        self.assertEqual([t["usd"] for t in saved["timings"]], [.1064, .152])
        self.assertEqual((saved["score"], saved["usd"]), (100, .2584))
        self.assertTrue(self.q.file(first, "pdf").is_file())
        self.assertNotIn("economy_id", str(self.q.dashboard()))
        self.q.cancel(second)
        await self.idle()
        self.assertEqual(self.cancelled, ["resp_2"])

    async def test_sixty_separate_requests_even_for_repeated_postings(self):
        self.pending = {"resp_" + str(i) for i in range(1, 61)}
        batch = submission(60)
        batch.postings[1].job = "BUILD   APIs for\nposting 0"
        self.q.configure(Controls(parallel=1))
        keys = self.submit(batch)
        self.assertEqual(keys, self.submit(batch))
        await until(lambda: len(self.posts) == 60)
        self.assertEqual(len({self.info(k)["economy_id"] for k in keys}), 60)
        self.assertEqual(len({self.info(k)["deadline"] for k in keys}), 1)
        info = self.info(keys[0])
        self.assertEqual(info["deadline"] - info["queued_at"], 7200)
        items = self.q.progress(keys)["jobs"]
        self.assertEqual([key for key in keys if items[key].get("duplicate")], keys[1:2])
        self.assertEqual(items[keys[1]]["deadline"], info["deadline"])
        self.assertFalse(any("previous_test" in p["input"][-1]["content"][0]["text"] for p in self.posts))
        self.q.delete(keys[0])
        await until(lambda: bool(self.cancelled))
        self.assertEqual(self.cancelled, ["resp_1"])
        self.assertEqual(self.q.row(keys[1])["state"], "running")

    async def test_resume_polling_on_restart_and_temporary_errors_without_reposting(self):
        self.pending.add("resp_1")
        key, = self.submit()
        await until(lambda: self.gets)
        deadline = self.info(key)["deadline"]
        await self.q.close()
        self.pending.clear()
        self.transient = self.perfect = True
        self.q = Queue(self.home)
        self.q.pump()
        await self.idle()
        self.assertEqual(len(self.posts), 1)
        self.assertGreaterEqual(len(self.gets), 3)
        self.assertEqual(set(self.gets), {"resp_1"})
        self.assertFalse(self.corrections or self.cancelled)
        self.assertEqual(self.info(key)["score"], 100)
        self.assertEqual(self.info(key)["deadline"], deadline)

    async def test_invalid_draft_repaired_without_echoing_bad_data(self):
        self.invalid = True
        key, = self.submit()
        await self.idle()
        correction, = self.corrections
        self.assertIn("repair", correction["input"][-1]["content"][0]["text"])
        self.assertNotIn("discard_me", str(correction))
        self.assertEqual(self.info(key)["score"], 100)

    async def test_correction_deadline_keeps_valid_first_draft(self):
        self.delay = True
        with patch("astra.queue.WINDOW", .45):
            key, = self.submit()
        await self.idle()
        info = self.info(key)
        self.assertEqual((self.q.row(key)["state"], info["score"], info["calls"]), ("done", 95, 2))
        self.assertIn(economy.EXPIRED, info["reason"])
        self.assertFalse(self.cancelled)
        self.assertTrue(self.q.file(key, "docx").exists())

    async def test_unfinished_draft_cancelled_at_deadline_retry_is_fresh(self):
        self.pending.add("resp_1")
        with patch("astra.queue.WINDOW", .25):
            key, = self.submit()
        await self.idle()
        self.assertEqual(self.q.row(key)["state"], "failed")
        self.assertEqual(self.info(key)["phase"], economy.EXPIRED)
        self.assertEqual(self.cancelled, ["resp_1"])
        self.assertFalse(self.corrections)
        self.perfect = True
        self.q.retry(key)
        await self.idle()
        self.assertEqual(self.info(key)["economy_id"], "resp_2")
        self.assertEqual(self.info(key)["score"], 100)

    async def test_pause_does_not_extend_deadline_or_send_expired_work(self):
        self.q.configure(Controls(paused=True))
        with patch("astra.queue.WINDOW", .05):
            key, = self.submit()
        await until(lambda: self.q.row(key)["state"] == "failed")
        self.q.configure(Controls(paused=False))
        self.assertFalse(self.posts)
        self.assertIn("No request was sent", self.info(key)["phase"])

    async def test_cancel_during_post_cancels_only_the_late_response(self):
        self.submission_gate = asyncio.Event()
        key, = self.submit()
        await until(lambda: self.posts)
        self.q.cancel(key)
        self.submission_gate.set()
        await self.idle()
        self.assertEqual(self.q.row(key)["state"], "cancelled")
        self.assertEqual(self.cancelled, ["resp_1"])
        self.assertFalse(self.gets or self.corrections)

    async def test_lost_creation_reply_never_triggers_paid_fallback(self):
        self.lost_reply = True
        key, = self.submit()
        await self.idle()
        self.assertEqual(self.info(key)["phase"], economy.UNCERTAIN)
        self.assertEqual(len(self.posts), 1)
        self.assertFalse(self.gets or self.corrections)

    async def test_upgrade_stops_unsubmitted_legacy_work(self):
        self.q.configure(Controls(paused=True))
        key, = self.submit(Batch(**payload(), generated=True, keep_details=True, processing="batch"))
        self.q.retire_old_submissions()
        self.q.configure(Controls(paused=False))
        self.assertEqual(self.q.row(key)["state"], "interrupted")
        self.assertIn("never submitted", self.info(key)["phase"])
        self.assertFalse(self.q.remote.tasks or self.posts)
