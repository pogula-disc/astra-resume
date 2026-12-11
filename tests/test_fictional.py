import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from astra import fictional, progress
from astra.batches import Batch, Job, Rerun
from astra.engine import run
from astra.model import ServiceError
from astra.queue import Queue
from astra.remote import request_line, validated
from astra.web import app
from tests.test_engine import SOURCE, IDS
from tests.test_queue import payload, until


def exercise(*responses, keep=False, improve=False):
    calls = []
    replies = iter(responses)

    def ask(schema, instructions, data):
        assert schema is fictional.Generated
        calls.append(data)
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    result = run(SOURCE, "Payment services", IDS, fictional=True, keep_details=keep, improve=improve, call=ask)
    return result, calls


class PostingOnly(unittest.TestCase):
    def test_client_location_in_generated_and_fixed_roles(self):
        answer = fictional.example_answer()
        name = "Northwind Retail (Seattle, WA)"
        answer.roles[0].client = name[:-1]
        result, _ = exercise(answer)
        self.assertIn("Client: " + name + "\nSenior Software Engineer | ", result["resume"])
        source = SOURCE.replace("Northwind Retail", name)
        calls = []

        def ask(schema, instructions, data):
            calls.append(data)
            return answer

        result = run(source, "Payments", IDS, fictional=True, keep_details=True, call=ask)
        self.assertEqual(calls[0]["fixed_roles"][0]["client"], name)
        self.assertIn("Client: " + name + "\nSenior Software Engineer | ", result["resume"])
        self.assertEqual(result["after"], 95)

    def test_no_narrative_or_original_score(self):
        result, calls = exercise(fictional.example_answer())
        self.assertEqual(calls, [{"posting": "Payment services"}])
        self.assertIsNone(result["before"])
        self.assertEqual(result["after"], 95)
        self.assertTrue(result["calibration"])
        self.assertNotIn("42%", result["report"])
        self.assertNotIn("alex@example.org", result["resume"])
        self.assertNotIn("Source", result["score_stages"])

    def test_optional_metadata_only(self):
        result, calls = exercise(fictional.example_answer(), keep=True)
        self.assertEqual(set(calls[0]), {"posting", "fixed_roles", "fixed_education"})
        for private in ("alex@example.org", "Austin", "42%", "FastAPI", "12 minutes", "Software Engineer"):
            self.assertNotIn(private, str(calls))
        self.assertIn("Austin, TX", result["resume"])
        self.assertIn("alex@example.org", result["resume"])
        self.assertIn("Backend engineering · Austin", result["resume"])
        self.assertNotIn("42%", result["resume"])
        self.assertEqual(result["after"], 95)

    def test_metadata_without_duties(self):
        fixed = fictional.fixed_details("Example\nExperience\nClient: Example Co\nRole: Developer\n"
                                        "2021 – Present\nEducation\nBS")
        self.assertEqual(fixed["roles"], [dict(client="Example Co", dates="2021 – Present")])

    def test_changed_locked_data_keeps_draft_without_inaccurate_score(self):
        answer = fictional.example_answer()
        answer.roles[0].client = "Wrong client"
        result, _ = exercise(answer, keep=True)
        self.assertIn("Northwind Retail", result["resume"])
        self.assertNotIn("Wrong client", result["resume"])
        self.assertIsNone(result["after"])

    def test_correction_is_bounded_and_preserves_best(self):
        first = fictional.example_answer()
        worse = fictional.example_answer()
        worse.summary = "A weaker summary."
        worse.review.deductions[0].points = 63
        for second in (worse, ServiceError("HTTP 429")):
            result, calls = exercise(first, second, improve=True)
            self.assertEqual(len(calls), 2)
            self.assertIn("previous_test", calls[1])
            self.assertNotIn("42%", str(calls))
            self.assertEqual(result["after"], 95)
            self.assertIn(first.summary, result["resume"])
        first.review.deductions[0].closure = "structural"
        self.assertEqual(len(exercise(first, improve=True)[1]), 1)
        first.review.deductions = []
        result, calls = exercise(first, improve=True)
        self.assertEqual((result["after"], len(calls)), (100, 1))

    def test_no_rescoring_identical_text_to_raise_score(self):
        second = fictional.example_answer()
        second.review.deductions = []
        result, _ = exercise(fictional.example_answer(), second, improve=True)
        self.assertEqual(result["after"], 95)

    @patch.dict(os.environ, OPENAI_API_KEY="offline")
    def test_discounted_batch_has_same_privacy_and_output(self):
        job = Job(resume=SOURCE, selected=IDS, job="Payments", fictional=True)
        body = json.loads(request_line("test", job))["body"]
        self.assertEqual(json.loads(body["input"]), {"posting": "Payments"})
        self.assertEqual(body["reasoning"]["effort"], "low")
        result = validated(job, dict(status="completed", output=[dict(type="message", content=[
            dict(type="output_text", text=fictional.example_answer().model_dump_json())])]))
        self.assertEqual(result["after"], 95)
        with self.assertRaises(ValueError):
            Batch(**payload(), fictional=True, processing="batch", improve=True)

    def test_old_clients_cannot_request_evidence_workflows(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, ASTRA_HOME=home, OPENAI_API_KEY="offline"):
            with TestClient(app, headers={"X-Astra": "1"}) as c:
                c.post("/queue/settings", json={"paused": True})
                for endpoint, data in [("/queue/batches", payload()), ("/run", dict(job="Test", resume=SOURCE)),
                                       ("/run/live", dict(job="Test", resume=SOURCE))]:
                    response = c.post(endpoint, json=data)
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("generated=true", response.text)
                data = payload(60)
                data = dict(request_id=data["request_id"], postings=data["postings"], fictional=True)
                self.assertEqual(c.post("/queue/fictional", json=data).status_code, 202)
                jobs = c.get("/queue").json()["jobs"]
                self.assertEqual(len(jobs), 60)
                self.assertTrue(all(j["fictional"] and j["effort"] == "low" for j in jobs))


class Migration(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_pending_job_held_and_rerun_from_posting_only(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        q = Queue(home)
        self.addAsyncCleanup(q.close)
        q.closing = True
        q.submit(Batch(**payload()))
        q.retire_old_submissions()
        old = q.dashboard()["jobs"][0]
        self.assertEqual(old["state"], "interrupted")
        requests = []

        async def fake(client, schema, instructions, data, effort, emit, model, **kwargs):
            requests.append(data)
            return fictional.example_answer()

        with patch.object(progress.httpx, "AsyncClient"), patch.object(progress, "stream_ask", fake):
            q.closing = False
            q.rerun(old["id"], Rerun(request_id=uuid4().hex, fictional=True))
            await until(lambda: not q.tasks)
        item = q.dashboard()["jobs"][0]
        self.assertEqual(item["state"], "done")
        self.assertEqual((item["maximum"], item["calls"]), (2, 2))
        self.assertIn("previous_test", requests[1])
        self.assertTrue(item["stem"].startswith("Alex Morgan - "))
        self.assertEqual(list(requests[0]), ["posting"])
        self.assertNotIn("42%", q.row(item["id"])["common"])
