import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from astra import dates, pricing, remote
from astra.batches import Batch, Controls
from astra.fictional import example_answer
from astra.queue import Queue
from tests.test_live import answer, frame
from tests.test_queue import payload, until

USAGE = dict(input_tokens=4000, output_tokens=3000, total_tokens=7000,
             output_tokens_details={"reasoning_tokens":1200})


def result(key, text="Built order APIs."):
    value = answer()
    value.revision.edits[0].lines = [text]
    body = dict(status="completed",usage=USAGE,
                output=[dict(type="message",content=[dict(type="output_text",text=value.model_dump_json())])])
    return dict(custom_id=key, response=dict(status_code=200,body=body))


class Costs(unittest.TestCase):
    def test_prices(self):
        for model, expected in zip(pricing.RATES, [.152,.038,.019,.0019]):
            self.assertAlmostEqual(pricing.estimate(model,"standard",USAGE), expected)
            self.assertAlmostEqual(pricing.estimate(model,"batch",USAGE), expected/2)

    def test_cache_and_missing_data(self):
        usage = dict(USAGE,input_tokens_details=dict(cached_tokens=2000,cache_write_tokens=1000))
        self.assertAlmostEqual(pricing.estimate("gpt-6.3-astra","batch",usage), .0694)
        self.assertAlmostEqual(pricing.estimate("gpt-6.2-astra","batch",usage), .0694)
        self.assertIsNone(pricing.estimate("gpt-6-luna","standard",{}))
        self.assertIsNone(pricing.estimate("gpt-6-luna","standard",dict(usage,input_tokens=272001)))


class BatchAPI(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.q = Queue(self.tmp.name)
        self.calls = []
        self.batch = dict(id="batch_123",status="in_progress",input_file_id="file_123")
        self.outputs, self.errors = [], []
        self.lose_reply = False
        self.reject = False
        make = httpx.AsyncClient
        self.enterContext(patch.dict(os.environ,OPENAI_API_KEY="offline"))
        self.enterContext(patch.object(remote, "POLL", .02))
        self.enterContext(patch.object(httpx,"AsyncClient",side_effect=lambda **kw: make(
            transport=httpx.MockTransport(self.handle),**kw)))

    async def asyncTearDown(self):
        await self.q.close()
        self.tmp.cleanup()

    def handle(self, req):
        path = req.url.path
        self.calls.append((req.method,path))
        if path == "/v1/responses":
            self.standard = json.loads(req.content)
            return httpx.Response(200,content=frame("response.completed",response=result("local")["response"]["body"]))
        if path == "/v1/files":
            self.upload = req.content
            return httpx.Response(200,json={"id":"file_123"})
        if path == "/v1/batches" and req.method=="POST":
            if self.reject:
                return httpx.Response(403,text="private information")
            self.creation = json.loads(req.content)
            self.batch["metadata"] = self.creation["metadata"]
            if self.lose_reply:
                raise httpx.ReadTimeout("lost reply")
        elif path == "/v1/batches":
            return httpx.Response(200,json={"data":[self.batch],"has_more":False})
        elif path == "/v1/batches/batch_123/cancel":
            self.batch["status"]="cancelled"
        elif path.startswith("/v1/files/"):
            values = self.errors if path.endswith("err/content") else self.outputs
            return httpx.Response(200,text="\n".join(map(json.dumps,values)))
        elif path != "/v1/batches/batch_123":
            raise AssertionError(path)
        return httpx.Response(200,json=self.batch)

    def submit(self,n=2):
        self.q.submit(Batch(**payload(n),model="gpt-6.2-sol",processing="batch"))
        return [r["id"] for r in self.rows()]

    def rows(self):
        return self.q.dashboard()["jobs"]

    async def submitted(self):
        await until(lambda: all(j.get("remote_id") for j in self.rows()))

    async def finished(self):
        await until(lambda: not self.q.remote.tasks)

    async def test_out_of_order_and_costs(self):
        a,b = self.submit()
        await self.submitted()
        lines=[json.loads(s) for s in self.upload.splitlines() if s.startswith(b'{"custom_id"')]
        self.assertEqual([line["custom_id"] for line in lines],[a,b])
        self.assertEqual(lines[0]["url"],"/v1/responses")
        body=lines[0]["body"]
        self.assertEqual(body["model"],"gpt-6.2-sol")
        self.assertNotIn("stream",body)
        self.assertTrue(body["text"]["format"]["strict"])
        self.assertFalse(body["store"])
        self.assertNotIn(b"alex@example.org",self.upload)
        self.assertEqual(self.creation["completion_window"],"24h")
        self.assertEqual(self.creation["output_expires_after"]["seconds"],604800)
        self.outputs=[result(b,"Built payment APIs."),result(a),result("foreign")]
        self.batch.update(status="completed",output_file_id="file_out")
        await self.finished()
        self.assertEqual([r["state"] for r in self.rows()],["done","done"])
        self.assertIn("Built order APIs.",self.q.file(a,"txt").read_text())
        self.assertIn("Built payment APIs.",self.q.file(b,"txt").read_text())
        self.assertEqual(self.rows()[0]["usd"],.019)
        self.assertEqual(self.rows()[0]["tokens"],7000)
        self.assertEqual(self.calls.count(("POST","/v1/batches")),1)

    async def test_standard_selected_model_and_stream_usage(self):
        self.q.submit(Batch(**payload(),model="gpt-6.1-terra",effort="low"))
        await until(lambda: not self.q.tasks)
        self.assertEqual(self.calls,[("POST","/v1/responses")])
        self.assertEqual(self.standard["model"],"gpt-6.1-terra")
        self.assertEqual(self.standard["reasoning"]["effort"],"low")
        self.assertEqual(self.rows()[0]["state"],"done")
        self.assertEqual(self.rows()[0]["usd"],.019)

    async def test_rejection_does_not_resubmit_or_fall_back_to_standard(self):
        self.reject=True
        self.submit(1)
        await self.finished()
        self.assertEqual(self.calls,[("POST","/v1/files"),("POST","/v1/batches")])
        self.assertEqual(self.rows()[0]["state"],"failed")
        self.assertIn("403",self.rows()[0]["phase"])
        self.assertNotIn("private information",str(self.rows()))
        self.assertTrue(self.q.settings()["pause"])

    async def test_retry_counts_previous_usage(self):
        a,=self.submit(1)
        await self.submitted()
        bad=result(a)
        bad["response"]["body"]["status"]="incomplete"
        self.outputs=[bad]
        self.batch.update(status="completed",output_file_id="file_out")
        await self.finished()
        self.assertEqual(self.rows()[0]["state"],"failed")
        self.outputs=[result(a)]
        self.q.retry(a)
        await self.finished()
        self.assertEqual(self.rows()[0]["state"],"done")
        self.assertEqual(self.rows()[0]["priced_calls"],2)
        self.assertAlmostEqual(self.rows()[0]["usd"],.038)

    async def test_restart_and_expired_partial(self):
        a,b=self.submit()
        await self.submitted()
        await self.q.close()
        self.q=Queue(self.tmp.name)
        self.outputs=[result(b)]
        self.errors=[dict(custom_id=a,error=dict(code="batch_expired"))]
        self.batch.update(status="expired",output_file_id="file_out",error_file_id="file_err")
        self.q.pump()
        await self.finished()
        self.assertEqual([r["state"] for r in self.rows()],["failed","done"])
        self.assertEqual(self.calls.count(("POST","/v1/batches")),1)

    async def test_astra_upgrade_only_rebuilds_unsubmitted_batch_inputs(self):
        for phase in ("uploaded", "submitted"):
            self.calls.clear()
            self.q.closing = True
            batch = self.q.submit(Batch(**payload(), generated=True, keep_details=True, processing="batch"))
            key, = self.q.job_ids(batch)
            row = self.q.row(key)
            group = uuid4().hex
            common = dict(json.loads(row["common"]), model="gpt-6.2-astra")
            info = dict(json.loads(row["info"]), model=common["model"], group=group)
            remote_id = "batch_123" if phase == "submitted" else None
            with self.q.db:
                self.q.db.execute("UPDATE batches SET common=? WHERE id=?", (json.dumps(common), batch))
                self.q.db.execute("UPDATE jobs SET state='running',info=? WHERE id=?", (json.dumps(info), key))
                self.q.db.execute("INSERT INTO remote_groups(id,phase,created,input_id,remote_id) VALUES (?,?,0,?,?)",
                                  (group, phase, "file_original", remote_id))
            self.outputs = [result(key)]
            self.outputs[0]["response"]["body"]["output"][0]["content"][0]["text"] = example_answer().model_dump_json()
            self.batch.update(status="completed", output_file_id="file_out")
            self.q.closing = False
            self.q.pump()
            await self.finished()
            saved = next(job for job in self.rows() if job["id"] == key)
            self.assertEqual((saved["state"], saved["usd"]), ("done", .076))
            if phase == "submitted":
                self.assertFalse(any(method == "POST" for method, _ in self.calls))
                self.assertEqual(saved["model"], "gpt-6.2-astra")
            else:
                self.assertEqual(self.calls.count(("POST", "/v1/batches")), 1)
                self.assertEqual(self.creation["input_file_id"], "file_123")
                self.assertIn(b"gpt-6.3-astra", self.upload)
                self.assertEqual(saved["model"], "gpt-6.3-astra")

    async def test_uncertain_creation_reconciled(self):
        self.lose_reply=True
        a,=self.submit(1)
        await self.submitted()
        self.outputs=[result(a)]
        self.batch.update(status="completed",output_file_id="file_out")
        await self.finished()
        self.assertIn(("GET","/v1/batches"),self.calls)
        self.assertEqual(self.calls.count(("POST","/v1/batches")),1)

    async def test_cancel_applies_to_group(self):
        a,b=self.submit()
        await self.submitted()
        with self.assertRaises(ValueError):
            self.q.cancel(a)
        self.q.remote.cancel(a)
        await self.finished()
        self.assertEqual([r["state"] for r in self.rows()],["cancelled","cancelled"])

    async def test_delete_during_upload_rebuilds_before_submission(self):
        a, b = self.submit()
        handle = self.handle
        uploads = []

        def during_upload(req):
            if req.url.path == "/v1/files":
                uploads.append(req.content)
                if len(uploads) == 1:
                    self.q.delete(a)
            return handle(req)

        self.handle = during_upload
        await self.submitted()
        self.assertEqual(len(uploads), 2)
        self.assertIn(a.encode(), uploads[0])
        self.assertNotIn(a.encode(), uploads[1])
        self.assertIn(b.encode(), uploads[1])
        self.assertEqual(self.calls.count(("POST", "/v1/batches")), 1)

    async def test_delete_submitted_job_ignores_late_result_and_keeps_sibling(self):
        a, b = self.submit()
        await self.submitted()
        self.q.delete(a)
        self.outputs = [result(a), result(b)]
        self.batch.update(status="completed", output_file_id="file_out")
        await self.finished()
        self.assertEqual([(r["id"], r["state"]) for r in self.rows()], [(b, "done")])
        self.assertNotIn(("POST", "/v1/batches/batch_123/cancel"), self.calls)
        self.assertEqual(list(self.q.exports.rglob("*.docx")), [self.q.file(b, "docx")])

    async def test_delete_last_submitted_job_requests_cancellation(self):
        a, = self.submit(1)
        await self.submitted()
        self.q.delete(a)
        await self.finished()
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.calls.count(("POST", "/v1/batches/batch_123/cancel")), 1)

    async def test_delete_during_uncertain_submission_never_resubmits(self):
        a, = self.submit(1)
        self.lose_reply = True
        handle = self.handle

        def during_submission(req):
            if req.url.path == "/v1/batches" and req.method == "POST":
                self.q.delete(a)
            return handle(req)

        self.handle = during_submission
        await self.finished()
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.calls.count(("POST", "/v1/batches")), 1)
        self.assertEqual(self.calls.count(("POST", "/v1/batches/batch_123/cancel")), 1)

    async def test_delete_during_export_does_not_break_other_results(self):
        a, b = self.submit()
        await self.submitted()
        self.outputs = [result(a), result(b)]
        original = asyncio.to_thread

        async def during_export(fn, *args, **kwargs):
            if self.rows()[0]["id"] == a:
                self.q.delete(a)
            return await original(fn, *args, **kwargs)

        with patch.object(asyncio, "to_thread", during_export):
            self.batch.update(status="completed", output_file_id="file_out")
            await self.finished()
        self.assertEqual([(r["id"], r["state"]) for r in self.rows()], [(b, "done")])
        self.assertEqual(list(self.q.exports.rglob("*.pdf")), [self.q.file(b, "pdf")])

    async def test_no_unapproved_edit_or_invented_score(self):
        a,=self.submit(1)
        await self.submitted()
        self.outputs=[result(a,"Increased sales by 88%.")]
        self.batch.update(status="completed",output_file_id="file_out")
        await self.finished()
        self.assertFalse(self.rows()[0]["changed"])
        self.assertNotIn("88%",self.q.file(a,"txt").read_text())

    async def test_review_mode_requires_standard(self):
        with self.assertRaises(ValueError):
            self.q.submit(Batch(**payload(),processing="batch",single=False))
        self.assertFalse(self.calls)

    async def test_queue_pause(self):
        self.q.configure(Controls(paused=True))
        self.submit()
        self.assertFalse(self.q.remote.tasks)
        self.assertTrue(all(j["state"]=="queued" for j in self.rows()))


class Folders(unittest.IsolatedAsyncioTestCase):
    async def test_move_legacy_and_avoid_conflicts(self):
        with tempfile.TemporaryDirectory() as home:
            q=Queue(home)
            old="2026-12-09_190000_aaaaaaaa"
            blocked="2026-12-09_200000_bbbbbbbb"
            with q.db:
                for name in [old,blocked]:
                    q.db.execute("INSERT INTO batches VALUES (?,?,?,?,?)",(name,0,"","{}",name))
                    (q.exports/name).mkdir()
                    (q.exports/name/"resume.txt").write_text("private")
            (q.exports/"2026-12-09"/"200000_bbbbbbbb").mkdir(parents=True)
            await q.close()
            q=Queue(home)
            try:
                self.assertEqual(q.unmoved,[blocked])
                moved=q.exports/"2026-12-09"/"190000_aaaaaaaa"
                self.assertEqual((moved/"resume.txt").read_text(),"private")
                self.assertTrue((q.exports/blocked/"resume.txt").exists())
                self.assertEqual(dates.organize(q.db,q.exports),[blocked])
                self.assertEqual(q.db.execute("SELECT folder FROM batches WHERE id=?",(old,)).fetchone()[0],
                                 "2026-12-09/190000_aaaaaaaa")
            finally:
                await q.close()

    async def test_local_submission_day(self):
        with tempfile.TemporaryDirectory() as home:
            q=Queue(home)
            try:
                q.configure(Controls(paused=True))
                with patch("astra.dates.time.strftime",return_value="2026-12-10/231500"):
                    q.submit(Batch(**payload(1)))
                row=q.dashboard()["jobs"][0]
                self.assertEqual(row["day"],"2026-12-10")
                self.assertTrue(row["folder"].startswith("2026-12-10/231500_"))
            finally:
                await q.close()
