import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from docx import Document
from pypdf import PdfReader

from astra import progress
from astra.batches import Batch, Job, Rerun
from astra.fictional import clean, example_answer, generate
from astra.model import ServiceError
from astra.queue import Queue
from astra.remote import validated
from tests.test_fictional import exercise
from tests.test_queue import payload, until


METRICS = "99.9% availability. Tracked NDCG@10, Recall@K/Precision@5 and MRR@10."


def unusable():
    answer = example_answer()
    for role in answer.roles:
        role.bullets = ["private@example.org"]
    return answer


class Validation(unittest.TestCase):
    def test_metrics_spacing_and_empty_separators_need_no_retry(self):
        answer = example_answer()
        answer.roles[0].bullets = ["", "• " + METRICS.replace(" ", "\u202f\n"), "\t"]
        answer.skills.append(" ")
        answer.review.deductions = []
        result, calls = exercise(answer, improve=True)
        self.assertEqual(len(calls), 1)
        self.assertIn("• " + METRICS, result["resume"])
        self.assertEqual(result["after"], 100)
        self.assertEqual(clean("1) 42.5%\u00a0gain\u200b"), "42.5% gain")

    def test_metric_exemption_does_not_hide_contact_information(self):
        for value in ("recall@10.example", "x.recall@K", "someone＠example.org", "@handle",
                      "https://example.org", "(512) 555-0140", "recall@10\u200b.example"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                clean(METRICS + " " + value)

    def test_partial_draft_keeps_fixed_details_without_score_or_rejected_text(self):
        answer = example_answer()
        answer.roles[0].bullets[1] = "private@example.org"
        answer.roles[1].bullets = []
        answer.skills = []
        answer.summary = "x" * 1601
        result, calls = exercise(answer)
        self.assertEqual(len(calls), 1)
        self.assertIn("alex@example.org", result["resume"])
        self.assertIn("Harbor Supply", result["resume"])
        self.assertIn(answer.roles[0].bullets[0], result["resume"])
        self.assertNotIn("Technical Skills", result["resume"])
        self.assertNotIn("private@example.org", str(result))
        self.assertIn("Professional summary omitted (1601", result["report"])
        self.assertIn("Role 1 bullet 2 omitted (possible email", result["stop"])
        self.assertIn("Role 2 bullet list", result["report"])
        self.assertIsNone(result["after"])
        self.assertEqual(result["scores"], {})

    def test_optional_repair_gets_field_and_reason_then_restores_score(self):
        bad = example_answer()
        bad.skills[0] = "hidden\x00text"
        result, calls = exercise(bad, example_answer(), improve=True)
        self.assertIn("Skill 1 omitted (unsupported character U+0000)", calls[1]["repair"])
        self.assertNotIn("hidden", str(calls[1]))
        self.assertEqual(result["after"], 95)

    def test_failed_correction_preserves_first_draft(self):
        for first, score in [(example_answer(), 95), (example_answer(), None)]:
            if score is None:
                first.summary = ""
            result, _ = exercise(first, unusable(), improve=True)
            self.assertIn(first.roles[0].bullets[0], result["resume"])
            self.assertEqual(result["after"], score)
            self.assertIn("Pass 2", result["report"])
            self.assertNotIn("private@example.org", str(result))

    def test_no_safe_assignment_or_bullets_explains_both_failures(self):
        wrong = example_answer()
        wrong.roles.pop()
        with self.assertRaises(ServiceError) as err:
            exercise(wrong, unusable(), improve=True)
        self.assertIn("Expected 2 fixed roles", str(err.exception))
        self.assertIn("No usable role responsibilities", str(err.exception))
        self.assertNotIn("private@example.org", str(err.exception))

    def test_partial_draft_is_checkpointed_before_paid_correction(self):
        drafts = []
        steps = generate(payload()["resume"], "Search", keep_details=True, improve=True, checkpoint=drafts.append)
        next(steps)
        answer = example_answer()
        answer.roles[0].bullets.append("private@example.org")
        steps.send(answer)
        self.assertEqual(len(drafts), 1)
        self.assertIsNone(drafts[0]["after"])
        self.assertIn("Role 1 bullet 3", drafts[0]["stop"])
        self.assertNotIn("private@example.org", str(drafts))
        steps.close()

    def test_batch_preserves_usable_text_without_scoring_omissions(self):
        answer = example_answer()
        answer.roles[0].bullets = [METRICS, "private@example.org"]
        job = Job(job="Search", resume="Unused", selected=[], generated=True)
        response = dict(status="completed", output=[dict(type="message", content=[
            dict(type="output_text", text=answer.model_dump_json())])])
        result = validated(job, response)
        self.assertIn(METRICS, result["resume"])
        self.assertNotIn("private@example.org", str(result))
        self.assertIsNone(result["after"])


class Recovery(unittest.IsolatedAsyncioTestCase):
    async def test_failed_job_reruns_with_automatic_correction_and_downloads(self):
        q = Queue(self.enterContext(tempfile.TemporaryDirectory()))
        self.addAsyncCleanup(q.close)
        efforts = []

        async def fake(client, schema, instructions, data, effort, emit, model, **kwargs):
            efforts.append(effort)
            if len(efforts) <= 2:
                return unusable()
            answer = example_answer()
            answer.roles[0].bullets[0] = METRICS
            return answer

        with patch.object(progress.httpx, "AsyncClient"), patch.object(progress, "stream_ask", fake):
            q.submit(Batch(**payload(), generated=True, keep_details=True, effort="xhigh", improve=True))
            await until(lambda: not q.tasks)
            old = q.dashboard()["jobs"][0]
            self.assertEqual(old["state"], "failed")
            q.rerun(old["id"], Rerun(request_id=uuid4().hex, generated=True, keep_details=True))
            await until(lambda: not q.tasks)
        self.assertEqual(efforts, ["xhigh", "xhigh", "low", "low"])
        new, original = q.dashboard()["jobs"]
        self.assertEqual(original["state"], "failed")
        self.assertEqual(new["state"], "done")
        self.assertEqual(new["score"], 95)
        self.assertEqual([t["saved"] for t in new["timings"]], [True, False])
        self.assertEqual([t["score"] for t in new["timings"]], [95, None])
        text = q.file(new["id"], "txt").read_text()
        self.assertIn("alex@example.org", text)
        self.assertIn(METRICS, text)
        word = Document(q.file(new["id"], "docx"))
        pdf = PdfReader(q.file(new["id"], "pdf"))
        for exported in (" ".join(p.text for p in word.paragraphs),
                         " ".join(p.extract_text() for p in pdf.pages)):
            self.assertIn(METRICS, " ".join(exported.split()))
