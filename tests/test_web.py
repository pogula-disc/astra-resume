import os
import unittest
from io import BytesIO
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient

from astra import files
from astra.sample import demo, example
from astra.web import app


class Documents(unittest.TestCase):
    def test_exports(self):
        text = demo()["resume"]
        for fmt, render in [("pdf", files.pdf), ("docx", files.word)]:
            actual = files.extract("resume."+fmt, render(text))
            self.assertEqual(actual.split(), text.split())
            self.assertNotIn("Score", actual)

    def test_word_order_header_and_table(self):
        doc = Document()
        doc.sections[0].header.paragraphs[0].text = "me@example.com"
        doc.add_paragraph("Technical Skills")
        doc.add_table(1, 1).cell(0, 0).text = "SQL"
        doc.add_paragraph("Education")
        doc.add_paragraph("Degree", "List Bullet")
        buf = BytesIO()
        doc.save(buf)
        text = files.extract("r.docx", buf.getvalue())
        self.assertEqual(text.splitlines(), ["me@example.com","Technical Skills","SQL","Education","• Degree"])

    def test_bad_upload(self):
        for name, data in [("a.docx", b"bad"), ("a.exe", b"bad"), ("a.txt", b"\x00"), ("a.pdf", b"bad")]:
            with self.assertRaises(ValueError):
                files.extract(name, data)

    def test_missing_font(self):
        with self.assertRaises(ValueError):
            files.pdf("తెలుగు")


class Web(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, headers={"X-Astra":"1"})

    def test_demo_and_download(self):
        result = self.client.get("/demo").json()
        self.assertIn("OFFLINE EXAMPLE", result["report"])
        res = self.client.post("/download", json={"text":result["resume"], "format":"pdf"})
        self.assertTrue(res.content.startswith(b"%PDF"))
        self.assertEqual(res.headers["cache-control"], "no-store")

    def test_origin(self):
        res = self.client.post("/inspect", headers={"Origin":"https://example.com"}, json={"resume":"test"})
        self.assertEqual(res.status_code, 403)

    @patch.dict(os.environ, OPENAI_API_KEY="")
    def test_missing_key(self):
        data = example()
        rows = self.client.post("/inspect", json={"resume":data["resume"]}).json()
        data["selected"] = [r["id"] for r in rows if r["selected"]]
        res = self.client.post("/run", json=data)
        self.assertEqual(res.status_code, 502)
        self.assertIn("OPENAI_API_KEY", res.text)

    def test_unsafe_limits(self):
        res = self.client.post("/run", json=dict(**example(), selected=[0], rounds=500))
        self.assertEqual(res.status_code, 422)
        self.assertNotIn("alex@example.org", res.text)

    def test_end_to_end_mocked_openai(self):
        data = example()
        rows = self.client.post("/inspect", json={"resume":data["resume"]}).json()
        data["selected"] = [r["id"] for r in rows if r["selected"]]
        from astra.fictional import example_answer, fixed_details, render
        data["resume"] = data["resume"].replace("Alex Morgan", "Avery Chen")
        fixed = fixed_details(data["resume"])
        data["keep_details"] = True
        data["fictional"] = True
        import httpx, json
        def reply(payload):
            return httpx.Response(200, json={"status":"completed","output":[{"type":"message",
                "content":[{"type":"output_text","text":json.dumps(payload)}]}]})
        with patch.dict(os.environ, OPENAI_API_KEY="offline-test"), patch("astra.model.httpx.post",
              side_effect=[reply(example_answer().model_dump()) for _ in range(2)]) as post:
            res = self.client.post("/run", json=data)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["resume"], render(example_answer(), fixed)[0])
            self.assertTrue(res.json()["resume"].startswith("Avery Chen\n"))
            self.assertEqual(post.call_count, 2)
            first, second = (call.kwargs["json"] for call in post.call_args_list)
            self.assertEqual(first["prompt_cache_options"], {"mode":"explicit","ttl":"30m"})
            self.assertEqual(first["input"][:2], second["input"][:2])
            self.assertEqual([m["role"] for m in first["input"]], ["developer","user","user"])
            shared, variable = [m["content"][0] for m in first["input"][1:]]
            self.assertEqual(shared["prompt_cache_breakpoint"], {"mode":"explicit"})
            self.assertEqual(json.loads(shared["text"]), {"fixed_roles":fixed["roles"],
                                                        "fixed_education":fixed["education"]})
            self.assertNotIn("prompt_cache_breakpoint", variable)
            self.assertEqual(json.loads(variable["text"]), {"posting":data["job"]})
            self.assertIn("previous_test", json.loads(second["input"][-1]["content"][0]["text"]))
            self.assertEqual(first["reasoning"]["effort"], "low")
