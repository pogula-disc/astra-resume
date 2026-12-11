from io import BytesIO
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from astra import files
from astra.web import app


def odt():
    doc = BytesIO()
    with ZipFile(doc, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">
<office:body><office:text>
<text:p>Avery Chen</text:p>
<text:p>Experience</text:p>
<text:p>Client: Blue Retail (Seattle, WA)</text:p>
<text:p>Jan 2024 - Present</text:p>
</office:text></office:body></office:document-content>""")
    return doc.getvalue()


class ResumeImport(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, headers={"X-Astra": "1"})

    def test_formats_reach_the_same_candidate_form(self):
        text = "Avery Chen\nExperience\nClient: Blue Retail (Seattle, WA)\nJan 2024 - Present"
        rtf = (r"{\rtf1\ansi " + text.replace("\n", r"\par ") + "}").encode()
        for ext, data in [("docx", files.word(text)), ("pdf", files.pdf(text)), ("rtf", rtf),
                          ("doc", rtf), ("odt", odt()), ("TXT", text.encode("utf-16")),
                          ("md", text.encode()), ("markdown", text.encode("utf-8-sig"))]:
            with self.subTest(ext=ext):
                response = self.client.post("/import/" + ext, content=data)
                self.assertEqual(response.status_code, 200, response.text)
                preview = self.client.post("/candidate", json={"resume": response.json()["text"]})
                fields = preview.json()["manual_prefill"]
                self.assertEqual(fields["name"], "Avery Chen")
                self.assertEqual(fields["roles"], [
                    dict(client="Blue Retail", location="Seattle, WA", start="Jan 2024", end="Present", title="")
                ])

    def test_unreadable_or_disguised_files_are_rejected(self):
        for ext, content in [("doc", b"plain text"), ("doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1bad"),
                             ("rtf", b"<html>not RTF</html>"), ("odt", files.word("Test")),
                             ("txt", b""), ("exe", b"test")]:
            with self.subTest(ext=ext):
                response = self.client.post("/import/" + ext, content=content)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())

    def test_size_limit_before_parsing(self):
        data = b"x" * (files.LIMIT + 1)
        self.assertEqual(self.client.post("/import/odt", content=data).status_code, 413)
        with self.assertRaisesRegex(ValueError, "5 MB"):
            files.extract("resume.rtf", data)

    def test_mac_converter_fallback_uses_standard_input(self):
        data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"example"
        with (patch.dict("sys.modules", kreuzberg=None), patch("sys.platform", "darwin"),
              patch("astra.files.subprocess.run") as run):
            run.return_value.stdout = b"Avery Chen\r\nExperience"
            self.assertEqual(files.extract("resume.doc", data), "Avery Chen\nExperience")
            self.assertEqual(run.call_args.args[0][0], "/usr/bin/textutil")
            self.assertIn("-stdin", run.call_args.args[0])
            self.assertIn("doc", run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["input"], data)
