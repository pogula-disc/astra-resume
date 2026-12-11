import asyncio
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from astra import progress, sample
from astra.batches import Batch, Controls, Rerun
from astra.engine import workflow
from astra.queue import Queue
from astra.remote import request_line
from astra.web import app
from tests.test_engine import SOURCE, IDS, grade, edit, pipeline
from tests.test_queue import payload, until


def options(**values):
    return dict(request_id=uuid4().hex, model="gpt-6.2-sol", effort="high", **values)


class Goals(unittest.TestCase):
    def test_99_on_every_axis_stops_early(self):
        result = pipeline(grade(30), edit(), grade(1))
        self.assertEqual(result["after"], 99)
        self.assertEqual(result["status"], "Reviewed")
        self.assertIn("99+", result["stop"])

    def test_98_is_below_target_even_when_other_scores_are_perfect(self):
        result = pipeline(grade(30), edit(), grade(2), edit(text="Built Python APIs."), grade(1))
        self.assertEqual(result["after"], 99)
        self.assertEqual(len(result["history"]), 2)

    def test_evidence_can_limit_all_scores(self):
        assessment = grade(29, "evidence")
        deduction = assessment.deductions[0]
        assessment.deductions.extend(deduction.model_copy(update=dict(dimension=k, points=n))
                                     for k,n in [("Machine",39),("Engineering",53)])
        result = pipeline(assessment)
        self.assertEqual(result["scores"], {"Machine":61,"Recruiter":71,"Engineering":47})
        self.assertEqual(result["after"],47)
        self.assertEqual(result["status"],"Draft")
        self.assertIn("verified evidence",result["stop"])

    def test_previous_draft_guides_writer_only_and_best_is_retained(self):
        prior = {"bullets":[],"gaps":[{"gap":"Earlier feedback"}]}
        steps = workflow(SOURCE, "Build APIs", IDS, 3, False, False, prior)
        self.assertNotIn("previous_draft", next(steps)[3])
        writer = steps.send(grade(20))[3]
        self.assertEqual(writer["previous_draft"], prior)
        self.assertEqual(writer["prioritize_dimensions"][0],"Recruiter")
        self.assertNotIn("previous_draft", steps.send(edit())[3])
        steps.send(grade(8))
        steps.send(edit(text="A weaker version."))
        writer = steps.send(grade(15))[3]
        self.assertNotIn("weaker version", str(writer["candidate"]))
        steps.close()


class Versions(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.q = Queue(self.home.name)
        self.jobs = []

        async def fake(job, emit):
            self.jobs.append(job)
            return sample.demo(responsibilities_only=True)

        self.enterContext(patch.object(progress,"execute",fake))
        self.q.submit(Batch(**payload(2)))
        await until(lambda: not self.q.tasks)
        self.a, self.b = self.q.dashboard()["jobs"]

    async def asyncTearDown(self):
        await self.q.close()
        self.home.cleanup()

    async def test_new_version_settings_and_idempotency(self):
        key = self.a["id"]
        old = self.q.file(key,"docx")
        before = old.read_bytes()
        opts = Rerun(**options())
        batch = self.q.rerun(key,opts)
        self.assertEqual(self.q.rerun(key,opts),batch)
        await until(lambda: not self.q.tasks)
        self.assertEqual(len(self.jobs),3)
        job = self.jobs[-1]
        self.assertEqual(job.model,"gpt-6.2-sol")
        self.assertEqual(job.effort,"high")
        self.assertFalse(job.single)
        self.assertEqual(job.job,self.q.job(key).job)
        self.assertEqual(job.resume,SOURCE)
        self.assertEqual(job.selected,IDS[2:])
        self.assertEqual(len(job._previous["bullets"]),2)
        version = self.q.dashboard()["jobs"][0]
        self.assertEqual(version["previous_score"],94)
        self.assertFalse(version["target_met"])
        self.assertNotEqual(old,self.q.file(version["id"],"docx"))
        self.assertEqual(old.read_bytes(),before)
        self.q.delete(key)
        self.assertTrue(self.q.file(version["id"],"docx").is_file())

    async def test_batch_rerun_survives_restart_and_source_deletion(self):
        self.q.configure(Controls(paused=True))
        self.q.rerun(self.a["id"], Rerun(**options(processing="batch",single=True)))
        self.q.delete(self.a["id"])
        await self.q.close()
        self.q = Queue(self.home.name)
        version = self.q.dashboard()["jobs"][0]
        job = self.q.job(version["id"])
        with patch.dict(os.environ, OPENAI_API_KEY="offline"):
            body = json.loads(request_line(version["id"],job))["body"]
        self.assertEqual(body["model"],"gpt-6.2-sol")
        self.assertIn("previous_draft",json.loads(body["input"]))
        self.assertNotIn("alex@example.org", body["input"])

    async def test_delete_only_tracked_paths_and_remove_last_batch(self):
        a,b = self.a["id"],self.b["id"]
        paths = [self.q.file(a,fmt) for fmt in self.a["formats"]]
        other = self.q.file(b,"docx")
        extra = other.parent / "my-notes.txt"
        extra.write_text("Keep me")
        paths[0].unlink()
        self.q.delete(a)
        self.assertFalse(any(p.exists() for p in paths))
        self.assertTrue(other.exists())
        self.assertEqual(self.q.dashboard()["jobs"][0]["id"],b)
        self.q.delete(b)
        self.assertEqual(extra.read_text(),"Keep me")
        self.assertEqual(self.q.db.execute("SELECT COUNT(*) FROM batches").fetchone()[0],0)

    async def test_redirected_export_is_rejected_before_any_deletion(self):
        key = self.a["id"]
        doc = self.q.file(key,"docx")
        report = self.q.file(key,"report")
        target = Path(self.home.name)/"private.txt"
        target.write_text("keep")
        report.unlink()
        report.symlink_to(target)
        with self.assertRaises(ValueError):
            self.q.delete(key)
        self.assertTrue(doc.exists())
        self.assertEqual(target.read_text(),"keep")
        self.assertEqual(self.q.row(key)["state"],"done")

    async def test_queued_jobs_can_be_deleted_but_not_rerun(self):
        self.q.configure(Controls(paused=True))
        self.q.submit(Batch(**payload()))
        key = self.q.dashboard()["jobs"][0]["id"]
        with self.assertRaises(ValueError):
            self.q.rerun(key,Rerun(**options()))
        self.q.delete(key)
        self.q.configure(Controls(paused=False))
        self.assertFalse(self.q.tasks)
        self.assertFalse(self.q.has_waiting())

    async def test_delete_failed_cancelled_and_interrupted_without_exports(self):
        self.q.configure(Controls(paused=True))
        self.q.submit(Batch(**payload(3)))
        failed, cancelled, interrupted = self.q.dashboard()["jobs"][:3]
        self.q.cancel(cancelled["id"])
        for job, state in [(failed, "failed"), (interrupted, "interrupted")]:
            info = json.loads(self.q.row(job["id"])["info"])
            info.pop("formats")
            self.q.finish(job["id"], state, info, "Stopped")
        for job in (failed, cancelled, interrupted):
            self.q.delete(job["id"])
            with self.assertRaises(ValueError):
                self.q.row(job["id"])
        self.assertEqual(len(self.q.dashboard()["jobs"]), 2)

    async def test_running_delete_removes_checkpoint_and_releases_worker(self):
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def hold(job, emit, checkpoint):
            if not started.is_set():
                checkpoint({"resume": "private draft"})
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    stopped.set()
            return sample.demo(responsibilities_only=True)

        with patch.object(progress, "execute", hold):
            self.q.configure(Controls(parallel=1))
            self.q.submit(Batch(**payload(2), generated=True, keep_details=True))
            await until(started.is_set)
            removed, sibling = self.q.dashboard()["jobs"][:2]
            self.assertEqual(removed["state"], "running")
            self.assertEqual(sibling["state"], "queued")
            self.q.delete(removed["id"])
            await until(lambda: not self.q.tasks)
        self.assertTrue(stopped.is_set())
        self.assertEqual(self.q.row(sibling["id"])["state"], "done")
        self.q.checkpoint_test(removed["id"], {"resume": "late draft"})
        self.assertFalse(self.q.db.execute("SELECT 1 FROM test_drafts").fetchone())
        folder = self.q.exports / removed["folder"]
        self.assertFalse(list(folder.glob(removed["stem"] + ".*")))
        self.assertTrue(self.q.file(self.a["id"], "docx").exists())


class VersionAPI(unittest.TestCase):
    def test_confirmation_and_local_request_required(self):
        async def fake(job, emit, **kwargs):
            from astra.fictional import demo
            return demo()
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ,ASTRA_HOME=home,OPENAI_API_KEY="offline"), \
                patch.object(progress,"execute",fake), TestClient(app,headers={"X-Astra":"1"}) as c:
            c.post("/queue/batches",json=dict(payload(), fictional=True, keep_details=True))
            for _ in range(100):
                row=c.get("/queue").json()["jobs"][0]
                if row["state"]=="done":
                    break
                time.sleep(.02)
            base="/queue/jobs/"+row["id"]
            self.assertEqual(c.post(base+"/delete",json={}).status_code,422)
            self.assertEqual(c.post(base+"/delete",json={"confirmed":False}).status_code,422)
            self.assertEqual(c.post(base+"/delete",json={"confirmed":True},headers={"X-Astra":"0"}).status_code,403)
            self.assertEqual(c.post(base+"/rerun",json=dict(options(),selected=[0])).status_code,422)
            self.assertEqual(c.post(base+"/rerun",json=options(fictional=True, keep_details=True)).status_code,202)
            self.assertEqual(c.post(base+"/delete",json={"confirmed":True}).status_code,200)
            self.assertEqual(c.get(base+"/preview").status_code,400)
            self.assertEqual(c.get(base+"/file/pdf").status_code,400)
