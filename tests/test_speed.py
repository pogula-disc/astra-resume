import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from astra import pricing, progress
from astra.batches import Batch, Rerun
from astra.fictional import example_answer
from astra.model import compact_versions
from astra.queue import Queue
from astra.remote import request_line
from tests.test_corrections import fixes, verified
from tests.test_live import frame
from tests.test_matching import JD, rewrite
from tests.test_queue import payload, until


def expand(base, changes):
    by_id = {b["id"]: b for b in changes}
    return [by_id.get(b["id"], b) for b in base]


class Payloads(unittest.TestCase):
    def test_compact_versions_restore_exact_text_including_reversions(self):
        source = [dict(id=i, lines=[str(i)]) for i in range(20)]
        draft = source[:10] + [dict(id=10, lines=["new text"])] + source[11:]
        data = dict(original=source, candidate=draft, retained=source)
        instructions, wire = compact_versions("Check", data)
        self.assertIn("omitted block", instructions)
        self.assertLess(len(json.dumps(wire)), len(json.dumps(data)))
        self.assertEqual(expand(source, wire["candidate"]), draft)
        self.assertEqual(expand(draft, wire["retained"]), source)
        self.assertEqual(data["candidate"], draft)
        self.assertEqual(compact_versions("", dict(original=source, candidate=source))[1]["candidate"], [])
        different_ids = dict(original=source, candidate=draft[1:])
        self.assertEqual(compact_versions("", different_ids), ("", different_ids))

    def test_fast_cost_includes_cache_and_reasoning_once(self):
        usage = dict(input_tokens=4000, output_tokens=3000, output_tokens_details=dict(reasoning_tokens=2000),
                     input_tokens_details=dict(cached_tokens=500, cache_write_tokens=200))
        for model in pricing.RATES:
            self.assertAlmostEqual(pricing.estimate(model, "fast", usage),
                                   2 * pricing.estimate(model, "standard", usage))


class SpeedQueue(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.queue = Queue(home)
        self.addAsyncCleanup(self.queue.close)
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="offline-test"))
        self.requests = []
        self.replies = []
        make = httpx.AsyncClient
        self.enterContext(patch.object(progress.httpx, "AsyncClient", side_effect=lambda **kw: make(
            transport=httpx.MockTransport(self.respond), **kw)))

    def respond(self, request):
        self.requests.append(json.loads(request.content))
        tier, answer = self.replies.pop(0)
        usage = dict(input_tokens=4000, output_tokens=3000, total_tokens=7000,
                     output_tokens_details=dict(reasoning_tokens=1000))
        text = answer.model_dump_json()
        response = dict(status="completed", service_tier=tier, usage=usage,
                        output=[dict(type="message", content=[dict(type="output_text", text=text)])])
        return httpx.Response(200, content=frame("response.output_text.delta", delta=text[:8])
                              + frame("response.completed", response=response))

    async def run_job(self, processing):
        data = payload()
        data["postings"][0]["job"] = JD
        self.queue.submit(Batch(**data, single=False, match=True, refine=True, processing=processing))
        await until(lambda: not self.queue.tasks)
        job, = self.queue.dashboard()["jobs"]
        self.assertEqual(job["state"], "done", job)
        return job

    async def test_paid_fast_all_steps_and_provider_downgrade(self):
        self.replies = [("fast", rewrite()), ("default", fixes()), ("priority", verified())]
        job = await self.run_job("fast")
        self.assertEqual([r["service_tier"] for r in self.requests], ["fast"] * 3)
        self.assertTrue(all(r["reasoning"]["effort"] == "xhigh" for r in self.requests))
        self.assertEqual(job["score"], 99)
        self.assertAlmostEqual(job["usd"], .152 * 5)
        self.assertEqual([t["tier"] for t in job["timings"]], ["fast", "standard", "fast"])
        for t in job["timings"]:
            self.assertLessEqual(t["started"], t["first_text"])
            self.assertLessEqual(t["first_text"], t["ended"])
            self.assertEqual((t["output"], t["reasoning"]), (3000, 1000))
        self.assertLessEqual(job["queued_at"], job["started"])
        self.assertEqual(json.loads(self.requests[2]["input"])["retained"][0]["id"],
                         fixes().fixes.edits[0].id)

    async def test_fast_correction_keeps_selected_reasoning_and_stronger_first_draft(self):
        second = example_answer()
        second.summary = "Different wording."
        second.review.deductions[0].points = 20
        self.replies = [("fast", example_answer()), ("fast", second)]
        self.queue.submit(Batch(**payload(), generated=True, keep_details=True, processing="fast", effort="medium"))
        await until(lambda: not self.queue.tasks)
        row, = self.queue.dashboard()["jobs"]
        self.assertEqual((row["score"], row["calls"], row["maximum"]), (95, 2, 2))
        inline = self.queue.progress([row["id"]])["jobs"][row["id"]]
        self.assertEqual(inline, dict(batch=row["batch"], state="done", score=95))
        self.assertEqual([r["service_tier"] for r in self.requests], ["fast"] * 2)
        self.assertEqual([r["model"] for r in self.requests], ["gpt-6.3-astra"] * 2)
        self.assertEqual([r["reasoning"]["effort"] for r in self.requests], ["medium"] * 2)
        self.assertEqual([(t["score"], t["saved"]) for t in row["timings"]], [(95, True), (80, False)])
        self.assertEqual(sum(t["usd"] for t in row["timings"]), row["usd"])
        self.assertIn(example_answer().summary, self.queue.file(row["id"], "txt").read_text())

    async def test_inline_progress_distinguishes_draft_and_final_scores(self):
        self.replies = [("default", example_answer()), ("default", example_answer())]
        observed = []
        respond = self.respond

        def capture(request):
            key, = self.queue.job_ids(batch)
            observed.append(self.queue.progress([key])["jobs"][key])
            return respond(request)

        self.respond = capture
        batch = self.queue.submit(Batch(**payload(), generated=True, keep_details=True))
        await until(lambda: not self.queue.tasks)
        self.assertEqual([j["state"] for j in observed], ["running","running"])
        self.assertEqual([j["calls"] for j in observed], [1,2])
        self.assertTrue(all(j["elapsed"] >= 0 and j["score"] is None for j in observed))
        self.assertIsNone(observed[0]["draft_score"])
        self.assertEqual(observed[1]["draft_score"], 95)

    async def test_legacy_queued_job_keeps_one_call_on_upgrade(self):
        self.queue.closing = True
        self.queue.submit(Batch(**payload(), generated=True, keep_details=True, improve=False))
        item, = self.queue.dashboard()["jobs"]
        common = json.loads(self.queue.row(item["id"])["common"])
        common.pop("improve")
        common["model"] = "gpt-6.2-astra"
        info = json.loads(self.queue.row(item["id"])["info"])
        info["model"] = common["model"]
        with self.queue.db:
            self.queue.db.execute("UPDATE batches SET common=? WHERE id=?", (json.dumps(common), item["batch"]))
            self.queue.db.execute("UPDATE jobs SET info=? WHERE id=?", (json.dumps(info), item["id"]))
        self.replies = [("default", example_answer())]
        self.queue.closing = False
        self.queue.pump()
        await until(lambda: not self.queue.tasks)
        row, = self.queue.dashboard()["jobs"]
        self.assertEqual((row["state"], row["calls"], row["maximum"]), ("done", 1, 1))
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0]["model"], "gpt-6.3-astra")
        self.assertEqual(row["model"], self.requests[0]["model"])

    async def test_default_and_low_rerun_remain_standard(self):
        self.replies = [("default", r) for r in (rewrite(), fixes(), verified())] * 2
        job = await self.run_job("standard")
        self.queue.rerun(job["id"], Rerun(request_id=uuid4().hex, match=True, refine=True,
                                         tailor_overview=True, effort="low"))
        await until(lambda: not self.queue.tasks)
        self.assertEqual([r["service_tier"] for r in self.requests], ["default"] * 6)
        self.assertEqual([r["reasoning"]["effort"] for r in self.requests], ["xhigh"]*3 + ["low"]*3)
        self.assertTrue(all(j["score"] == 99 for j in self.queue.dashboard()["jobs"]))
        job_input = self.queue.job(job["id"]).model_copy(update={"single":True})
        self.assertNotIn("service_tier", json.loads(request_line("example", job_input))["body"])
