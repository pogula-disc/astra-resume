import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from astra import candidate, prefill
from astra.manual import ManualProfile
from astra.web import app
from tests.test_candidate import SOURCE as TITLED

SOURCE = """Avery Chen
Austin, TX | avery@example.org | +1 (512) 555-0140
linkedin.com/in/avery | github.com/avery
Profile
Backend engineer.
Professional Summary
Old summary.
Professional Experience
Client: Blue Retail (Seattle, WA)
Jan 2024 – Present
• Built order APIs.
Client: Twin Bank (Plano, TX)
May 2022 – Dec 2023
Client: Twin Bank (Dallas, TX)
Jan 2020 – Mar 2022
Client: West Finance (Bay Area, CA)
Jun 2017 – Dec 2019
Client: Wind Systems (Chennai, India)
Apr 2014 – May 2017
Education
West University
Master's in Information Assurance | Jan 2016 – May 2017
ABCD City
Bachelor of Computer Science | Jan 2011 – Dec 2015"""


def suggestions(text):
    return prefill.fields(candidate.extract(text)[0], text)


class ImportFields(unittest.TestCase):
    def test_repeated_employers_date_ranges_and_multiline_education(self):
        fields = ManualProfile.model_validate(suggestions(SOURCE))
        self.assertEqual(fields.name, "Avery Chen")
        self.assertEqual(fields.email, "avery@example.org")
        self.assertEqual(fields.phone, "+1 (512) 555-0140")
        self.assertEqual(fields.location, "Austin, TX")
        self.assertEqual(fields.linkedin, "linkedin.com/in/avery")
        self.assertEqual(fields.website, "github.com/avery")
        self.assertEqual(fields.profile, "Backend engineer.")
        self.assertEqual(len(fields.roles), 5)
        self.assertEqual(fields.roles[0].model_dump(), dict(client="Blue Retail", location="Seattle, WA",
                         title="", start="Jan 2024", end="Present"))
        self.assertEqual([role.label for role in fields.roles[1:3]],
                         ["Twin Bank (Plano, TX)", "Twin Bank (Dallas, TX)"])
        self.assertEqual(fields.roles[4].dates, "Apr 2014 – May 2017")
        self.assertEqual(len(fields.education), 2)
        self.assertEqual(fields.education[0].model_dump(), dict(school="West University", location="",
                         degree="Master's", field="Information Assurance", start="Jan 2016", end="May 2017"))
        self.assertEqual(fields.education[1].model_dump(), dict(school="ABCD City", location="",
                         degree="Bachelor", field="Computer Science", start="Jan 2011", end="Dec 2015"))

    def test_known_titles_and_single_graduation_date(self):
        fields = ManualProfile.model_validate(suggestions(TITLED))
        self.assertEqual(fields.roles[0].title, "Senior Software Engineer")
        self.assertEqual(fields.roles[1].dates, "07/2019 – 02/2022")
        self.assertEqual(fields.education[0].line, "BS, Computer Science | Example University | May 2019")
        self.assertEqual(fields.profile, "Keep this profile.")
        self.assertEqual(fields.website, "")

    def test_education_layouts_and_explicit_locations(self):
        source = """Avery Chen
Location: London, UK
Professional Experience
Client: Blue Retail | Location: Paris, France
2020 to current
Education
B.S. Computer Science, Example University | 2018
City College (London, UK)
MS | Data Science | 2019 – 2021"""
        fields = ManualProfile.model_validate(suggestions(source))
        self.assertEqual(fields.location, "London, UK")
        self.assertEqual(fields.roles[0].label, "Blue Retail (Paris, France)")
        self.assertEqual(fields.roles[0].dates, "2020 – Present")
        self.assertEqual(fields.fixed()["education"], [
            "B.S., Computer Science | Example University | 2018",
            "MS, Data Science | City College, London, UK | 2019 – 2021"])

    def test_partial_import_still_provides_editable_fields(self):
        fields = suggestions("Avery Chen\navery@example.org")
        self.assertEqual(fields["email"], "avery@example.org")
        self.assertEqual(fields["roles"], [])
        self.assertEqual(fields["education"], [])

    def test_draft_and_confirmed_import_open_in_editor_and_save_in_place(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, ASTRA_HOME=home, OPENAI_API_KEY=""))
        with TestClient(app, headers={"X-Astra": "1"}) as c:
            preview = c.post("/candidate", json={"resume": SOURCE}).json()
            draft = c.post("/queue/profiles/draft", json={"resume": SOURCE}).json()
            self.assertEqual(draft["manual_prefill"], preview["manual_prefill"])
            self.assertNotIn("manual", draft)
            key = draft["id"]
            url = "/queue/profiles/" + key
            self.assertEqual(c.post("/queue/profiles", json=dict(
                resume=SOURCE, revision=draft["revision"], confirmed=True)).json()["id"], key)
            saved = c.get(url).json()
            self.assertEqual(saved["manual_prefill"], preview["manual_prefill"])
            self.assertEqual(saved["revision"], preview["revision"])
            fields = saved["manual_prefill"]
            fields["roles"][1]["client"] = "Updated Bank"
            edit = c.post("/candidate/manual", json=fields).json()
            body = dict(manual=edit["manual"], import_source=saved["source"], confirmed=True,
                        revision=edit["revision"], profile_id=key, previous_revision=saved["revision"])
            self.assertEqual(c.post("/queue/profiles/manual", json=body).json()["id"], key)
        with TestClient(app, headers={"X-Astra": "1"}) as c:
            self.assertEqual(len(c.get("/queue/profiles").json()), 1)
            saved = c.get(url).json()
            self.assertNotIn("manual_prefill", saved)
            self.assertEqual(saved["import_source"], SOURCE)
            self.assertEqual(saved["manual"], edit["manual"])
            self.assertIn("Updated Bank (Plano, TX)", saved["source"])
            self.assertNotIn("Built order APIs", saved["source"])
            c.post("/queue/settings", json={"paused": True}).raise_for_status()
            with patch.dict(os.environ, OPENAI_API_KEY="offline"):
                job = dict(request_id=uuid4().hex, generated=True, revision=saved["revision"],
                           postings=[dict(title="Engineer", job="Software development")])
                job_id = c.post(url + "/generate", json=job).json()["job_ids"][0]
            detail = c.get("/queue/jobs/" + job_id).text
            self.assertIn("Updated Bank", detail)
            self.assertNotIn("import_source", detail)
            self.assertNotIn("Built order APIs", detail)
