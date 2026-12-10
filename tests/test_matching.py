import json
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from astra import candidate, progress, profiles
from astra.batches import Rerun
from astra.engine import run
from astra.matching import Comparison, Evidence, Requirement, contains
from astra.model import Reassessment, Revision, ServiceError
from astra.queue import Queue
from tests.test_engine import SOURCE, IDS, A, B, edit, grade
from tests.test_queue import until

JD = "Python APIs required. Kubernetes preferred. Must work onsite. SQL tuning required."
MISSING = Evidence(strength="missing", block=-1, quote="")


def shown(block, quote):
    return Evidence(strength="shown", block=block, quote=quote)


def item(kind, name, excerpt, old=MISSING, new=MISSING):
    return Requirement(kind=kind, need=name, posting_quote=excerpt, original=old, candidate=new,
                       next_step="What relevant work can you document?")


def comparison():
    return Comparison(
        checks=[item("required", "Python", "Python APIs required", shown(A, "Python order APIs"),
                     shown(A, "Python order APIs")),
                item("required", "SQL", "SQL tuning required", shown(B, "PostgreSQL indexes"),
                     shown(B, "PostgreSQL indexes")),
                item("preferred", "Kubernetes", "Kubernetes preferred"),
                item("screening", "Onsite", "Must work onsite", shown(A, "Python"), shown(B, "SQL"))],
        prefer="candidate", reason="Clearer summary.", initial=grade(),
        final=Reassessment(changed_terms=[], **grade(3).model_dump(exclude={"terms", "requirements"})))


def rewrite():
    return edit(text="Built Python order APIs with FastAPI and PostgreSQL.", sources=[A])


def generate(answer, revision=None):
    responses = iter([revision or rewrite(), answer])
    return run(SOURCE, JD, IDS, call=lambda *_: next(responses), match=True)


class EvidenceChecks(unittest.TestCase):
    def test_improvement_can_win_even_against_a_perfect_internal_score(self):
        result = generate(comparison())
        self.assertTrue(result["edits"])
        self.assertEqual((result["before"], result["after"]), (100, 97))
        self.assertEqual(result["fit"]["counts"],
                         dict(required=2, shown=2, screening=1, gaps=0, unchecked=0))
        self.assertEqual([i["status"] for i in result["fit"]["items"]], ["shown", "shown", "missing", "confirm"])
        self.assertFalse(result["fit"]["items"][-1]["evidence"])
        self.assertNotIn("Must work onsite", result["resume"])
        self.assertIn("Must work onsite", result["report"])

    def test_higher_grade_cannot_erase_required_evidence(self):
        answer = comparison()
        answer.initial = grade(40)
        answer.checks[0].candidate = shown(B, "Python order APIs")  # right words, wrong client
        result = generate(answer)
        self.assertEqual(result["resume"], SOURCE)
        self.assertIn("lost traceable", result["stop"])
        self.assertEqual(result["fit"]["items"][0]["evidence"], "Python order APIs")

    def test_fabricated_quotes_and_partial_evidence_never_count_as_covered(self):
        answer = comparison()
        answer.checks[0].original = shown(A, "fictional proof")
        answer.checks[1].posting_quote = "fictional requirement"
        answer.checks[2].original = Evidence(strength="partial", block=A, quote="FastAPI")
        answer.checks[2].candidate = shown(A, "FastAPI")
        fit = generate(answer)["fit"]
        self.assertEqual(fit["counts"]["shown"], 0)
        self.assertEqual(fit["counts"]["unchecked"], 2)
        self.assertEqual(fit["items"][2]["status"], "partial")
        self.assertFalse(fit["items"][1]["posting"])

    def test_quotes_respect_skill_boundaries_and_collapse_whitespace(self):
        self.assertFalse(contains("javascript", "Java"))
        self.assertFalse(contains("c++", "C"))
        self.assertTrue(contains("java and c#", "Java   and C#"))

    def test_title_alone_cannot_establish_a_requirement(self):
        answer = comparison()
        answer.checks[0].posting_quote = "Engineer"
        replies = iter([rewrite(), answer])
        result = run(SOURCE, "Target job title: Engineer\n"+JD, IDS, call=lambda *_: next(replies), match=True)
        self.assertEqual(result["fit"]["items"][0]["status"], "check")

    def test_no_requirements_never_implies_a_perfect_match(self):
        answer = comparison()
        answer.checks = []
        self.assertEqual(generate(answer)["fit"]["counts"]["required"], 0)

    def test_reviewer_veto_and_missing_original_support(self):
        answer = comparison()
        answer.final.unsupported_new_claims = ["Added ownership"]
        self.assertEqual(generate(answer)["resume"], SOURCE)
        answer = comparison()
        answer.prefer = "original"
        self.assertEqual(generate(answer)["resume"], SOURCE)
        answer = comparison()
        answer.checks[0].original = MISSING
        self.assertEqual(generate(answer)["resume"], SOURCE)

    def test_locked_edits_cross_client_numbers_and_failed_verification(self):
        for revision in (edit(0, "Change name"), edit(A, sources=[B]), edit(A, "Reduced latency 88%.")):
            self.assertEqual(generate(comparison(), revision)["resume"], SOURCE)
        def fail(schema, *_):
            if schema is Revision:
                return rewrite()
            raise ServiceError("verification unavailable")
        with self.assertRaises(ServiceError):
            run(SOURCE, JD, IDS, call=fail, match=True)
        for setting in ("single", "calibration"):
            with self.assertRaises(ValueError):
                run(SOURCE, JD, IDS, match=True, **{setting: True})


class SavedMatch(unittest.IsolatedAsyncioTestCase):
    async def test_profile_and_rerun_with_real_queue_and_mocked_model(self):
        calls = []

        async def fake(client, schema, instructions, data, effort, emit, model):
            calls.append((schema, instructions, data))
            return rewrite() if schema is Revision else comparison()

        self.enterContext(patch.object(progress.httpx, "AsyncClient"))
        with tempfile.TemporaryDirectory() as home, patch.object(progress, "stream_ask", fake):
            q = Queue(home)
            try:
                facts, duties = candidate.extract(SOURCE)
                key = q.profiles.save(profiles.Save(resume=SOURCE, revision=facts["revision"], confirmed=True))
                body = profiles.Generate(revision=facts["revision"], request_id=uuid4().hex,
                                         postings=[dict(title="Engineer", job=JD)], single=False,
                                         match=True, tailor_overview=True)
                batch = q.profiles.batch(key, body)
                self.assertEqual(batch.selected, duties)
                for _ in range(2):
                    q.submit(batch, profile_id=key)
                await until(lambda: not q.tasks)
                first, = q.dashboard()["jobs"]
                self.assertEqual(first["state"], "done", first)
                self.assertEqual(first["fit"]["shown"], 2)
                self.assertEqual((first["calls"], first["maximum"]), (2, 2))
                result = json.loads(q.row(first["id"])["result"])
                self.assertEqual(result["fit"]["items"][0]["source"], "Python order APIs")
                self.assertEqual(q.profiles.detail(key)["source"], SOURCE)
                q.rerun(first["id"], Rerun(request_id=uuid4().hex, match=True, tailor_overview=True))
                await until(lambda: not q.tasks)
                for j in q.dashboard()["jobs"]:
                    self.assertEqual(q.job(j["id"]).selected, IDS)
                    self.assertEqual(j["state"], "done")
                self.assertEqual([s for s, _, _ in calls], [Revision, Comparison]*2)
                self.assertIn("previous_draft", calls[2][2])
                for _, instructions, data in calls[1::2]:
                    self.assertEqual(set(data), {"mode", "jd", "original", "candidate"})
                    self.assertNotIn("99", instructions)
            finally:
                await q.close()
