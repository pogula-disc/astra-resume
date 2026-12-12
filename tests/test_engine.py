import json
import os
import unittest
from unittest.mock import patch

import httpx

from astra.engine import apply, literal, run
from astra.layout import Layout, inspect
from astra.model import Deduction, Edit, Review, Revision, Term, ServiceError, ask
from astra.sample import demo, example

SOURCE = example()["resume"]
IDS = [r["id"] for r in inspect(SOURCE) if r["selected"]]
SUMMARY, SKILLS, A, _, B, _ = IDS
LAYOUT = Layout(SOURCE, IDS)


def edit(i=SUMMARY, text="Built order APIs.", sources=None):
    return Revision(edits=[Edit(id=i, lines=[text], sources=[i] if sources is None else sources)])


def grade(points=0, closure="rewrite"):
    deductions = [] if not points else [Deduction(dimension="Recruiter", points=points, gap="Unclear fit",
        jd_evidence="API work", fix="Show order API ownership", location="Summary", closure=closure)]
    return Review(requirements=["APIs"], terms=[Term(keyword="APIs", conceptual_match=True,
        strength="demonstrated", evidence="Orders")], deductions=deductions, recruiter_scan="Backend",
        quality="Clear", explanation="API work", unsupported_new_claims=[])


def pipeline(*items, rounds=3):
    queue = iter(items)

    def fake(schema, instructions, data):
        item = next(queue)
        if isinstance(item, Exception):
            raise item
        assert isinstance(item, schema)
        return item

    return run(SOURCE, "Build APIs", IDS, rounds, call=fake)


class Protection(unittest.TestCase):
    def test_two_clients(self):
        self.assertEqual(len(LAYOUT.slots), 4)
        self.assertEqual(LAYOUT.render({}), SOURCE)
        result = demo()
        locked = [r["text"] for r in inspect(SOURCE) if not r["selected"] and r["text"]]
        self.assertEqual([s for s in result["resume"].splitlines() if s in locked], locked)
        self.assertEqual(len(result["edits"]), 4)
        self.assertNotIn("Kubernetes", result["resume"])
        self.assertEqual((result["before"], result["after"]), (83, 94))

    def test_profile_education_and_contact(self):
        rows = inspect("Profile\n• Keep\nProfessional Summary\nSoftware engineer with hands-on payments expertise."
                       "\nme@test.com\nEducation: BS\n• Keep\nExperience\nRole: SRE\n• Tune queries\n"
                       "Certifications\n• Keep")
        self.assertEqual([r["text"] for r in rows if r["allowed"]],
                         ["Software engineer with hands-on payments expertise.", "• Tune queries"])

    def test_reject_metadata_even_in_skills(self):
        rows = inspect("Skills\nJan 2020 – Present\n(512) 555-0123\nSenior Software Engineer\nClient: Firm\nRole: Engineer")
        self.assertFalse(any(r["allowed"] for r in rows))
        with self.assertRaises(ValueError):
            Layout(SOURCE, [0])

    def test_mask_and_unselected(self):
        payload = str(LAYOUT.for_model({}))
        self.assertNotIn("alex@example.org", payload)
        self.assertNotIn("555-0140", payload)
        with self.assertRaises(ValueError):
            apply(Layout(SOURCE, [SUMMARY]), {}, edit(A), False)

    def test_bad_patches(self):
        for revision in [edit(0), edit(A, sources=[B]), edit(A, "Client: Other"), edit(A, "Jan 2025"),
                         edit(A, "Made payments 99% faster."), edit(A, "text\nEducation"), edit(A, ""),
                         edit(A, sources=[]), Revision(edits=edit().edits * 2)]:
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                apply(LAYOUT, {}, revision, False)

    def test_calibration_still_locks_dates(self):
        self.assertIn(A, apply(LAYOUT, {}, edit(A, "Reduced latency by 37%."), True))
        with self.assertRaises(ValueError):
            apply(LAYOUT, {}, edit(A, "Worked since 2015."), True)

    def test_client_without_experience_heading(self):
        rows = inspect("Name\nClient: One\n• Built APIs\nClient: Two\n• Tuned SQL")
        self.assertEqual([r["id"] for r in rows if r["selected"]], [2, 4])

    def test_contact_mask(self):
        data = "https://example.org/secret\nfirst.last@secret.example\nSkills\nTechnologies: Python"
        layout = Layout(data, [3])
        self.assertNotIn("secret", str(layout.for_model({})))
        self.assertEqual(layout.render({}), data)

    def test_jd_copy(self):
        jd = "Own distributed payment systems and build high quality APIs for all our merchant partners"
        with self.assertRaises(ValueError):
            apply(LAYOUT, {}, edit(A, jd), False, jd)

    def test_literal(self):
        for word in ["C++", "C#", ".NET", "Spring Boot"]:
            self.assertTrue(literal(word, "C++, C#, .NET, Spring\nBoot"))
        self.assertFalse(literal("Java", "JavaScript"))
        self.assertFalse(literal("C", "C++"))


class Loop(unittest.TestCase):
    def test_lowest_and_reconcile(self):
        r = grade(12)
        r.deductions.append(r.deductions[0].model_copy(update={"dimension": "Machine", "points": 5}))
        self.assertEqual(r.score, 88)
        self.assertEqual(r.scores, dict(Machine=95, Recruiter=88, Engineering=100))

    def test_two_rounds(self):
        r = pipeline(grade(20), edit(), grade(8), edit(text="Built Python order APIs."), grade())
        self.assertEqual(r["after"], 100)
        self.assertIn("No residual gaps", r["report"])
        self.assertEqual(len(r["history"]), 2)

    def test_fixed_gap_stops(self):
        r = pipeline(grade(10, "structural"))
        self.assertEqual(r["resume"], SOURCE)
        self.assertEqual(r["after"], 90)

    def test_worse_rejected_and_limited(self):
        r = pipeline(grade(20), edit(), grade(6), edit(text="Other work."), grade(30), rounds=2)
        self.assertEqual(r["after"], 94)
        self.assertEqual(r["status"], "Draft")
        self.assertNotIn("Other work.", r["resume"])

    def test_unsupported_rejected(self):
        review = grade()
        review.unsupported_new_claims.append("Unsupported ownership")
        r = pipeline(grade(20), edit(), review, rounds=1)
        self.assertEqual(r["resume"], SOURCE)
        self.assertEqual(r["after"], 80)

    def test_rubric_drift(self):
        bad = grade()
        bad.requirements = ["Different role"]
        r = pipeline(grade(20), edit(), bad, rounds=1)
        self.assertEqual(r["after"], 80)

    def test_invalid_deductions(self):
        for n in (-1, 101):
            with self.assertRaises(ValueError):
                grade(n).validate_review()

    def test_interruption_preserves_best(self):
        r = pipeline(grade(20), edit(), grade(4), ServiceError("Timeout"))
        self.assertEqual(r["after"], 96)
        self.assertIn("Interrupted", r["stop"])

    def test_report_order(self):
        report = demo()["report"]
        positions = [report.index(f"\n{i}. ") for i in range(1, 13)]
        self.assertEqual(positions, sorted(positions))


@patch.dict(os.environ, OPENAI_API_KEY="offline-test")
class Transport(unittest.TestCase):
    @patch("astra.model.httpx.post")
    def test_real_http_contract_with_stub(self, post):
        post.return_value = httpx.Response(200, json={"status":"completed", "output":[
            {"type":"reasoning"}, {"type":"message","content":[
                {"type":"output_text","text":grade().model_dump_json()}]}]})
        self.assertEqual(ask(Review, "grade", {}).score, 100)
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["model"], "gpt-6.3-astra")
        self.assertEqual(body["reasoning"], {"effort":"xhigh"})
        self.assertFalse(body["store"])
        self.assertTrue(body["text"]["format"]["strict"])
        self.assertNotIn("offline-test", json.dumps(body))

    @patch("astra.model.httpx.post")
    def test_no_fallback_or_raw_error(self, post):
        post.return_value = httpx.Response(403, text="private detail")
        with self.assertRaises(ServiceError) as ctx:
            ask(Review, "grade", {})
        self.assertNotIn("private detail", str(ctx.exception))
        self.assertEqual(post.call_count, 1)

    @patch("astra.model.httpx.post")
    def test_incomplete(self, post):
        post.return_value = httpx.Response(200, json={"status":"incomplete"})
        with self.assertRaises(ServiceError):
            ask(Review, "grade", {})
