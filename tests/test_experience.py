from datetime import date, datetime
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from astra import fictional, files
from astra.batches import Batch
from astra.experience import total_experience
from astra.manual import ManualProfile
from astra.queue import Queue, documents
from astra.remote import request_line, validated
from tests.test_prefill import SOURCE, suggestions
from tests.test_queue import payload

TODAY = date(2026, 12, 11)
TOTAL = "12+ years"
PHRASE = TOTAL + " of professional experience"


def duration(*dates):
    return total_experience([dict(dates=value) for value in dates], TODAY)


class CalendarMonths(unittest.TestCase):
    def test_import_and_manual_count_only_work_history(self):
        # Five roles, including a repeated employer and a break in April 2022.
        # The candidate started school three years before the first job.
        for source in (SOURCE, ManualProfile.model_validate(suggestions(SOURCE))):
            fields = fictional.fixed_details(source, as_of=TODAY)
            self.assertEqual(fields["experience"], TOTAL)

    def test_duplicate_nested_concurrent_and_split_periods(self):
        self.assertEqual(duration("Jul 2020 – Jun 2021", "Jan 2020 – Dec 2020",
                                  "Feb 2020 – Apr 2020", "Jan 2020 – Dec 2020"), "1+ years")
        self.assertEqual(duration("Jan 2023 – Mar 2023 / May 2023 – Jun 2023",
                                  "Mar 2023 – Mar 2023"), "less than 1 year")

    def test_inclusive_months_formats_and_future_cap(self):
        self.assertEqual(duration("December 2026 – Current"), "less than 1 year")
        self.assertEqual(duration("01/2026 through 12/2026"), "1+ years")
        self.assertEqual(duration("Sept. ’25 to now"), "1+ years")
        self.assertEqual(duration("2026-01-13 - 2026-04-02", "05/01/2026 – 05/31/2026"), "less than 1 year")
        self.assertEqual(duration("2026-11 – 2027-01", "Jan 2028 – Dec 2029"), "less than 1 year")
        self.assertEqual(duration("Jan 2025 – Jan 2026"), "1+ years")
        for end, expected in (("Nov 2025", "9+ years"), ("Dec 2025", "10+ years"),
                              ("Feb 2026", "10+ years"), ("Nov 2026", "10+ years"),
                              ("Dec 2026", "11+ years")):
            with self.subTest(end=end):
                self.assertEqual(duration(f"Jan 2016 – {end}"), expected)

    def test_approximate_years_and_incomplete_history(self):
        self.assertEqual(duration("2019-2023"), "about 4 years")
        self.assertEqual(duration("2020 – 2022", "Jan 2020 – Dec 2022"), "3+ years")
        for invalid in ("", "May 2015", "13/2022 - Present", "July 2024 – Feb 2024",
                        "unknown – 2012", "02/30/2017 – 12/31/2017"):
            with self.subTest(invalid=invalid):
                self.assertIsNone(duration("Jan 2025 – Present", invalid))
        self.assertIsNone(duration())


def draft(data, summary):
    answer = fictional.example_answer()
    answer.summary = summary
    answer.roles = [answer.roles[0].model_copy(update=role) for role in data["fixed_roles"]]
    answer.education = data["fixed_education"]
    return answer


class Summary(unittest.TestCase):
    def test_conflicting_tenure_is_replaced_without_changing_a_project_duration(self):
        fixed = fictional.fixed_details(SOURCE, as_of=TODAY)
        for wording in ("7 years of hands-on experience", "a decade of experience",
                        "eight years", "10+ years and 2 months", "12 years and 8 months of experience"):
            with self.subTest(wording=wording):
                answer = draft({"fixed_roles": fixed["roles"], "fixed_education": fixed["education"]},
                               f"Engineer with {wording} in payments. Delivered a migration in 2 months.")
                resume, issues = fictional.render(answer, fixed)
                self.assertFalse(issues)
                self.assertIn(f"Engineer with {PHRASE} in payments. Delivered a migration in 2 months.", resume)

    def test_both_passes_checkpoints_and_exports_share_calculated_total(self):
        drafts = []
        steps = fictional.generate(SOURCE, "Minimum 20 years of experience", True,
                                   checkpoint=drafts.append, as_of=TODAY)
        _, _, instructions, data = next(steps)
        self.assertIn(PHRASE, instructions)
        first = draft(data, "Engineer with over 20 years of experience building services.")
        _, _, correction, data = steps.send(first)
        self.assertIn(PHRASE, correction)
        self.assertIn("Engineer with " + PHRASE + " building services.", drafts[0]["resume"])
        second = draft(data, "Senior engineer with " + PHRASE + ". Cut rollout time to 2 months.")
        second.review.deductions = []
        with self.assertRaises(StopIteration) as done:
            steps.send(second)
        result = done.exception.value
        self.assertIn(second.summary, result["resume"])
        self.assertEqual(result["resume"].count(PHRASE), 1)
        self.assertNotIn("20 years", result["resume"])
        outputs, warnings = documents(result)
        self.assertEqual(warnings, [])
        for fmt in ("txt", "report", "docx", "pdf"):
            data = outputs[fmt]
            text = data.decode() if fmt in ("txt", "report") else files.extract("resume." + fmt, data)
            self.assertIn(PHRASE, " ".join(text.split()), fmt)

    def test_repair_keeps_total_even_if_model_omits_it(self):
        steps = fictional.generate(SOURCE, "Build services", True, as_of=TODAY)
        data = next(steps)[3]
        _, _, instructions, data = steps.send(draft(data, ""))
        self.assertIn("repair", data)
        self.assertIn(PHRASE, instructions)
        with self.assertRaises(StopIteration) as done:
            steps.send(draft(data, "Engineer building payment services."))
        self.assertIn("Professional Summary\n" + PHRASE, done.exception.value["resume"])

    def test_incomplete_dates_do_not_invent_a_total_or_block_generation(self):
        manual = ManualProfile(name="Candidate", roles=[dict(client="Shop")])
        steps = fictional.generate(manual, "Must have 15 years", True, improve=False, as_of=TODAY)
        _, _, instructions, data = next(steps)
        self.assertIn("do not estimate", instructions)
        with self.assertRaises(StopIteration) as done:
            steps.send(draft(data, "Engineer with 15+ years of experience in payments."))
        self.assertIn("Engineer with professional experience in payments.", done.exception.value["resume"])


class BatchDate(unittest.IsolatedAsyncioTestCase):
    @patch.dict(os.environ, OPENAI_API_KEY="offline")
    async def test_submission_month_stays_fixed_for_remote_validation(self):
        q = Queue(self.enterContext(tempfile.TemporaryDirectory()))
        self.addAsyncCleanup(q.close)
        q.closing = True
        with patch("astra.queue.time.time", return_value=datetime(2024, 2, 29, 12).timestamp()):
            q.submit(Batch(**payload(), generated=True, keep_details=True, processing="batch"))
        key = q.dashboard()["jobs"][0]["id"]
        request = json.loads(request_line(key, q.job(key)))["body"]
        phrase = "4+ years of professional experience"
        self.assertIn(phrase, request["instructions"])
        answer = fictional.example_answer()
        output = dict(type="message", content=[dict(type="output_text", text=answer.model_dump_json())])
        result = validated(q.job(key), dict(status="completed", output=[output]))
        self.assertIn(phrase, result["resume"])
