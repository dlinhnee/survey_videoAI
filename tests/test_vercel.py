"""No cloud connection: check the CDN hand-off and protected routes locally."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from settings import Settings, load_settings, ROOT
from server import create_app
from instrument import load_config, file_hash
from prepare_vercel import prepare

class VercelTests(unittest.TestCase):
    def test_cloud_refuses_sqlite(self):
        with patch.dict(os.environ, {"SURVEY_HOST": "vercel", "DB_MODE":"sqlite", "SURVEY_PHASE":"demo"}):
            with self.assertRaises(ValueError):
                load_settings()

    def test_build_public_whitelist(self):
        prepare(ROOT)
        public = ROOT / "public"
        self.assertTrue((public / "index.html").is_file())
        self.assertFalse((public / "web/admin.html").exists())
        self.assertFalse((public / "questionnaire.json").exists())
        _, cfg = load_config()
        for v in cfg["stimuli"].values():
            for name in v["files"].values():
                p = public / "media" / name
                self.assertEqual(file_hash(p), p.stem)
        self.assertEqual({p.name for p in (public / "web").iterdir()}, {"style.css", "survey.js", "admin.js"})

    def test_assigned_video_redirect(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Settings("demo","sqlite",{},Path(tmp)/"test.db","test-admin-password-long",False,75)
            with patch.dict(os.environ, {"SURVEY_HOST": "vercel"}):
                app = create_app(s)
                client = TestClient(app, follow_redirects=False)
                self.assertEqual(client.get("/admin").status_code,401)
                self.assertEqual(client.get("/api/admin/demo").status_code,401)
                self.assertEqual(client.get("/api/video").status_code,409)
                client.get("/api/state")
                self.assertEqual(client.get("/api/video").status_code,404)
                cookie_name = "survey_v40_demo"
                token = client.cookies.get(cookie_name)
                study = app.state.study
                study.consent("demo",token,{"A1":"yes"})
                _,cfg = load_config()
                for stage in ("b_age","b_rest","c"):
                    data = {q["id"]: q["max"] if q["type"]=="scale" else q["options"][0]["value"] for q in cfg["groups"][stage]}
                    if stage == "b_age": data["AGE"] = "18_24"
                    if stage == "c": data["ATT2"] = 2
                    p,_ = study.advance("demo",token,stage,data)
                product,group=p["cell"].rsplit("_",1)
                name=cfg["stimuli"][product]["files"][group]
                state=client.get("/api/state").json()
                self.assertEqual(state["video_url"],"/api/video")
                self.assertNotIn("cell",state)
                r=client.get("/api/video",headers={"Range":"bytes=0-1023"})
                self.assertEqual(r.status_code,307)
                self.assertEqual(r.headers["location"],"/media/"+name)
                self.assertIn("no-store",r.headers["cache-control"])
                self.assertEqual(client.get("/api/video",headers={"Range":"bytes=0-1023"}).headers["location"],r.headers["location"])
                with study.database.db(write=True) as q:q.execute("UPDATE v40_participants SET stage=%s WHERE id=%s",("d1",p["id"]))
                self.assertEqual(client.get("/api/video").status_code,404)

if __name__ == "__main__":
    unittest.main()
