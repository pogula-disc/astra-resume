import asyncio
import io
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4
import zipfile

import httpx
from fastapi.testclient import TestClient
from pydantic import ValidationError

from astra import progress, sample
from astra.batches import Batch, Controls, Posting, filename, parse_csv
from astra.layout import inspect
from astra.model import ServiceError
from astra.queue import Queue, compress, status
from astra.web import app
from tests.test_live import answer, frames


def payload(n=1):
    source = sample.example()["resume"]
    return dict(request_id=uuid4().hex, candidate="Alex Morgan", resume=source,
                selected=[r["id"] for r in inspect(source) if r["selected"]],
                postings=[dict(title="Backend Engineer", client="Northwind" if i%2 else "",
                               job="Build APIs for posting "+str(i)) for i in range(n)])


async def until(condition, timeout=10):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(.01)


class Naming(unittest.TestCase):
    def test_portable_names(self):
        used = set()
        p = Posting(title="Senior / Engineer", client="N/A", job="JD")
        self.assertEqual(filename("Alex Morgan", p, used), "Alex Morgan - Senior Engineer")
        self.assertEqual(filename("alex morgan", p, used), "alex morgan - Senior Engineer (2)")
        p.client = "../ACME: Cloud"
        self.assertEqual(filename("Alex", p, used), "Alex - Senior Engineer - ACME Cloud")
        self.assertEqual(filename("Alex", p, used), "Alex - Senior Engineer - ACME Cloud (2)")
        p.client = "学"*150
        self.assertLess(len(filename("学"*150, p, used).encode()), 230)

    def test_csv(self):
        rows = parse_csv(b'\xef\xbb\xbfjob_title,client,job_description\r\nSWE,,"APIs, SQL\nand Java"\r\n')
        self.assertEqual(rows, [dict(title="SWE",client="",job="APIs, SQL\nand Java")])
        for raw in (b"missing\nabc",b"job\n",b"job\na,b",b"job\n"+b"a\n"*61):
            with self.assertRaises(ValueError):
                parse_csv(raw)

    def test_limits(self):
        for n in (0,61):
            with self.assertRaises(ValidationError):
                Batch(**payload(n))
        for n in (0,61):
            with self.assertRaises(ValidationError):
                Controls(parallel=n)


class Durable(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.q = Queue(self.tmp.name)
        self.result = sample.demo()
        self.result["report"] = "Report"

    async def asyncTearDown(self):
        await self.q.close()
        self.tmp.cleanup()

    def jobs(self):
        return self.q.dashboard()["jobs"]

    async def idle(self):
        await until(lambda: not self.q.tasks)

    async def test_sixty_simultaneous_and_duplicate_names(self):
        gate = asyncio.Event()
        started = []
        async def fake(job, emit):
            started.append(job.job)
            emit("call",number=1,maximum=1,title="Generating")
            emit("checking",tokens=123,characters=240)
            await gate.wait()
            return self.result
        batch = Batch(**payload(60))
        self.q.configure(Controls(parallel=60))
        with patch.object(progress,"execute",fake), patch("astra.queue.documents",return_value=({"txt":b"ok"},[])):
            self.assertEqual(self.q.submit(batch), self.q.submit(batch))
            await until(lambda: len(started)==60)
            self.assertEqual(len(set(started)),60)
            self.assertTrue(all(j["state"]=="running" for j in self.jobs()))
            with self.assertRaises(ValueError):
                self.q.submit(Batch(**payload()))
            gate.set()
            await self.idle()
        jobs=self.jobs()
        self.assertTrue(all(j["state"]=="done" and j["tokens"]==123 for j in jobs))
        self.assertEqual(jobs[0]["stem"],"Alex Morgan - Backend Engineer")
        self.assertEqual(jobs[1]["stem"],"Alex Morgan - Backend Engineer - Northwind")
        self.assertEqual(jobs[2]["stem"],"Alex Morgan - Backend Engineer (2)")
        data=compress(self.q.archive([j["id"] for j in jobs],"txt"))
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(len(set(archive.namelist())),60)

    async def test_pause_cancel_retry_and_bounded_workers(self):
        gate=asyncio.Event()
        async def fake(job,emit):
            await gate.wait()
            return self.result
        with patch.object(progress,"execute",fake):
            self.q.configure(Controls(parallel=2, paused=True))
            self.q.submit(Batch(**payload(4)))
            ids=[j["id"] for j in self.jobs()]
            self.assertFalse(self.q.tasks)
            self.q.configure(Controls(paused=False))
            self.assertEqual(len(self.q.tasks),2)
            self.q.cancel(ids[3])
            self.q.cancel(ids[0])
            self.q.retry(ids[0])
            gate.set()
            await self.idle()
            self.assertEqual([j["state"] for j in self.jobs()],["done","done","done","cancelled"])
            with self.assertRaises(ValueError):
                self.q.retry(ids[1])

    async def test_restart_never_rebills_inflight(self):
        async def blocked(job,emit):
            await asyncio.sleep(120)
        self.q.configure(Controls(parallel=1))
        with patch.object(progress,"execute",blocked):
            self.q.submit(Batch(**payload(2)))
            await asyncio.sleep(.01)
            await self.q.close()
        self.q=Queue(self.tmp.name)
        self.assertEqual([j["state"] for j in self.jobs()],["interrupted","queued"])
        calls=[]
        async def fake(job,emit):
            calls.append(job.job)
            return self.result
        with patch.object(progress,"execute",fake):
            self.q.pump()
            await self.idle()
        self.assertEqual(len(calls),1)
        self.assertEqual(self.jobs()[1]["state"],"done")

    async def test_crash_after_review_before_export(self):
        self.q.configure(Controls(paused=True))
        self.q.submit(Batch(**payload()))
        key=self.jobs()[0]["id"]
        with self.q.db:
            self.q.db.execute("UPDATE jobs SET state='running',result=?,info=?",
                              (json.dumps(self.result),json.dumps(dict(status("Saving"),changed=True))))
        self.q.db.close()
        self.q.owner.close()
        self.q=Queue(self.tmp.name)
        self.assertEqual(self.jobs()[0]["state"],"done")
        self.assertTrue(self.q.file(key,"docx").is_file())

    async def test_api_limit_holds_waiting_jobs(self):
        async def limited(job,emit):
            raise ServiceError("OpenAI returned HTTP 429.")
        self.q.configure(Controls(parallel=1))
        with patch.object(progress,"execute",limited):
            self.q.submit(Batch(**payload(2)))
            await self.idle()
        self.assertIn("429",self.q.settings()["pause"])
        self.assertEqual([j["state"] for j in self.jobs()],["failed","queued"])

    async def test_atomic_submission_and_ownership(self):
        with self.assertRaises(RuntimeError):
            Queue(self.tmp.name)
        self.q.configure(Controls(paused=True))
        batch=Batch(**payload(2))
        batch.postings[-1].title="/"
        with self.assertRaises(ValueError):
            self.q.submit(batch)
        self.assertEqual(self.jobs(),[])
        batch.postings[-1].title="Developer"
        self.q.submit(batch)
        batch.candidate="Changed"
        with self.assertRaises(ValueError):
            self.q.submit(batch)

    async def test_stream_to_saved_resume(self):
        calls = []
        def handler(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200, content=b"".join(frames(answer())))
        make = httpx.AsyncClient
        with patch.dict(os.environ, OPENAI_API_KEY="offline-test"), patch.object(
                progress.httpx, "AsyncClient", side_effect=lambda **kw: make(
                    transport=httpx.MockTransport(handler), **kw)):
            self.q.submit(Batch(**payload()))
            await self.idle()
        self.assertEqual(len(calls), 1)
        self.assertIn("Target job title: Backend Engineer", json.loads(calls[0]["input"])["jd"])
        row = self.jobs()[0]
        self.assertEqual(row["score"], 95)
        self.assertEqual(row["tokens"], 321)
        self.assertIn("Built order APIs.", self.q.file(row["id"], "txt").read_text())
        self.assertTrue(self.q.file(row["id"], "pdf").is_file())

    async def test_never_replace_existing_export(self):
        self.q.configure(Controls(paused=True))
        self.q.submit(Batch(**payload()))
        row = self.jobs()[0]
        folder = self.q.exports / row["folder"]
        folder.mkdir()
        path = folder / (row["stem"] + ".docx")
        path.write_bytes(b"existing user file")
        async def fake(job, emit):
            return self.result
        with patch.object(progress, "execute", fake):
            self.q.configure(Controls(paused=False))
            await self.idle()
        self.assertEqual(path.read_bytes(), b"existing user file")
        self.assertNotIn("docx", self.jobs()[0]["formats"])
        self.assertIn("Could not save docx", self.jobs()[0]["warning"])

    async def test_partial_export_keeps_other_formats(self):
        async def fake(job,emit):
            return self.result
        with patch.object(progress,"execute",fake),patch("astra.files.pdf",side_effect=ValueError):
            self.q.submit(Batch(**payload()))
            await self.idle()
        j=self.jobs()[0]
        self.assertIn("PDF",j["warning"])
        self.assertEqual(set(j["formats"]),{"docx","txt","report"})
        with self.assertRaises(ValueError):
            self.q.file(j["id"],"pdf")


class API(unittest.TestCase):
    def test_submit_reopen_download(self):
        from astra.fictional import demo
        async def fake(job,emit,**kwargs):
            await asyncio.sleep(.05)
            return demo()
        headers={"X-Astra":"1"}
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ,ASTRA_HOME=home,OPENAI_API_KEY="test"), \
                patch.object(progress,"execute",fake):
            with TestClient(app,headers=headers) as c:
                self.assertEqual(c.get("/queue",headers={"X-Astra":"0"}).status_code,403)
                self.assertEqual(c.post("/queue/batches",json=payload(61)).status_code,422)
                res=c.post("/queue/batches",json=dict(payload(2),fictional=True,keep_details=True))
                self.assertEqual(res.status_code,202)
                for _ in range(150):
                    rows=c.get("/queue").json()["jobs"]
                    if all(j["state"]=="done" for j in rows):
                        break
                    time.sleep(.02)
                self.assertEqual(len(rows),2)
                self.assertNotIn("alex@example.org",str(rows))
            with TestClient(app,headers=headers) as c:
                rows=c.get("/queue").json()["jobs"]
                key=rows[0]["id"]
                path="/queue/jobs/"+key
                self.assertEqual(c.get(path).json()["result"]["after"],95)
                self.assertEqual(c.get(path+"/preview",headers={"X-Astra":"0"}).status_code,403)
                preview=c.get(path+"/preview")
                self.assertEqual(preview.headers["cache-control"],"no-store")
                self.assertEqual(preview.json()["resume"],demo()["resume"])
                self.assertNotIn("common",preview.json())
                self.assertNotIn("report",preview.json())
                self.assertTrue(c.get(path+"/file/pdf").content.startswith(b"%PDF"))
                self.assertEqual(c.get(path+"/file/secret").status_code,400)
                response=c.post("/queue/archive",json=dict(ids=[j["id"] for j in rows],format="all"))
                with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                    self.assertEqual(len(archive.namelist()),8)
                    self.assertTrue(all(name.startswith(rows[0]["day"]+"/") for name in archive.namelist()))
