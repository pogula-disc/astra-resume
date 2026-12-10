import json
import os
import tempfile
import unittest
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from docx import Document
from fastapi.testclient import TestClient
from pydantic import ValidationError
from reportlab.pdfgen.canvas import Canvas

from astra import candidate, files
from astra.engine import apply, run
from astra.layout import Layout
from astra.model import Edit, Revision
from astra.remote import request_line
from astra.batches import Job
from astra.web import app
from tests.test_live import answer

SOURCE = """Alex Morgan
Austin, TX | alex@example.org | +1 (512) 555-0140
https://www.linkedin.com/in/alex-example
Profile
Keep this profile.
Professional Summary
Backend engineer building order systems.
Technical Skills
Python and SQL
Professional Experience
Client: Northwind | Mar 2022 – Present
Role: Senior Software Engineer
Responsibilities
• Built order APIs.
• Tuned queries.
Environment: Python
Client: Harbor
Title: Software Engineer
Duration: 07/2019 - 02/2022
- Developed inventory reports.
Education
Example University
BS in Computer Science | May 2019
Certifications
• Keep this credential."""


def submission(source=SOURCE):
    profile, _ = candidate.extract(source)
    return dict(request_id=uuid4().hex, postings=[dict(title="Engineer",job="Build APIs")],
                confirmed=True, revision=profile["revision"], resume=source)


class Extraction(unittest.TestCase):
    def test_client_location_and_dates_have_separate_parentheses(self):
        for heading in ("Client: Northwind (Seattle, WA)",
                        "Client: Northwind (Seattle, WA",
                        "Northwind (Seattle, WA)",
                        "Client: Northwind (Seattle, WA) (Jan 2024 – Present)"):
            with self.subTest(heading=heading):
                text = f"Alex Morgan\nExperience\n{heading}\nSenior Software Engineer | Jan 2024 – Present\n• Built APIs."
                role = candidate.extract(text)[0]["roles"][0]
                self.assertEqual(role["client"], "Northwind (Seattle, WA)")
                self.assertEqual(role["title"], "Senior Software Engineer")
                self.assertEqual(role["dates"], "Jan 2024 – Present")
        self.assertEqual(candidate.role_details(["Client: Harbor (2020 – 2022)"], [])["client"], "Harbor")
        self.assertEqual(candidate.client_label("Northwind (NW) (Seattle, WA)"), "Northwind (NW) (Seattle, WA)")
        self.assertEqual(candidate.client_label("Northwind (WA / OR)"), "Northwind (WA / OR)")

    def test_facts_and_boundaries(self):
        data, ids = candidate.extract(SOURCE)
        self.assertEqual(data["name"],"Alex Morgan")
        self.assertEqual(data["email"],["alex@example.org"])
        self.assertEqual(data["phone"],["+1 (512) 555-0140"])
        self.assertEqual(data["linkedin"],["https://www.linkedin.com/in/alex-example"])
        self.assertEqual(data["education"],["Example University","BS in Computer Science | May 2019"])
        self.assertEqual([(r["client"],r["title"],r["dates"]) for r in data["roles"]],
                         [("Northwind","Senior Software Engineer","Mar 2022 – Present"),
                          ("Harbor","Software Engineer","07/2019 - 02/2022")])
        self.assertEqual([SOURCE.splitlines()[i] for i in ids],
                         ["• Built order APIs.","• Tuned queries.","- Developed inventory reports."])
        layout=Layout(SOURCE,ids)
        self.assertEqual(len(layout.slots),2)
        for target, source in [(5,ids[0]),(8,ids[0]),(ids[0],ids[-1])]:
            with self.assertRaises(ValueError):
                apply(layout,{},Revision(edits=[Edit(id=target,lines=["New wording."],sources=[source])]),False)

    def test_unlabelled_employer_and_roles(self):
        source="Alex Morgan\nWork Experience\nNorthwind\nEngineer | 2022 – Present\nResponsibilities\nBuilt APIs.\nHarbor\nAnalyst | 2020 – 2022\n• Tested reporting."
        data, ids=candidate.extract(source)
        self.assertEqual([r["client"] for r in data["roles"]],["Northwind","Harbor"])
        self.assertEqual(ids,[5,8])
        self.assertEqual(data["linkedin"],[])

    def test_inline_duties_and_metadata(self):
        source=candidate.prepare("Name: Alex Morgan\nClient: Example\nJob Title: Engineer\nRoles & Responsibilities: Built APIs.\nEnvironment: Python\n• PostgreSQL\nEducation: BS 2019")
        data,ids=candidate.extract(source)
        self.assertEqual(data["name"],"Alex Morgan")
        self.assertEqual([source.splitlines()[i] for i in ids],["Built APIs."])
        self.assertEqual(data["education"],["Education: BS 2019"])

    def test_no_guess_when_no_duties(self):
        data=submission("Alex Morgan\nExperience\nClient: Example\nRole: Analyst\nEducation\n• BS 2019")
        with self.assertRaisesRegex(ValueError,"No responsibilities"):
            candidate.Confirmation(**data).batch()

    def test_revision_and_confirmation_required(self):
        body=submission()
        for change in [dict(confirmed=False),dict(selected=[5]),dict(calibration=True)]:
            with self.assertRaises(ValidationError):
                candidate.Confirmation(**dict(body,**change))
        body["resume"]=SOURCE.replace("2019","2018")
        with self.assertRaisesRegex(ValueError,"source changed"):
            candidate.Confirmation(**body).batch()

    def test_preserve_everything_except_each_clients_duties(self):
        batch=candidate.Confirmation(**submission()).batch()
        a,_,b=batch.selected
        def rewrite(schema, instructions, data):
            self.assertEqual([x["id"] for x in data["original"] if x["kind"]!="locked"],[a,b])
            response=answer()
            response.revision.edits=[Edit(id=i,sources=[i],lines=[text]) for i,text in
                                     [(a,"Built order services."),(b,"Created inventory reports.")]]
            return response
        result=run(SOURCE,"Build APIs",batch.selected,call=rewrite,single=True)
        expected=SOURCE.replace("• Built order APIs.\n• Tuned queries.","• Built order services.").replace(
            "- Developed inventory reports.","• Created inventory reports.")
        self.assertEqual(result["resume"],expected)
        self.assertNotIn("coverage_warning",result)

    def test_partial_rewrite_flagged(self):
        _,ids=candidate.extract(SOURCE)
        reply=answer()
        reply.revision.edits=[Edit(id=ids[0],sources=[ids[0]],lines=["Built order services."])]
        result=run(SOURCE,"Build APIs",ids,call=lambda *args:reply,single=True)
        self.assertIn(result["coverage_warning"],result["report"])

    @patch.dict(os.environ,OPENAI_API_KEY="offline")
    def test_batch_only_sends_responsibility_targets(self):
        batch=candidate.Confirmation(**dict(submission(),processing="batch")).batch()
        job=Job(resume=batch.resume,selected=batch.selected,job="Engineer",single=True)
        body=json.loads(request_line("local",job))["body"]
        blocks=json.loads(body["input"])["original"]
        self.assertEqual([b["kind"] for b in blocks if b["kind"]!="locked"],["responsibility"]*2)
        self.assertNotIn("alex@example.org",body["input"])

    def test_pdf_linkedin_annotation_and_extra_contact(self):
        out = BytesIO()
        pdf = Canvas(out)
        pdf.drawString(50, 740, "Alex Morgan")
        pdf.drawString(50, 720, "Austin, TX | alex@example.org")
        pdf.drawString(50, 700, "LinkedIn")
        url = "https://www.linkedin.com/in/alex-example"
        pdf.linkURL(url, (50, 700, 100, 715))
        pdf.save()
        text = files.extract("source.pdf", out.getvalue())
        data, _ = candidate.extract(text)
        self.assertEqual(data["linkedin"], [url])
        self.assertIn("Austin, TX", data["header"])

    def test_template_across_exports(self):
        kinds=dict(files.styled(SOURCE))
        self.assertEqual(kinds["Alex Morgan"],"name")
        self.assertEqual(kinds["Education"],"section")
        self.assertEqual(kinds["Client: Harbor"],"client")
        doc=Document(BytesIO(files.word(SOURCE)))
        self.assertEqual(doc.paragraphs[0].style.name,"Title")
        self.assertFalse(doc.tables)
        self.assertIn("Heading 1",[p.style.name for p in doc.paragraphs])
        for ext,render in [("pdf",files.pdf),("docx",files.word)]:
            self.assertEqual(files.extract("source."+ext,render(SOURCE)).split(),SOURCE.split())

    def test_dashboard_confirmation_and_corrected_source(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ,ASTRA_HOME=home,OPENAI_API_KEY="offline"):
            with TestClient(app,headers={"X-Astra":"1"}) as c:
                c.post("/queue/settings",json={"paused":True})
                data=c.post("/candidate",json={"resume":SOURCE}).json()
                body=dict(submission(),revision=data["revision"],fictional=True)
                corrected=SOURCE.replace("Northwind","Corrected Company")
                body["resume"]=corrected
                self.assertEqual(c.post("/queue/confirmed",json=body).status_code,400)
                self.assertEqual(c.get("/queue").json()["jobs"],[])
                body["revision"]=c.post("/candidate",json={"resume":corrected}).json()["revision"]
                self.assertEqual(c.post("/queue/confirmed",json=body).status_code,202)
                row=c.get("/queue").json()["jobs"][0]
                common=c.get("/queue/jobs/"+row["id"]).json()["common"]
                self.assertEqual(common["resume"],corrected)
                self.assertEqual(common["selected"],candidate.extract(corrected)[1])
                self.assertEqual(common["candidate"],"Alex Morgan")
                demo = c.get("/demo").json()
                self.assertTrue(demo["fictional"])
                self.assertEqual(demo["final"]["terms"][-1]["strength"], "missing")
