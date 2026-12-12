import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from astra import progress
from astra.engine import run
from astra.fictional import example_answer
from astra.model import Reassessment, SinglePass
from astra.web import app, Job
from tests.test_engine import SOURCE, IDS, edit, grade


def reassess(review):
    data = review.model_dump(exclude={"requirements", "terms"})
    return Reassessment(changed_terms=[], **data)


def answer():
    return SinglePass(initial=grade(14), revision=edit(), final=reassess(grade(5)))


def frame(kind, **payload):
    return ("event: " + kind + "\r\ndata: " + json.dumps(dict(type=kind, **payload)) + "\r\n\r\n").encode()


def frames(model):
    text = model.model_dump_json()
    yield b": keepalive\n\n"
    yield frame("response.created")
    yield frame("response.output_text.delta", delta=text[:20])
    yield frame("response.completed", response=dict(status="completed", usage={"total_tokens":321},
                output=[dict(type="message", content=[dict(type="output_text", text=text)])]))


def job(**extra):
    return dict(dict(resume=SOURCE, job="Build APIs", selected=IDS, single=True), **extra)


class Quick(unittest.TestCase):
    def evaluate(self, result):
        calls = []
        def stub(schema, instructions, data):
            calls.append(schema)
            return result
        output = run(SOURCE, "Build APIs", IDS, single=True, call=stub)
        self.assertEqual(calls, [SinglePass])
        return output

    def test_quick(self):
        result = self.evaluate(answer())
        self.assertEqual((result["before"], result["after"]), (86, 95))
        self.assertIn("Built order APIs.", result["resume"])
        self.assertIn("Example University", result["resume"])
        self.assertIn("self-assessment", result["report"])

    def test_no_regrading_identical_text(self):
        r = answer()
        r.revision.edits.clear()
        self.assertEqual(self.evaluate(r)["after"], 86)

    def test_protections(self):
        for revision in (edit(0), edit(text="Cut time by 99%"), edit(text="Client: Other")):
            r = answer()
            r.revision = revision
            self.assertEqual(self.evaluate(r)["resume"], SOURCE)
        r = answer()
        r.final.unsupported_new_claims.append("Unverified responsibility")
        self.assertEqual(self.evaluate(r)["resume"], SOURCE)

    def test_changed_evidence(self):
        r = answer()
        r.final.changed_terms = [r.initial.terms[0].model_copy(update={"evidence":"New location"})]
        self.assertEqual(self.evaluate(r)["final_terms"][0]["evidence"], "New location")
        r.final.changed_terms[0].keyword = "New keyword"
        self.assertEqual(self.evaluate(r)["resume"], SOURCE)

    def test_lower_score(self):
        r = answer()
        r.final = reassess(grade(40))
        self.assertEqual(self.evaluate(r)["resume"], SOURCE)


@patch.dict(os.environ, OPENAI_API_KEY="offline-test")
class Live(unittest.TestCase):
    def post(self, replies, **options):
        calls = []
        def handler(request):
            calls.append(json.loads(request.content))
            return replies.pop(0)
        make = httpx.AsyncClient
        with patch("astra.progress.httpx.AsyncClient", side_effect=lambda **kw: make(
                transport=httpx.MockTransport(handler), **kw)):
            response = TestClient(app).post("/run/live", json=job(fictional=True, keep_details=True, **options), headers={"X-Astra":"1"})
        self.assertEqual(response.status_code, 200, response.text[:100])
        return calls, [json.loads(line) for line in response.iter_lines()]

    def test_single_stream_for_unfixable_gap(self):
        answer = example_answer()
        answer.review.deductions[0].closure = "structural"
        calls, events = self.post([httpx.Response(200, content=b"".join(frames(answer)))])
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0]["stream"])
        self.assertFalse(calls[0]["store"])
        self.assertEqual(calls[0]["reasoning"]["effort"], "low")
        self.assertEqual([e["type"] for e in events],
                         ["started","call","connected","accepted","receiving","checking","result"])
        self.assertEqual(events[-2]["tokens"], 321)
        self.assertNotIn("Alex Morgan", str(events[:-1]))
        self.assertEqual(events[-1]["result"]["after"], 95)

    def test_multiple_calls(self):
        revised = example_answer()
        revised.roles[0].bullets.append("Rolled out checkout to Kubernetes with a canary deployment.")
        revised.review.deductions = []
        replies = [httpx.Response(200, content=b"".join(frames(m))) for m in (example_answer(), revised)]
        calls, events = self.post(replies)
        self.assertEqual([c["model"] for c in calls], ["gpt-6.3-astra"]*2)
        self.assertEqual([c["service_tier"] for c in calls], ["default"]*2)
        self.assertEqual([c["reasoning"]["effort"] for c in calls], ["low"]*2)
        self.assertEqual([e["number"] for e in events if e["type"]=="call"], [1,2])
        self.assertEqual(events[-1]["result"]["after"], 100)
        self.assertEqual(events[-1]["result"]["saved_pass"], 2)

    def test_perfect_result_skips_correction(self):
        answer = example_answer()
        answer.review.deductions = []
        calls, events = self.post([httpx.Response(200, content=b"".join(frames(answer)))])
        self.assertEqual(len(calls), 1)
        self.assertEqual(events[-1]["result"]["after"], 100)

    def test_completed_invalid_schema_repairs_once_without_echoing_content(self):
        invalid = dict(status="completed", output=[dict(type="message", content=[
            dict(type="output_text", text='{"summary":"private_draft_marker"}')])])
        calls, events = self.post([
            httpx.Response(200, content=frame("response.completed", response=invalid)),
            httpx.Response(200, content=b"".join(frames(example_answer())))])
        self.assertEqual(len(calls), 2)
        self.assertIn("repair", json.loads(calls[1]["input"][-1]["content"][0]["text"]))
        self.assertNotIn("private_draft_marker", json.dumps(calls[1]["input"]))
        self.assertEqual(events[-1]["result"]["after"], 95)
        self.assertEqual(events[-1]["result"]["saved_pass"], 2)

    def test_refusal_does_not_trigger_another_call(self):
        refusal = dict(status="completed", output=[dict(type="message", content=[dict(type="refusal")])])
        calls, events = self.post([httpx.Response(200, content=frame("response.completed", response=refusal))])
        self.assertEqual(len(calls), 1)
        self.assertEqual(events[-1]["type"], "error")

    def test_incomplete_stream(self):
        for reply in [httpx.Response(200, content=frame("response.output_text.delta",delta="private")),
                      httpx.Response(429, text="private"), httpx.Response(200, content=frame("response.failed"))]:
            calls, events = self.post([reply])
            self.assertEqual(len(calls), 1)
            self.assertEqual(events[-1]["type"], "error")
            self.assertNotIn("private", str(events))

    def test_options(self):
        response = TestClient(app).post("/run/live", json=job(effort="invalid"), headers={"X-Astra":"1"})
        self.assertEqual(response.status_code, 422)


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # These tests replace the entire network call. Ignore host proxy settings.
        client = httpx.AsyncClient
        self.enterContext(patch.object(progress.httpx, "AsyncClient",
                                       side_effect=lambda **kw: client(trust_env=False, **kw)))

    async def test_heartbeat_and_disconnect(self):
        cancelled = asyncio.Event()
        async def slow(*args):
            try:
                await asyncio.sleep(60)
            finally:
                cancelled.set()
        with patch.object(progress, "stream_ask", slow), patch.object(progress, "HEARTBEAT", .02):
            stream = progress.stream(Job(**job(single=False)))
            async for line in stream:
                if json.loads(line)["type"] == "heartbeat":
                    break
            await stream.aclose()
            self.assertTrue(cancelled.is_set())

    async def test_timeout(self):
        async def slow(*args):
            await asyncio.sleep(60)
        with patch.object(progress, "stream_ask", slow), patch.object(progress, "CALL_TIMEOUT", .02):
            events = [json.loads(line) async for line in progress.stream(Job(**job()))]
            self.assertEqual(events[-1]["type"], "error")
            self.assertIn("limit", events[-1]["message"])
