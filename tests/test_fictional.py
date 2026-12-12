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
from tests.test_queue import payload


def exercise(*responses, improve=False):
    calls = []
    replies = iter(responses)

    def ask(schema, instructions, data):
        assert schema is fictional.Generated
        calls.append(data)
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    result = run(SOURCE, "Payment services", IDS, fictional=True, keep_details=True, improve=improve, call=ask)
    return result, calls


class CandidateGeneration(unittest.TestCase):
    def test_client_location_in_generated_and_fixed_roles(self):
        answer = fictional.example_answer()
        name = "Northwind Retail (Seattle, WA)"
        answer.roles[0].client = name[:-1]
        legacy, _ = fictional.render(answer, None)
        self.assertIn("Client: " + name + "\nSenior Software Engineer | ", legacy)
        source = SOURCE.replace("Northwind Retail", name)
        calls = []

        def ask(schema, instructions, data):
            calls.append(data)
            return answer

        result = run(source, "Payments", IDS, fictional=True, keep_details=True, call=ask)
        self.assertEqual(calls[0]["fixed_roles"][0]["client"], name)
        self.assertIn("Client: " + name + "\nSenior Software Engineer | ", result["resume"])
        self.assertEqual(result["after"], 95)

    def test_generator_never_requests_without_candidate(self):
        with self.assertRaisesRegex(ValueError, "candidate"):
            run(SOURCE, "Payments", IDS, fictional=True, call=lambda *_: self.fail("Unexpected request"))
        with self.assertRaisesRegex(ValueError, "candidate name"):
            fictional.fixed_details("Experience\nClient: Example Co\n2020 – Present")

    def test_fixed_metadata_only_and_no_original_score(self):
        result, calls = exercise(fictional.example_answer())
        self.assertIsNone(result["before"])
        self.assertEqual(result["after"], 95)
        self.assertTrue(result["calibration"])
        self.assertNotIn("42%", result["report"])
        self.assertNotIn("Source", result["score_stages"])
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
        result, _ = exercise(answer)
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
        job = Job(resume=SOURCE, selected=IDS, job="Payments", fictional=True, keep_details=True)
        with self.assertRaisesRegex(ValueError, "candidate"):
            request_line("legacy", job.model_copy(update={"keep_details": False}))
        body = json.loads(request_line("test", job))["body"]
        self.assertEqual(body["model"], "gpt-6.3-astra")
        fixed = fictional.fixed_details(SOURCE)
        self.assertEqual(json.loads(body["input"]), {"posting": "Payments", "fixed_roles": fixed["roles"],
                                                     "fixed_education": fixed["education"]})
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

    def test_no_candidate_routes_cannot_start_paid_requests(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, ASTRA_HOME=home, OPENAI_API_KEY="offline"), \
                TestClient(app, headers={"X-Astra": "1"}) as c, patch("astra.model.httpx.post") as post, \
                patch.object(progress, "stream_ask") as stream:
            c.post("/queue/settings", json={"paused": True})
            for endpoint in ("/run", "/run/live"):
                self.assertEqual(c.post(endpoint, json={"job":"Test", "generated":True}).status_code, 422)
                response = c.post(endpoint, json={"job":"Test", "generated":True, "resume":SOURCE})
                self.assertEqual(response.status_code, 400)
                self.assertIn("candidate", response.text)
            for tier in ("standard", "fast", "batch"):
                data = dict(payload(), processing=tier, generated=True)
                self.assertEqual(c.post("/queue/batches", json=data).status_code, 400)
                posting = {k:data[k] for k in ("generated", "request_id", "postings", "processing")}
                for endpoint in ("/queue/generate", "/queue/fictional"):
                    response = c.post(endpoint, json=posting)
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("candidate", response.text)
            wrong = dict(payload(), generated=True, keep_details=True, candidate="Someone Else")
            self.assertEqual(c.post("/queue/batches", json=wrong).status_code, 400)
            self.assertEqual(c.get("/queue").json()["jobs"], [])
            post.assert_not_called()
            stream.assert_not_called()

    def test_sixty_jobs_use_the_selected_profile(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, ASTRA_HOME=home, OPENAI_API_KEY="offline"):
            with TestClient(app, headers={"X-Astra": "1"}) as c:
                c.post("/queue/settings", json={"paused": True})
                source = SOURCE.replace("Alex Morgan", "Avery Chen")
                revision = c.post("/candidate", json={"resume":source}).json()["revision"]
                key = c.post("/queue/profiles", json=dict(resume=source, revision=revision, confirmed=True)).json()["id"]
                data = dict(request_id=uuid4().hex, revision=revision, postings=payload(60)["postings"], generated=True)
                self.assertEqual(c.post(f"/queue/profiles/{key}/generate", json=data).status_code, 202)
                jobs = c.get("/queue").json()["jobs"]
                self.assertEqual(len(jobs), 60)
                self.assertTrue(all(j["keep_details"] and j["effort"] == "low" and j["profile_id"] == key
                                    and j["stem"].startswith("Avery Chen - ") for j in jobs))


class Migration(unittest.IsolatedAsyncioTestCase):
    async def test_upgrade_blocks_unsubmitted_batch_and_keeps_assigned_job(self):
        q = Queue(self.enterContext(tempfile.TemporaryDirectory()))
        self.addAsyncCleanup(q.close)
        q.closing = True
        q.submit(Batch(**payload(), generated=True, keep_details=True))
        assigned = q.dashboard()["jobs"][0]
        for phase in ("uploaded", "submitted"):
            batch = q.submit(Batch(**payload(), generated=True, keep_details=True, processing="batch"))
            raw = q.db.execute("SELECT info FROM jobs WHERE batch=?", (batch,)).fetchone()[0]
            info = dict(json.loads(raw), group=phase, keep_details=False)
            with q.db:
                q.db.execute("INSERT INTO remote_groups(id,phase,created) VALUES (?,?,0)", (phase,phase))
                q.db.execute("UPDATE jobs SET state='running',info=? WHERE batch=?", (json.dumps(info),batch))
        q.retire_old_submissions()
        self.assertEqual(q.remote.group("uploaded")["phase"], "done")
        self.assertEqual(q.remote.group("submitted")["phase"], "submitted")
        self.assertEqual(q.row(assigned["id"])["state"], "queued")

    async def test_unassigned_jobs_are_held_and_cannot_be_retried_or_rerun(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        q = Queue(home)
        self.addAsyncCleanup(q.close)
        q.closing = True
        q.submit(Batch(**payload()))
        # Simulate an unassigned job stored by an older installation.
        batch = q.submit(Batch(**payload(), generated=True, keep_details=True))
        item = q.dashboard()["jobs"][0]
        row = q.row(item["id"])
        info = dict(json.loads(row["info"]), keep_details=False)
        common = dict(json.loads(row["common"]), keep_details=False, resume="Alex Morgan")
        with q.db:
            q.db.execute("UPDATE batches SET common=? WHERE id=?", (json.dumps(common), batch))
            q.db.execute("UPDATE jobs SET info=? WHERE batch=?", (json.dumps(info), batch))
        q.retire_old_submissions()
        self.assertEqual([j["state"] for j in q.dashboard()["jobs"]], ["interrupted"]*2)
        for keep in (True, False):
            with self.assertRaisesRegex(ValueError, "candidate"):
                q.rerun(item["id"], Rerun(request_id=uuid4().hex, generated=True, keep_details=keep))
        with self.assertRaisesRegex(ValueError, "candidate"):
            q.retry(item["id"])
        self.assertFalse(q.has_waiting())
