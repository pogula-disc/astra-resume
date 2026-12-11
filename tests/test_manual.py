import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from astra import fictional, progress
from astra.batches import Rerun
from astra.manual import ManualProfile
from astra.profiles import Generate, SaveManual
from astra.queue import Queue
from astra.remote import request_line, validated
from astra.web import app
from tests.test_queue import until


def details():
    return dict(name="Alex Morgan", email="alex@example.org", phone="+44 20 7946 0123",
                location="London, UK", linkedin="linkedin.com/in/alex", website="github.com/alex",
                profile="Backend specialist.\nAvailable for remote work.",
                roles=[dict(client="Northwind – Consumer Services", location="Seattle, WA",
                            title="Senior Application Developer", start="Jan 2024", end="Present"),
                       dict(client="Harbor", start="2019", end="2023")],
                education=[dict(degree="MS", field="Computer Science", school="Example University",
                                location="Austin, TX", start="2017", end="2018"),
                           dict(school="Example College", degree="BS", end="2015")])


def submission(revision, **options):
    return Generate(revision=revision, generated=True, request_id=uuid4().hex, keep_details=True,
                    postings=[dict(title="Engineer", job="Software development")], **options)


def answer(data):
    result = fictional.example_answer()
    for role, fixed in zip(result.roles, data["fixed_roles"], strict=True):
        role.client = fixed["client"]
        role.dates = fixed["dates"]
    result.education = data["fixed_education"]
    return result


class ManualAPI(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, ASTRA_HOME=home, OPENAI_API_KEY=""))
        self.enterContext(patch("astra.candidate.extract", side_effect=AssertionError("unexpected extraction")))
        self.headers = {"X-Astra": "1"}

    def test_local_preview_confirmation_reopen_and_edit(self):
        with TestClient(app, headers=self.headers) as c:
            preview = c.post("/candidate/manual", json=details()).json()
            self.assertEqual(c.get("/queue/profiles").json(), [])
            self.assertEqual(preview["roles"][0]["client"], "Northwind – Consumer Services (Seattle, WA)")
            self.assertEqual(preview["roles"][0]["dates"], "Jan 2024 – Present")
            self.assertEqual(preview["roles"][0]["title"], "Senior Application Developer")
            self.assertIn("MS, Computer Science | Example University, Austin, TX | 2017 – 2018", preview["education"])
            body = dict(manual=details(), revision=preview["revision"], confirmed=True)
            save = "/queue/profiles/manual"
            self.assertEqual(c.post(save, json=body, headers={"X-Astra":"0"}).status_code, 403)
            self.assertEqual(c.post(save, json=dict(body, confirmed=False)).status_code, 422)
            self.assertEqual(c.post(save, json=dict(body, manual=dict(details(), name="Changed"))).status_code, 400)
            key = c.post(save, json=body).json()["id"]
            self.assertEqual(c.post(save, json=body).json()["id"], key)
        with TestClient(app, headers=self.headers) as c:
            saved = c.get("/queue/profiles/" + key).json()
            self.assertTrue(saved["confirmed"])
            self.assertEqual(saved["manual"], preview["manual"])
            changed = dict(details(), phone="555-0101")
            edit = dict(manual=changed, revision=c.post("/candidate/manual", json=changed).json()["revision"],
                        confirmed=True, profile_id=key, previous_revision=saved["revision"])
            self.assertEqual(c.post(save, json=edit).json()["id"], key)
            self.assertEqual(c.post(save, json=dict(body, profile_id=key,
                             previous_revision=saved["revision"])).status_code, 400)
            self.assertEqual(len(c.get("/queue/profiles").json()), 1)
            self.assertEqual(c.get("/queue/profiles/" + key).json()["phone"], ["555-0101"])

    def test_required_fields_and_privacy(self):
        with TestClient(app, headers=self.headers) as c:
            minimal = dict(name="Alex Morgan", roles=[dict(client="Example")])
            self.assertEqual(c.post("/candidate/manual", json=minimal).status_code, 200)
            for change in [dict(roles=[]), dict(name=" "), dict(roles=[dict(client=" ")]),
                           dict(roles=[dict(client="private@example.org")]),
                           dict(roles=[dict(client="Test", start="https://private.example.org")]),
                           dict(roles=[dict(client="Test\nEducation")]),
                           dict(education=[dict(school="private@example.org")]),
                           dict(education=[dict(end="2018")]), dict(resume="Unrelated source")]:
                with self.subTest(change=change):
                    response = c.post("/candidate/manual", json=dict(minimal, **change))
                    self.assertEqual(response.status_code, 422)
                    self.assertNotIn("private@example.org", response.text)
            self.assertFalse(c.get("/queue/profiles").json())


class ManualGeneration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="offline"))
        self.enterContext(patch("astra.fictional.extract", side_effect=AssertionError("unexpected extraction")))
        self.q = Queue(self.home)
        self.addAsyncCleanup(self.q.close)
        self.manual = ManualProfile(**details())
        self.revision = self.manual.details()["revision"]
        self.key = self.q.profiles.save(SaveManual(manual=self.manual, revision=self.revision, confirmed=True))

    def check_payload(self, data):
        self.assertEqual(set(data), {"posting", "fixed_roles", "fixed_education"})
        self.assertEqual(data["fixed_roles"], self.manual.fixed()["roles"])
        self.assertEqual(data["fixed_education"], self.manual.fixed()["education"])
        for private in ("alex", "London", "Available for remote work", "Senior Application Developer", "7946"):
            self.assertNotIn(private, str(data))

    def check_resume(self, text):
        for field in ("Alex Morgan", "London, UK", "alex@example.org", "github.com/alex", "linkedin.com/in/alex",
                      "+44 20 7946 0123", "Backend specialist.", "Northwind – Consumer Services (Seattle, WA)",
                      "Senior Application Developer | Jan 2024 – Present", "Software Engineer | 2019 – 2023",
                      "Example University, Austin, TX | 2017 – 2018", "Example College | 2015"):
            self.assertIn(field, text)

    async def test_rerun_after_edit_preserves_original_snapshot(self):
        calls = []

        async def stream(client, schema, instructions, data, *args, **kwargs):
            calls.append(data)
            return answer(data)

        with patch.object(progress.httpx, "AsyncClient"), patch.object(progress, "stream_ask", stream):
            body = submission(self.revision)
            self.q.submit(self.q.profiles.batch(self.key, body), profile_id=self.key)
            updated = ManualProfile(**dict(details(), name="New Name", roles=[dict(client="New Employer")]))
            self.q.profiles.save(SaveManual(manual=updated, revision=updated.details()["revision"], confirmed=True,
                                            profile_id=self.key, previous_revision=self.revision))
            await until(lambda: not self.q.tasks)
            first = self.q.dashboard()["jobs"][0]
            self.assertEqual(first["state"], "done")
            self.q.rerun(first["id"], Rerun(request_id=uuid4().hex, generated=True, keep_details=True))
            await until(lambda: not self.q.tasks)
        self.assertEqual(len(calls), 4)
        for first, second in ((calls[0], calls[1]), (calls[2], calls[3])):
            self.check_payload(first)
            self.assertEqual({k:v for k,v in second.items() if k != "previous_test"}, first)
            self.assertEqual(second["previous_test"], answer(first).model_dump())
        for job in self.q.dashboard()["jobs"]:
            self.check_resume(self.q.file(job["id"], "txt").read_text())
            self.assertIn("docx", job["formats"])
            self.assertIn("pdf", job["formats"])

    async def test_remote_batch_uses_same_manual_details(self):
        self.q.closing = True
        batch = self.q.profiles.batch(self.key, submission(self.revision, processing="batch"))
        self.q.submit(batch, profile_id=self.key)
        job = self.q.job(self.q.dashboard()["jobs"][0]["id"])
        data = json.loads(json.loads(request_line("test", job))["body"]["input"])
        self.check_payload(data)
        output = dict(type="message", content=[dict(type="output_text", text=answer(data).model_dump_json())])
        result = validated(job, dict(status="completed", output=[output]))
        self.check_resume(result["resume"])
