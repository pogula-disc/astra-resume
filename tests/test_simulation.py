import io
import json
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from pypdf import PdfReader

from astra import progress, sample
from astra.batches import Batch, Rerun
from astra.engine import run
from astra.model import MODEL, Reassessment, ServiceError
from astra.queue import Queue
from astra.simulation import Assessment, Draft, Outline, Replacement
from tests.test_engine import A, B, IDS, SKILLS, SOURCE, SUMMARY, grade
from tests.test_live import reassess
from tests.test_queue import payload, until


def draft(values=None):
    if values is None:
        values = {SUMMARY: "Backend engineer designing event pipelines.", SKILLS: "Python, Kafka",
                  A-2: "Senior Software Engineer", B-2: "Software Engineer",
                  A: "Designed Kafka replay for 8M events a day.", B: "Built Python inventory reconciliation."}
    return Draft(edits=[Replacement(id=i, lines=[text]) for i, text in values.items()])


def pair(points=0, closure="rewrite"):
    return Assessment(initial=grade(30), final=reassess(grade(points, closure)))


def simulate(*responses, rounds=3, source=SOURCE):
    calls = []
    replies = iter(responses)

    def ask(schema, prompt, data):
        calls.append((schema, data))
        item = next(replies)
        if isinstance(item, Exception):
            raise item
        assert isinstance(item, schema)
        return item

    return run(source, "Build event APIs", IDS, rounds, simulation=True, call=ask), calls


class Exercises(unittest.TestCase):
    def test_fresh_writing_then_independent_fix_to_100(self):
        source = SOURCE.replace("Senior Software Engineer |", "Role: Java Developer |")
        result, calls = simulate(draft(), pair(1), draft({SUMMARY: "Designed Kafka replay for 8M events a day."}),
                                 reassess(grade()), source=source)
        self.assertEqual([c[0] for c in calls], [Draft, Assessment, Draft, Reassessment])
        for _, data in calls[::2]:
            self.assertNotIn("42%", str(data))
            self.assertNotIn("Python, PostgreSQL", str(data))
            self.assertNotIn("alex@example", str(data))
        self.assertIn("42%", str(calls[1][1]["original"]))
        self.assertEqual(calls[2][1]["fixes"][0]["gap"], "Unclear fit")
        self.assertEqual(calls[3][1]["requirements"], ["APIs"])
        self.assertTrue(result["calibration"])
        self.assertNotIn("fit", result)
        self.assertIn("Role: Senior Software Engineer | Mar 2022 – Present", result["resume"])
        for fixed in ("alex@example.org", "Backend engineering · Austin", "Client: Harbor Supply", "May 2019"):
            self.assertIn(fixed, result["resume"])
        self.assertEqual(result["after"], 100)
        report = result["report"]
        self.assertTrue(report.startswith("Current ATS Score: 70/100"))
        self.assertIn("No residual gaps. Score is 100/100.", report)
        self.assertTrue(report.endswith(result["resume"]))
        positions = [report.index(f"\n{i}. ") for i in range(2, 13)]
        self.assertEqual(positions, sorted(positions))

    def test_low_score_keeps_best_generated_draft_and_exact_deductions(self):
        result, _ = simulate(draft(), pair(63), draft({A: "A worse replacement."}),
                             reassess(grade(70)), rounds=2)
        self.assertEqual((result["before"], result["after"]), (70, 37))
        self.assertIn("Kafka replay", result["resume"])
        self.assertNotIn("42%", result["resume"])
        self.assertIn("Round limit", result["stop"])
        self.assertIn("Recruiter | 63 | Closable by rewriting", result["report"])
        self.assertEqual(result["scores"], result["score_stages"]["Saved"])

    def test_terminal_gaps_and_service_interruptions(self):
        for closure, label in [("evidence", "Closable only by implausible fabrication"),
                               ("structural", "Structurally unclosable")]:
            result, calls = simulate(draft(), pair(9, closure))
            self.assertEqual(len(calls), 2)
            self.assertIn(label, result["report"])
            self.assertEqual(result["after"], 91)
        result, _ = simulate(draft(), pair(2), ServiceError("HTTP 429"))
        self.assertEqual(result["after"], 98)
        self.assertIn("HTTP 429", result["stop"])
        result, _ = simulate(draft(), ServiceError("Timeout"))
        self.assertIsNone(result["after"])
        self.assertIn("Kafka replay", result["resume"])
        self.assertIn("Timeout", result["report"])

    def test_protected_lines_and_partial_repairs(self):
        first = draft()
        first.edits[-1].lines = ["Email: forged@example.org"]
        first.edits.extend(draft({0: "New identity", A-2: "Principal Engineer"}).edits)
        result, calls = simulate(first, draft({B: "Wrote Python inventory APIs."}), pair())
        self.assertEqual([c[0] for c in calls], [Draft, Draft, Assessment])
        self.assertIn("Wrote Python", result["resume"])
        self.assertNotIn("forged", result["resume"])
        self.assertTrue(result["resume"].startswith("Alex Morgan"))
        result, _ = simulate(first, rounds=1)
        self.assertIsNone(result["after"])
        self.assertNotIn("Worked on SQL", result["resume"])
        self.assertIn("Missing sections", result["stop"])
        with self.assertRaisesRegex(ServiceError, "No usable"):
            simulate(draft({}), rounds=1)

    def test_missing_overview_sections_are_inserted_only_in_candidate(self):
        source = "Name\nExperience\nClient: Example\nJava Developer | 2022\n• Built APIs.\nEducation\nBS"
        layout = Outline(source, [4])
        self.assertEqual(layout.render({}), source)
        changes = {e.id: layout.replacement(e) for e in draft({
            -1: "Engineer building APIs.", -2: "Python", 3: "Software Engineer", 4: "Built services."}).edits}
        text = layout.render(changes)
        self.assertIn("Professional Summary\nEngineer building APIs.\n\nTechnical Skills\nPython\n\nExperience", text)
        self.assertIn("Software Engineer | 2022", text)

    def test_invalid_grading_retries_without_rewriting_or_manufacturing_scores(self):
        invalid = pair()
        invalid.final.unsupported_new_claims = ["Unexplained claim"]
        result, calls = simulate(draft(), invalid, pair(4, "structural"))
        self.assertEqual([c[0] for c in calls], [Draft, Assessment, Assessment])
        self.assertEqual(result["after"], 96)

    def test_incompatible_modes_rejected(self):
        for flags in (dict(single=True), dict(processing="batch"), dict(match=True), dict(model="gpt-6.2-sol")):
            with self.assertRaises(ValueError):
                Rerun(request_id=uuid4().hex, simulation=True, **flags)


class TestQueue(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.q = Queue(home)
        self.addAsyncCleanup(self.q.close)

    async def test_real_to_test_rerun_isolated_and_downloadable(self):
        q = self.q
        with patch.object(progress, "execute", return_value=sample.demo()):
            q.submit(Batch(**payload()))
            await until(lambda: not q.tasks)
        original = q.dashboard()["jobs"][0]
        before = q.file(original["id"], "txt").read_bytes()
        requests = []

        async def fake(client, schema, instructions, data, effort, emit, model, **options):
            requests.append((model, effort, schema))
            emit("checking", tokens=5)
            return draft() if schema is Draft else pair(1)

        def settings(**extra):
            return Rerun(request_id=uuid4().hex, rounds=1, **extra)

        with patch.object(progress, "stream_ask", fake), patch.object(progress.httpx, "AsyncClient"):
            q.rerun(original["id"], settings(simulation=True))
            await until(lambda: not q.tasks)
            item = q.dashboard()["jobs"][0]
            self.assertEqual(item["state"], "done", item)
            self.assertTrue(item["simulation"])
            self.assertFalse(item["target_met"])
            self.assertEqual(item["maximum"], 2)
            self.assertEqual(requests, [(MODEL, "xhigh", Draft), (MODEL, "xhigh", Assessment)])
            self.assertNotIn("/TEST-", item["folder"])
            key = item["id"]
            self.assertTrue(q.file(key, "docx").name.startswith("Alex Morgan - "))
            with ZipFile(q.file(key, "docx")) as doc:
                self.assertFalse(any("footer" in name for name in doc.namelist()))
                self.assertNotIn(b"Fictional", doc.read("word/document.xml"))
            pages = PdfReader(io.BytesIO(q.file(key, "pdf").read_bytes())).pages
            text = " ".join(p.extract_text() for p in pages)
            self.assertIn("Kafka", text)
            self.assertNotIn("TEST ONLY", text)
            self.assertNotIn("Do not submit", q.file(key, "report").read_text())
            self.assertEqual(json.loads(q.row(key)["common"])["resume"], SOURCE)
            with self.assertRaises(ValueError):
                q.rerun(key, settings())
            q.rerun(key, settings(simulation=True))
            await until(lambda: not q.tasks)
            q.delete(key)
            self.assertEqual(q.file(original["id"], "txt").read_bytes(), before)

    async def test_restart_during_grading_saves_draft_without_billing_again(self):
        import asyncio
        waiting = asyncio.Event()

        async def fake(client, schema, *args, **kwargs):
            if schema is Draft:
                return draft()
            waiting.set()
            await asyncio.Event().wait()

        q = self.q
        with patch.object(progress, "stream_ask", fake), patch.object(progress.httpx, "AsyncClient"):
            q.submit(Batch(**payload(), single=False, simulation=True))
            await asyncio.wait_for(waiting.wait(), timeout=5)
            item = q.dashboard()["jobs"][0]
            self.assertEqual(item["state"], "running")
            task = q.tasks[item["id"]]
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            q.recover()
        saved = q.dashboard()["jobs"][0]
        self.assertEqual(saved["state"], "done")
        self.assertIsNone(saved["score"])
        self.assertIn("Recovered", saved["warning"])
        self.assertIn("Kafka replay", q.file(saved["id"], "txt").read_text())
        self.assertEqual(q.db.execute("SELECT COUNT(*) FROM test_drafts").fetchone()[0], 0)

    async def test_legacy_decision_is_visible(self):
        q = self.q
        result = sample.demo()
        result.update(edits=[], stop="Original retained. A required qualification lost support.")
        with patch.object(progress, "execute", return_value=result):
            q.submit(Batch(**payload()))
            await until(lambda: not q.tasks)
        info = json.loads(q.db.execute("SELECT info FROM jobs").fetchone()[0])
        info.pop("reason")
        with q.db:
            q.db.execute("UPDATE jobs SET info=?", (json.dumps(info),))
        self.assertEqual(q.dashboard()["jobs"][0]["reason"], result["stop"])


class AdditionalBlocks(unittest.TestCase):
    def test_date_in_bullet_and_role_without_bullets(self):
        source = ("Example\nExperience\nClient: One\nJava Developer | 2022\n• Built APIs in 2022.\n"
                  "• Built services.\nClient: Two\nFull Stack Developer | 2020\nEducation\nBS")
        layout = Outline(source, [5])
        outline = layout.outline({})
        self.assertNotIn("Built APIs", str(outline))
        targets = [b["id"] for b in outline if b["kind"] == "responsibility"]
        self.assertEqual(len(targets), 3)
        generated = layout.render({i: ("• New work.",) for i in targets})
        self.assertIn("Full Stack Developer | 2020\n• New work.\nEducation\nBS", generated)
