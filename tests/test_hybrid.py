import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from pydantic import ValidationError

from astra import planning, progress, sample
from astra.batches import Batch, Rerun
from astra.engine import run
from astra.layout import Layout
from astra.model import Revision, ServiceError
from astra.queue import Queue
from tests.test_corrections import fixes, verified
from tests.test_engine import SOURCE, IDS, A, B, SUMMARY
from tests.test_live import frame
from tests.test_matching import JD, comparison, rewrite
from tests.test_queue import payload, until


def plan():
    return planning.Plan(priorities=[
        dict(kind="required", need="Python APIs", posting_quote="Python APIs required",
             keywords=["Python", "APIs"], support="shown", sources=[dict(block=A, quote="Python order APIs")],
             targets=[SUMMARY, A], action="Lead with the order API example."),
        dict(kind="preferred", need="Kubernetes", posting_quote="Kubernetes preferred",
             keywords=["Kubernetes"], support="missing", sources=[], targets=[], action="Check deployment history."),
        dict(kind="screening", need="Location", posting_quote="Must work onsite", keywords=[],
             support="missing", sources=[], targets=[], action="Confirm availability separately.")])


class Planning(unittest.TestCase):
    def test_filter_forged_posting_false_evidence_and_cross_client_targets(self):
        source = Layout(SOURCE, IDS).for_model({})
        draft = plan()
        good, missing, screening = draft.priorities
        good.targets.extend([0, B])
        good.keywords.append("Java")
        missing.posting_quote = "Invented quote"
        screening.sources = good.sources
        wrong = good.model_copy(deep=True)
        wrong.sources[0].block = B
        draft.priorities.append(wrong)
        checked = planning.checked_plan(draft, JD, source)
        self.assertEqual(checked["discarded"], 4)
        kept, screen, invalid = checked["items"]
        self.assertEqual(kept["targets"], [SUMMARY, A])
        self.assertEqual(kept["keywords"], ["Python", "APIs"])
        self.assertNotEqual(kept["action"], good.action)
        self.assertEqual(screen["support"], "confirm")
        self.assertFalse(screen["sources"])
        self.assertFalse(invalid["targets"])
        self.assertEqual(invalid["support"], "missing")

    def test_synchronous_route_and_no_optional_correction(self):
        responses = iter([plan(), rewrite(), comparison()])
        with patch("astra.engine.ask", side_effect=lambda *a, **kw: next(responses)) as ask:
            result = run(SOURCE, JD, IDS, match=True, hybrid=True)
        self.assertEqual([(c.kwargs["model"], c.kwargs["effort"]) for c in ask.call_args_list],
                         [("gpt-6.2-sol","high"), ("gpt-6.2-astra","xhigh"), ("gpt-6.2-sol","high")])
        self.assertIn("plan", result["fit"])
        self.assertNotIn("Correction", result["score_stages"])

    def test_no_extra_call_without_changes_or_silent_provider_fallback(self):
        answer = fixes(Revision(edits=[]))
        replies = iter([plan(), rewrite(), answer])
        result = run(SOURCE, JD, IDS, match=True, hybrid=True, refine=True, call=lambda *_: next(replies))
        self.assertEqual(result["after"], 97)
        with patch("astra.engine.ask", side_effect=ServiceError("No Sol access")) as ask:
            with self.assertRaises(ServiceError):
                run(SOURCE, JD, IDS, match=True, hybrid=True)
            self.assertEqual(ask.call_count, 1)

    def test_offline_example_keeps_plan_out_of_exported_resume(self):
        result = sample.demo(match=True, hybrid=True)
        self.assertEqual(result["fit"]["plan"]["discarded"], 0)
        self.assertEqual(len(result["fit"]["plan"]["items"]), 4)
        self.assertNotIn("Kubernetes", result["resume"])
        self.assertIn("Correction", result["score_stages"])

    def test_incompatible_modes_rejected(self):
        base = dict(payload(), hybrid=True, match=True, single=False)
        for changes in [dict(single=True), dict(match=False), dict(processing="batch"),
                        dict(model="gpt-6-luna"), dict(effort="low"), dict(calibration=True)]:
            with self.assertRaises(ValidationError):
                Batch(**(base | changes))


class HybridQueue(unittest.IsolatedAsyncioTestCase):
    async def test_models_effort_cost_independent_evidence_and_rerun(self):
        requests = []
        replies = iter([plan(), rewrite(), fixes(), verified(), plan(), rewrite(), comparison()])

        def respond(request):
            body = json.loads(request.content)
            requests.append(body)
            text = next(replies).model_dump_json()
            result = dict(status="completed", service_tier=body["service_tier"],
                          usage=dict(input_tokens=4000, output_tokens=3000, total_tokens=7000),
                          output=[dict(type="message", content=[dict(type="output_text", text=text)])])
            return httpx.Response(200, content=frame("response.completed", response=result))

        make = httpx.AsyncClient
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="offline-test"))
        self.enterContext(patch.object(progress.httpx,"AsyncClient",side_effect=lambda **kw: make(
            transport=httpx.MockTransport(respond), **kw)))
        home = self.enterContext(tempfile.TemporaryDirectory())
        q = Queue(home)
        self.addAsyncCleanup(q.close)
        data = payload()
        data["postings"][0]["job"] = JD
        batch = Batch(**data, single=False, match=True, hybrid=True, refine=True)
        self.assertEqual(q.submit(batch), q.submit(batch))
        with self.assertRaises(ValueError):
            q.submit(batch.model_copy(update={"hybrid":False}))
        await until(lambda: not q.tasks)
        job, = q.dashboard()["jobs"]
        self.assertEqual(job["state"], "done", job)
        self.assertTrue(job["hybrid"])
        self.assertEqual(job["effort"], "xhigh")
        self.assertEqual((job["calls"],job["maximum"]), (4,4))
        self.assertAlmostEqual(job["usd"], .266)
        self.assertEqual([t["usd"] for t in job["timings"]], [.038,.152,.038,.038])
        self.assertEqual([t["model"] for t in job["timings"]], [r["model"] for r in requests])
        self.assertEqual([r["model"] for r in requests],["gpt-6.2-sol","gpt-6.2-astra","gpt-6.2-sol","gpt-6.2-sol"])
        self.assertEqual([r["reasoning"]["effort"] for r in requests],["high","xhigh","high","high"])
        self.assertEqual([r["text"]["format"]["name"] for r in requests],
                         ["Plan","Revision","ReviewWithFixes","Verification"])
        _, writer, reviewer, verifier = [json.loads(r["input"]) for r in requests]
        self.assertEqual(writer["plan"][0]["targets"], [SUMMARY, A])
        self.assertIn("Kubernetes preferred", writer["check_separately"])
        for check in (reviewer, verifier):
            self.assertNotIn("plan", check)
            self.assertNotIn("Lead with the order API example", str(check))
        self.assertIn("Initial Sol plan", q.file(job["id"],"report").read_text())
        self.assertNotIn("Initial Sol plan", q.file(job["id"],"txt").read_text())
        self.assertEqual(job["score"], 99)
        q.rerun(job["id"], Rerun(request_id=uuid4().hex, hybrid=True, match=True,
                                 processing="fast", tailor_overview=True))
        await until(lambda: not q.tasks)
        new = next(v for v in q.dashboard()["jobs"] if v["id"] != job["id"])
        self.assertEqual(new["state"], "done", new)
        self.assertEqual((new["calls"],new["maximum"]), (3,3))
        self.assertAlmostEqual(new["usd"], .456)
        self.assertEqual(["previous_draft" in json.loads(r["input"]) for r in requests[4:]], [False,True,False])
