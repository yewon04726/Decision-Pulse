"""GitHub Actions 지표 연결. 임시 DB만 쓰고, GitHub API는 httpx.MockTransport로 바꾼다 (네트워크 호출 없음).

실행 (backend 폴더에서): .venv/bin/python -m unittest tests.test_github_metrics -v
"""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import metric_registry  # noqa: E402
from services import github_metrics as gh  # noqa: E402
from services import metric_adapters  # noqa: E402

PID = 1
REPO = "acme/widgets"


def run(conclusion, minutes):
    return {"status": "completed", "conclusion": conclusion,
            "run_started_at": "2026-12-08T10:00:00Z", "updated_at": f"2026-12-08T10:{minutes:02d}:00Z"}


# 성공 3 (2·4·6분) + 실패 1 (10분) + 취소 1 (계산에서 뺀다)
RUNS = [run("success", 2), run("success", 4), run("success", 6), run("failure", 10), run("cancelled", 1)]


def fake_github(calls: list, runs=None, status=200):
    runs = RUNS if runs is None else runs

    def handler(req: httpx.Request):
        calls.append(req)
        if status != 200:
            return httpx.Response(status, json={"message": "nope"})
        if req.url.path == f"/repos/{REPO}":
            return httpx.Response(200, json={"full_name": REPO, "private": False})
        if req.url.path == f"/repos/{REPO}/actions/runs":
            return httpx.Response(200, json={"total_count": len(runs), "workflow_runs": runs})
        return httpx.Response(404, json={})

    return lambda: httpx.AsyncClient(base_url=gh.API, transport=httpx.MockTransport(handler))


class GitHubMetricsTest(unittest.TestCase):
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

    def setUp(self):
        gh.delete_link(PID)
        gh._cache.clear()

    def test_parse_repo(self):
        self.assertEqual(gh.parse_repo("https://github.com/acme/widgets.git"), REPO)
        self.assertEqual(gh.parse_repo("github.com/acme/widgets/actions"), REPO)
        self.assertEqual(gh.parse_repo(" acme/widgets "), REPO)
        self.assertIsNone(gh.parse_repo("acme"))
        self.assertIsNone(gh.parse_repo("https://gitlab.com/acme/widgets"))

    def test_registry_maps_ci_aliases_only(self):
        self.assertEqual(metric_registry.get("ci_failure_rate").resolver, "github_actions")
        # 배치 작업 실패와 CI 실패는 다른 지표다
        self.assertNotEqual(metric_registry.get("failed_job_count").resolver, "github_actions")
        self.assertEqual(metric_registry.canonicalize("CI 실패율"), "ci_failure_rate")
        self.assertEqual(metric_registry.canonicalize("빌드 시간"), "ci_duration_minutes")
        # 앞에 붙은 "최근/지난 + 기간"은 떼고 연결한다. 기간이 지표와 다르면 연결하지 않는다
        self.assertEqual(metric_registry.canonicalize("최근 일주일 CI 실패율", "%"), "ci_failure_rate")
        self.assertEqual(metric_registry.canonicalize("지난 7일 CI 실패율", "%"), "ci_failure_rate")
        self.assertIsNone(metric_registry.canonicalize("최근 하루 CI 실패율", "%"))
        self.assertIsNone(metric_registry.canonicalize("최근 일주일 사용자 수", "명"))  # 누적 지표는 기간을 떼지 않는다
        self.assertIsNone(metric_registry.get("ci_run_count"))  # 실행 횟수는 재검토 조건이 될 일이 없어 두지 않는다

    def test_not_connected_without_repo(self):
        project = db.get_project(PID)
        found, errors = asyncio.run(metric_adapters.resolve_metrics(project, ["ci_failure_rate"]))
        self.assertEqual(found, {})
        self.assertEqual(errors["ci_failure_rate"].reason, "not_connected")

    def test_connect_and_read(self):
        calls: list = []
        with mock.patch.object(gh, "_client", fake_github(calls)):
            res = self.client.put(f"/api/projects/{PID}/github", json={"repo": "https://github.com/acme/widgets"})
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["link"]["repo"], REPO)
            values = {m["metric_name"]: m["value"] for m in body["metrics"]}
            # 실패율 = 1 / 4 (취소 제외), 소요 시간 중앙값 = (4 + 6) / 2
            self.assertEqual(values, {"ci_failure_rate": 25.0, "ci_duration_minutes": 5.0})
            # 7일 범위로 조회
            runs_call = next(c for c in calls if c.url.path.endswith("/actions/runs"))
            self.assertTrue(runs_call.url.params["created"].startswith(">="))

            # adapter 경로 (재검토 판정에서 쓰는 경로) — 캐시를 써서 다시 호출하지 않는다
            n = len(calls)
            found, errors = asyncio.run(metric_adapters.resolve_metrics(db.get_project(PID), ["ci_failure_rate"]))
            self.assertEqual(found["ci_failure_rate"].value, 25.0)
            self.assertEqual(errors, {})
            self.assertEqual(len(calls), n)

    def test_bad_repo_is_rejected_and_not_saved(self):
        with mock.patch.object(gh, "_client", fake_github([], status=404)):
            res = self.client.put(f"/api/projects/{PID}/github", json={"repo": REPO})
        self.assertEqual(res.status_code, 404)
        self.assertIsNone(gh.get_link(PID))
        self.assertEqual(self.client.put(f"/api/projects/{PID}/github", json={"repo": "not a repo"}).status_code, 422)

    def test_github_error_becomes_unavailable(self):
        gh.set_link(PID, REPO)
        with mock.patch.object(gh, "_client", fake_github([], status=403)):
            found, errors = asyncio.run(metric_adapters.resolve_metrics(db.get_project(PID), ["ci_duration_minutes"]))
        self.assertEqual(found, {})
        self.assertEqual(errors["ci_duration_minutes"].reason, "unavailable")

    def test_no_runs_is_not_zero(self):
        gh.set_link(PID, REPO)
        with mock.patch.object(gh, "_client", fake_github([], runs=[run("cancelled", 1)])):
            found, errors = asyncio.run(metric_adapters.resolve_metrics(db.get_project(PID), ["ci_failure_rate"]))
        self.assertEqual(found, {})  # 0%로 만들지 않는다
        self.assertEqual(errors["ci_failure_rate"].reason, "unavailable")

    def test_disconnect(self):
        gh.set_link(PID, REPO)
        self.assertEqual(self.client.delete(f"/api/projects/{PID}/github").status_code, 204)
        self.assertIsNone(gh.get_link(PID))
        body = self.client.get(f"/api/projects/{PID}/github").json()
        self.assertIsNone(body["link"])
        self.assertNotIn("token_value", body)


if __name__ == "__main__":
    unittest.main()
