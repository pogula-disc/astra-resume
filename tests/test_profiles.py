import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from astra.candidate import extract
from astra.web import app
from tests.test_candidate import SOURCE, submission


def approve(data, **extra):
    return dict(resume=data["source"], revision=data["revision"], confirmed=True, **extra)


def generation(data, count=1):
    return dict(request_id=uuid4().hex, revision=data["revision"], fictional=True,
                postings=[dict(title="Developer", job=f"Build APIs {i}") for i in range(count)])


class SavedProfiles(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.db = os.path.join(home, "queue.sqlite")
        self.enterContext(patch.dict(os.environ, ASTRA_HOME=home, OPENAI_API_KEY="offline"))

    def client(self):
        return TestClient(app, headers={"X-Astra":"1"})

    def save(self, c, source=SOURCE):
        data = c.post("/queue/profiles/draft", json={"resume":source}).json()
        key = c.post("/queue/profiles", json=approve(data)).json()["id"]
        return c.get("/queue/profiles/"+key).json()

    def test_free_save_restart_and_private_routes(self):
        with patch.dict(os.environ, OPENAI_API_KEY=""), self.client() as c:
            saved = self.save(c)
            self.assertEqual(c.get("/queue").json()["jobs"], [])
            self.assertEqual(c.get("/queue/profiles", headers={"X-Astra":"0"}).status_code,403)
            self.assertEqual(c.post("/queue/profiles", json=approve(saved),
                                    headers={"Origin":"https://example.org"}).status_code,403)
        with self.client() as c:
            rows = c.get("/queue/profiles").json()
            self.assertEqual(len(rows), 1)
            self.assertNotIn("alex@example.org", str(rows))
            detail = c.get("/queue/profiles/"+rows[0]["id"]).json()
            self.assertTrue(detail["confirmed"])
            self.assertEqual(detail["source"], SOURCE)
            for field in ("name","email","phone","linkedin","education","roles","revision"):
                self.assertEqual(detail[field], extract(SOURCE)[0][field])

    def test_draft_needs_confirmation_and_exact_reupload_reuses_it(self):
        with self.client() as c:
            draft = c.post("/queue/profiles/draft",json={"resume":SOURCE}).json()
            self.assertFalse(draft["confirmed"])
            url="/queue/profiles/"+draft["id"]+"/generate"
            self.assertEqual(c.post(url,json=generation(draft)).status_code,400)
            self.assertEqual(c.post("/queue/profiles",json=dict(approve(draft),confirmed=False)).status_code,422)
            self.assertEqual(self.save(c)["id"],draft["id"])
            same=c.post("/queue/profiles/draft",json={"resume":SOURCE}).json()
            self.assertTrue(same["confirmed"])
            self.assertEqual(same["id"],draft["id"])

    def test_upgrade_repairs_cached_location_without_duplicating_saved_profile(self):
        source = SOURCE.replace("Client: Northwind", "Client: Northwind (Seattle, WA)")
        with self.client() as c:
            saved = self.save(c, source)
        db = sqlite3.connect(self.db)
        with db:
            details = json.loads(db.execute("SELECT details FROM profiles").fetchone()[0])
            details["roles"][0]["client"] = "Northwind (Seattle, WA"
            details["revision"] = "0" * 64
            db.execute("UPDATE profiles SET revision=?, details=?", (details["revision"], json.dumps(details)))
            db.execute("DELETE FROM profile_migrations WHERE name='client-parentheses'")
        db.close()
        with self.client() as c:
            updated = c.get("/queue/profiles/" + saved["id"]).json()
            self.assertEqual(updated["roles"][0]["client"], "Northwind (Seattle, WA)")
            self.assertEqual(updated["revision"], saved["revision"])
            self.assertTrue(updated["confirmed"])
            self.assertEqual(updated["source"], source)
            self.assertEqual(self.save(c, source)["id"], saved["id"])
            self.assertEqual(len(c.get("/queue/profiles").json()), 1)

    def test_delete_cancelled_and_queued_jobs_keeps_reusable_profile(self):
        with self.client() as c:
            c.post("/queue/settings", json={"paused": True})
            saved = self.save(c)
            url = "/queue/profiles/" + saved["id"]
            c.post(url + "/generate", json=generation(saved, 2))
            a, b = ["/queue/jobs/" + j["id"] for j in c.get("/queue").json()["jobs"]]
            self.assertEqual(c.post(a + "/cancel", json={}).status_code, 200)
            self.assertEqual(c.post(a + "/delete", json={"confirmed": False}).status_code, 422)
            for path in (a, b):
                self.assertEqual(c.post(path + "/delete", json={"confirmed": True}).status_code, 200)
        with self.client() as c:
            self.assertEqual(c.get("/queue").json()["jobs"], [])
            self.assertEqual(c.get(url).json()["source"], SOURCE)
            self.assertEqual(c.post(url + "/generate", json=generation(saved)).status_code, 202)

    def test_two_batches_no_source_and_60_active_limit(self):
        with self.client() as c:
            c.post("/queue/settings",json={"paused":True})
            saved = self.save(c)
            url="/queue/profiles/"+saved["id"]+"/generate"
            request=generation(saved,59)
            with patch("astra.candidate.extract",side_effect=AssertionError("Must use stored facts")):
                first=c.post(url,json=request)
                self.assertEqual(first.status_code,202)
                self.assertEqual(c.post(url,json=request).json(),first.json())
                self.assertEqual(c.post(url,json=dict(generation(saved),processing="batch")).status_code,202)
                self.assertEqual(c.post(url,json=generation(saved)).status_code,400)
            jobs=c.get("/queue").json()["jobs"]
            self.assertEqual(len(jobs),60)
            self.assertEqual({j["profile_id"] for j in jobs},{saved["id"]})
            common=c.get("/queue/jobs/"+jobs[0]["id"]).json()["common"]
            self.assertEqual(common["resume"],SOURCE)
            self.assertEqual(common["selected"],extract(SOURCE)[1])
            for field,value in (("resume","other"),("candidate","other"),("selected",[0]),("calibration",True)):
                self.assertEqual(c.post(url,json={**generation(saved),field:value}).status_code,422)

    def test_inline_progress_tracks_duplicate_titles_by_id_and_restores_postings(self):
        with self.client() as c:
            c.post("/queue/settings", json={"paused": True})
            saved = self.save(c)
            url = "/queue/profiles/" + saved["id"] + "/generate"
            body = generation(saved, 60)
            receipt = c.post(url, json=body).json()
            ids = receipt["job_ids"]
            self.assertEqual(len(set(ids)), 60)
            self.assertEqual(c.post(url, json=body).json(), receipt)
            path = "/queue/progress"
            self.assertEqual(c.post(path, json={"ids":ids}, headers={"X-Astra":"0"}).status_code, 403)
            for invalid in ([], ids + [ids[0]], ["unknown"]):
                self.assertEqual(c.post(path, json={"ids":invalid}).status_code, 422)
            restored = c.post(path, json={"ids":ids, "include_postings":True}).json()
            self.assertTrue(restored["paused"])
            self.assertEqual([restored["jobs"][key]["job"] for key in ids],
                             [post["job"] for post in body["postings"]])
            self.assertEqual(restored["jobs"][ids[0]]["candidate"], saved["name"])
            self.assertNotIn("alex@example.org", str(restored))
            c.post("/queue/jobs/" + ids[0] + "/delete", json={"confirmed":True}).raise_for_status()
            c.post("/queue/jobs/" + ids[1] + "/cancel", json={}).raise_for_status()
            items = c.post(path, json={"ids":ids[:3]}).json()["jobs"]
            self.assertEqual(set(items), set(ids[1:3]))
            self.assertEqual(items[ids[1]]["state"], "cancelled")
            self.assertEqual(items[ids[2]], dict(batch=receipt["batch"],state="queued",score=None))

    def test_same_names_edit_stale_tab_and_snapshot_isolation(self):
        with self.client() as c:
            c.post("/queue/settings",json={"paused":True})
            a=self.save(c)
            b=self.save(c,SOURCE.replace("alex@","other@"))
            self.assertNotEqual(a["id"],b["id"])
            self.assertEqual(len(c.get("/queue/profiles").json()),2)
            url="/queue/profiles/"+a["id"]
            self.assertEqual(c.post(url+"/generate",json=generation(a)).status_code,202)
            job=c.get("/queue").json()["jobs"][0]
            revised=c.post("/candidate",json={"resume":SOURCE.replace("Northwind","Updated")}).json()
            change=approve(revised,profile_id=a["id"],previous_revision=a["revision"])
            self.assertEqual(c.post("/queue/profiles",json=change).json()["id"],a["id"])
            self.assertEqual(c.post(url+"/generate",json=generation(a)).status_code,400)
            self.assertEqual(c.post(url+"/delete",json=dict(confirmed=True,revision=a["revision"])).status_code,400)
            self.assertEqual(c.post("/queue/profiles",json=approve(a,profile_id=a["id"],previous_revision=a["revision"])).status_code,400)
            self.assertIn("Updated",c.get(url).json()["source"])
            self.assertEqual(c.get("/queue/profiles/"+b["id"]).json()["source"],b["source"])
            self.assertEqual(c.get("/queue/jobs/"+job["id"]).json()["common"]["resume"],SOURCE)
            self.assertEqual(c.post(url+"/generate",json=generation(revised)).status_code,202)
            self.assertEqual(c.post(url+"/delete",json=dict(confirmed=True,revision=revised["revision"])).status_code,200)
            self.assertEqual(c.get(url).status_code,400)
            jobs=c.get("/queue").json()["jobs"]
            self.assertEqual(len(jobs),2)
            self.assertTrue(all(j["profile_id"] is None for j in jobs))

    def test_legacy_import_is_once_and_uses_originals(self):
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE batches(id TEXT PRIMARY KEY,created REAL,fingerprint TEXT,common TEXT,folder TEXT UNIQUE)")
            for i,source in enumerate([SOURCE,SOURCE,SOURCE.replace("alex@","other@"),SOURCE.replace("alex@","fiction@")]):
                common=dict(resume=source,calibration=i==3)
                db.execute("INSERT INTO batches VALUES (?,?,?,?,?)",(str(i),i,"",json.dumps(common),str(i)))
        with self.client() as c:
            profiles=c.get("/queue/profiles").json()
            self.assertEqual(len(profiles),2)
            self.assertFalse(any(p["confirmed"] for p in profiles))
            self.assertEqual(self.save(c)["source"],SOURCE)
            for p in profiles:
                url="/queue/profiles/"+p["id"]
                revision=c.get(url).json()["revision"]
                self.assertEqual(c.post(url+"/delete",json={"confirmed":True,"revision":revision}).status_code,200)
        with self.client() as c:
            self.assertEqual(c.get("/queue/profiles").json(),[])

    def test_original_confirmation_route_also_saves_profile(self):
        with self.client() as c:
            c.post("/queue/settings",json={"paused":True})
            response=c.post("/queue/confirmed",json=dict(submission(), fictional=True))
            self.assertEqual(response.status_code,202)
            profile=c.get("/queue/profiles").json()[0]
            self.assertTrue(profile["confirmed"])
            self.assertEqual(profile["id"],response.json()["profile_id"])
