"""예정된 회의 일정 API. 임시 DB만 쓴다.

실행 (backend 폴더에서): .venv/bin/python -m unittest tests.test_scheduled_meetings -v
"""

import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402

PID = 1


class ScheduledMeetingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls._orig = db.DB_PATH
        db.DB_PATH = Path(cls._tmp.name) / "test.db"
        db.READ_ONLY = False
        import app as app_module
        cls._bg = [mock.patch.object(app_module.deep_review, "ENABLED", False),
                   mock.patch.dict(app_module.review_monitor.STATUS, {"enabled": False})]
        for p in cls._bg:
            p.start()
        cls.client = TestClient(app_module.app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        for p in cls._bg:
            p.stop()
        db.DB_PATH = cls._orig
        cls._tmp.cleanup()

    def test_add_list_delete(self):
        day = (date.today() + timedelta(days=3)).isoformat()
        r = self.client.post("/api/scheduled-meetings", json={"project_id": PID, "date": day, "title": "  검색   개편 회의 "})
        self.assertEqual(r.status_code, 201, r.text)
        m = r.json()
        self.assertEqual((m["date"], m["title"]), (day, "검색 개편 회의"))
        self.assertEqual([x["id"] for x in self.client.get(f"/api/scheduled-meetings?project_id={PID}").json()], [m["id"]])
        self.assertEqual(self.client.delete(f"/api/scheduled-meetings/{m['id']}?project_id=999").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/scheduled-meetings/{m['id']}?project_id={PID}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/scheduled-meetings?project_id={PID}").json(), [])

    def test_today_allowed_past_rejected(self):
        today = date.today().isoformat()
        r = self.client.post("/api/scheduled-meetings", json={"project_id": PID, "date": today, "title": "오늘 회의"})
        self.assertEqual(r.status_code, 201)
        self.client.delete(f"/api/scheduled-meetings/{r.json()['id']}?project_id={PID}")
        past = (date.today() - timedelta(days=1)).isoformat()
        self.assertEqual(self.client.post("/api/scheduled-meetings", json={"project_id": PID, "date": past, "title": "x"}).status_code, 422)

    def test_validation(self):
        day = (date.today() + timedelta(days=1)).isoformat()
        self.assertEqual(self.client.post("/api/scheduled-meetings", json={"project_id": PID, "date": day, "title": "   "}).status_code, 422)
        self.assertEqual(self.client.post("/api/scheduled-meetings", json={"project_id": PID, "date": "2026-13-40", "title": "x"}).status_code, 422)
        self.assertEqual(self.client.post("/api/scheduled-meetings", json={"project_id": 999, "date": day, "title": "x"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
