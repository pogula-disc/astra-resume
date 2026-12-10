import json
import tempfile
import unittest
from unittest.mock import patch

from astra import progress
from astra.batches import Batch
from astra.queue import Queue
from tests.test_queue import payload, until

from astra.engine import run
from astra.matching import ReviewWithFixes, Verification
from astra.model import Revision, ServiceError
from tests.test_engine import SOURCE, IDS, A, B, SKILLS, edit, grade
from tests.test_matching import JD, MISSING, comparison, rewrite


def fixes(changes=None):
    first = comparison()
    first.initial = grade(8)
    changes = changes or edit(SKILLS, "Python, FastAPI, PostgreSQL, SQL, AWS", [SKILLS, A])
    return ReviewWithFixes(**first.model_dump(), fixes=changes)


def verified(points=1):
    checks = [c.model_dump(include={"need", "candidate", "next_step"}) for c in comparison().checks]
    return Verification(checks=checks, prefer="candidate", reason="Specific, supported tools.",
                        final=dict(changed_terms=[], **grade(points).model_dump(exclude={"terms", "requirements"})))


def execute(*responses):
    replies = iter([rewrite(), *responses])
    calls = []

    def fake(schema, instructions, data):
        calls.append(data)
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        assert isinstance(reply, schema)
        return reply

    return run(SOURCE, JD, IDS, match=True, refine=True, call=fake), calls


class Corrections(unittest.TestCase):
    def test_rescores_exact_corrected_text_without_previous_scores(self):
        check = verified()
        check.checks[2].next_step = "Confirm deployment evidence."
        result, calls = execute(fixes(), check)
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[1]["candidate"], calls[2]["retained"])
        self.assertNotIn("deductions", str(calls[2]))
        self.assertIn("Python, FastAPI, PostgreSQL", str(calls[2]["candidate"]))
        self.assertIn("Python, FastAPI, PostgreSQL", result["resume"])
        self.assertTrue(result["edits"][0]["after"][0].startswith("Built Python order APIs with FastAPI"))
        self.assertEqual([v["Recruiter"] for v in result["score_stages"].values()], [92, 97, 99, 99])
        self.assertEqual(result["scores"], result["score_stages"]["Saved"])
        self.assertEqual(result["fit"]["items"][2]["next_step"], check.checks[2].next_step)
        self.assertIn("Reviewer corrections applied", result["report"])

    def test_skip_extra_call_for_empty_identical_or_invalid_fixes(self):
        for change in (Revision(edits=[]), rewrite(), edit(0), edit(A, sources=[B]), edit(A, "Improved 88%.")):
            result, calls = execute(fixes(change))
            self.assertEqual(len(calls), 2)
            self.assertNotIn("Correction", result["score_stages"])
            self.assertEqual(result["after"], 97)
            self.assertTrue(result["resume"].startswith("Alex Morgan"))

    def test_lower_scores_unsupported_claims_lost_evidence_or_veto_keep_first(self):
        lower, unsupported, lost, veto = verified(4), verified(), verified(), verified()
        unsupported.final.unsupported_new_claims = ["Added scope"]
        lost.checks[0].candidate = MISSING
        veto.prefer = "retained"
        for check in (lower, unsupported, lost, veto):
            result, _ = execute(fixes(), check)
            self.assertIn("Correction skipped", result["stop"])
            self.assertEqual(result["after"], 97)
            self.assertNotIn("Python, FastAPI, PostgreSQL", result["resume"])
            self.assertEqual(result["fit"]["counts"]["shown"], 2)
            self.assertEqual(result["score_stages"]["Saved"], result["score_stages"]["First draft"])

    def test_failed_recheck_or_changed_criteria_keep_reviewed_version(self):
        invalid = verified()
        invalid.checks.pop()
        for answer in (invalid, ServiceError("HTTP 429")):
            result, _ = execute(fixes(), answer)
            self.assertTrue(result["correction_warning"])
            self.assertEqual(result["after"], 97)
            self.assertNotIn("Python, FastAPI, PostgreSQL", result["resume"])

    def test_repair_can_recover_from_rejected_first_draft(self):
        first = fixes(edit(text="Developed Python order APIs with PostgreSQL.", sources=[A]))
        first.final.unsupported_new_claims = ["Check wording"]
        result, calls = execute(first, verified())
        self.assertNotIn("retained", calls[-1])
        self.assertIn("Developed Python order APIs", result["resume"])
        self.assertEqual(result["after"], 99)

    def test_refinement_requires_job_match(self):
        with self.assertRaises(ValueError):
            run(SOURCE, JD, IDS, refine=True)


class QueuedCorrections(unittest.IsolatedAsyncioTestCase):
    async def test_three_calls_persist_only_verified_export_and_saved_scores(self):
        replies = iter([rewrite(), fixes(), verified()])

        async def fake(client, schema, instructions, data, effort, emit, model):
            return schema.model_validate_json(next(replies).model_dump_json())

        self.enterContext(patch.object(progress.httpx, "AsyncClient"))
        self.enterContext(patch.object(progress, "stream_ask", fake))
        with tempfile.TemporaryDirectory() as home:
            queue = Queue(home)
            try:
                body = payload()
                body["postings"][0]["job"] = JD
                batch = Batch(**body, single=False, match=True, refine=True)
                queue.submit(batch)
                self.assertEqual(queue.submit(batch), batch.request_id)
                with self.assertRaises(ValueError):
                    queue.submit(batch.model_copy(update={"refine": False}))
                await until(lambda: not queue.tasks)
                job, = queue.dashboard()["jobs"]
                self.assertEqual(job["state"], "done")
                self.assertEqual((job["calls"], job["maximum"]), (3, 3))
                result = json.loads(queue.row(job["id"])["result"])
                self.assertEqual(job["scores"], result["score_stages"]["Saved"])
                self.assertEqual(job["score"], 99)
                self.assertEqual(queue.file(job["id"], "txt").read_text(), result["resume"])
                self.assertIn("Python, FastAPI, PostgreSQL", result["resume"])
            finally:
                await queue.close()
