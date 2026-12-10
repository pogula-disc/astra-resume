import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader

from astra import display, fictional, progress
from astra.web import app


class ResumeLabels(unittest.TestCase):
    def test_only_client_heading_changes_and_inline_dates_stay_outside_location(self):
        original = "Client: Northwind (Seattle, WA | 2024 – Present\r\n• Reviewed draft (pending\r\n"
        fixed = original.replace("WA |", "WA) |")
        self.assertEqual(display.client_headings(original), fixed)
        self.assertEqual(display.client_headings(fixed), fixed)

    def test_old_location_fixed_in_preview_downloads_and_zip_without_overwriting_files(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, ASTRA_HOME=home, OPENAI_API_KEY="offline"))
        heading = "Client: Northwind Retail (Seattle, WA)"
        role = "Senior Software Engineer | Mar 2022 – Present"
        result = fictional.demo()
        for key in ("resume", "report"):
            result[key] = result[key].replace("Client: Northwind Retail", heading[:-1])
        execute = self.enterContext(patch.object(progress, "execute", return_value=result))

        def check(fmt, content):
            if fmt == "docx":
                text = "\n".join(p.text for p in Document(io.BytesIO(content)).paragraphs)
            elif fmt == "pdf":
                text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(content)).pages)
            else:
                text = content.decode()
            self.assertIn(heading + "\n" + role, text)

        with TestClient(app, headers={"X-Astra": "1"}) as client:
            client.post("/queue/generate", json=dict(generated=True, request_id=uuid4().hex,
                        postings=[dict(title="Engineer", job="Build services")])).raise_for_status()
            for _ in range(100):
                item = client.get("/queue").json()["jobs"][0]
                if item["state"] == "done":
                    break
                time.sleep(.02)
            self.assertEqual(item["state"], "done")
            folder = Path(home, "exports", item["folder"])
            originals = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
            self.assertIn(heading[:-1] + "\n", next(folder.glob("*.txt")).read_text())
            base = "/queue/jobs/" + item["id"]
            preview = client.get(base + "/preview").json()
            self.assertIn([heading, "client"], preview["template"])
            self.assertIn(heading, preview["resume"])
            review = client.get(base).json()["result"]
            self.assertEqual(review["resume"], preview["resume"])
            self.assertIn(heading, review["report"])
            for fmt in ("docx", "pdf", "txt", "report"):
                check(fmt, client.get(base + "/file/" + fmt).content)
            archive = client.post("/queue/archive", json={"ids": [item["id"]], "format": "all"})
            with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
                self.assertEqual(len(z.namelist()), 4)
                for name in z.namelist():
                    check(name.rsplit(".", 1)[1], z.read(name))
            self.assertTrue(all(p.read_bytes() == data for p, data in originals.items()))
            execute.assert_awaited_once()

    def test_old_report_preserves_resume_and_edits(self):
        body = "Complete fictional resume\r\nWriting fictional responsibilities\r\n"
        original = ("Fictional grading exercise. Do not submit.\r\nMy own edits\r\n"
                    "Complete fictional resume\r\n" + body)
        self.assertEqual(display.report(original), "Resume score report\r\nMy own edits\r\nComplete resume\r\n" + body)
        self.assertEqual(display.report("My own report"), "My own report")

    def test_old_ungraded_report(self):
        report = "Unscored fictional test draft. Do not submit.\nMissing test blocks: 3\n\nResume"
        self.assertEqual(display.report(report), "Unscored resume\nMissing sections: 3\n\nResume")

    def test_preview_keeps_export_errors(self):
        status = "Request limit reached. See the remaining deductions."
        error = "PDF export unavailable."
        self.assertEqual(display.preview_warning(status), "")
        self.assertEqual(display.preview_warning(error + " " + status), error)

    def test_old_exports_open_download_archive_and_delete(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, ASTRA_HOME=home, OPENAI_API_KEY="offline"))
        self.enterContext(patch.object(progress, "execute", return_value=fictional.demo()))
        headers = {"X-Astra": "1"}
        with TestClient(app, headers=headers) as client:
            response = client.post("/queue/generate", json=dict(
                generated=True, request_id=uuid4().hex, postings=[dict(title="Engineer", job="Build services")]))
            self.assertEqual(response.status_code, 202)
            for _ in range(100):
                item = client.get("/queue").json()["jobs"][0]
                if item["state"] == "done":
                    break
                time.sleep(.02)
            self.assertEqual(item["state"], "done")
            self.assertEqual(item["stem"], "Alex Morgan - Engineer")
            self.assertNotIn("TEST-", item["folder"])
            self.assertNotIn("Do not submit", client.get("/demo").json()["report"])
        # Reproduce a previous installation with an edited report. Leave the original paths intact.
        folder = Path(home, "exports", item["folder"])
        old_folder = folder.rename(folder.with_name("TEST-" + folder.name))
        for path in list(old_folder.rglob("*")):
            if path.is_file():
                path.rename(path.with_name("TEST ONLY - " + path.name))
        report_path = next((old_folder / "reports").iterdir())
        old_report = "Fictional grading exercise. Do not submit.\nManual edit\nComplete fictional resume\nResume"
        report_path.write_text(old_report)
        db = sqlite3.connect(Path(home, "queue.sqlite"))
        with db:
            info, result = map(json.loads, db.execute("SELECT info,result FROM jobs").fetchone())
            info.update(events=[[0, "Writing and scoring the fictional resume"]],
                        warning="Recovered the first test after interruption.")
            result.update(report=old_report, status="Self-assessed test")
            db.execute("UPDATE jobs SET stem=?,info=?,result=?",
                       ("TEST ONLY - " + item["stem"], json.dumps(info), json.dumps(result)))
            db.execute("UPDATE batches SET folder=?", (old_folder.relative_to(Path(home, "exports")).as_posix(),))
        db.close()
        with TestClient(app, headers=headers) as client:
            row = client.get("/queue").json()["jobs"][0]
            self.assertEqual(row["stem"], item["stem"])
            self.assertEqual(row["folder"], item["folder"])
            self.assertEqual(row["events"][0][1], "Writing and scoring the resume")
            self.assertIn("interruption", row["warning"])
            base = "/queue/jobs/" + item["id"]
            preview = client.get(base + "/preview").json()
            self.assertEqual(preview["stem"], item["stem"])
            self.assertIn("interruption", preview["warning"])
            detail = client.get(base).json()["result"]
            self.assertEqual(detail["status"], "Self-assessed resume")
            for fmt in ("docx", "pdf", "txt", "report"):
                download = client.get(base + "/file/" + fmt)
                self.assertEqual(download.status_code, 200)
                self.assertNotIn("TEST", download.headers["content-disposition"])
            self.assertEqual(download.text, detail["report"])
            self.assertIn("Manual edit", download.text)
            self.assertNotIn("fictional", download.text.lower())
            archive = client.post("/queue/archive", json={"ids": [item["id"]], "format": "all"})
            with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
                self.assertEqual(len(z.namelist()), 4)
                self.assertNotIn("TEST", str(z.namelist()))
                report_name = next(n for n in z.namelist() if "/reports/" in n)
                self.assertEqual(z.read(report_name), download.content)
            self.assertEqual(report_path.read_text(), old_report)
            self.assertEqual(client.post(base + "/delete", json={"confirmed": True}).status_code, 200)
            self.assertFalse(report_path.exists())
