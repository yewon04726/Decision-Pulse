"""프로젝트 이름·설명 수정. 임시 DB만 쓴다.

실행 (backend 폴더에서): .venv/bin/python -m unittest tests.test_project_update -v
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402

PID = 1


class ProjectUpdateTest(unittest.TestCase):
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

    def test_rename_keeps_slug(self):
        before = self.client.get(f"/api/projects/{PID}").json()
        r = self.client.patch(f"/api/projects/{PID}", json={"name": "  Decision   Pulse ", "description": " 결정 관리 "})
        self.assertEqual(r.status_code, 200, r.text)
        after = r.json()
        self.assertEqual((after["name"], after["description"]), ("Decision Pulse", "결정 관리"))
        self.assertEqual(after["slug"], before["slug"])
        # 설명만 바꾸면 이름은 그대로
        self.assertEqual(self.client.patch(f"/api/projects/{PID}", json={"description": ""}).json()["name"], "Decision Pulse")

    def test_validation(self):
        self.assertEqual(self.client.patch(f"/api/projects/{PID}", json={"name": "   "}).status_code, 422)
        self.assertEqual(self.client.patch(f"/api/projects/{PID}", json={"name": "x" * 81}).status_code, 422)
        self.assertEqual(self.client.patch("/api/projects/999", json={"name": "x"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
