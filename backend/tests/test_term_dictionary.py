"""프로젝트 기술 용어 사전 + 후보 용어 표시. 임시 DB만 쓴다 (LLM/OpenRouter 호출 없음).

실행 (backend 폴더에서): .venv/bin/python -m unittest tests.test_term_dictionary -v
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
from services import term_dictionary as td  # noqa: E402

PID = 1


def _terms(pairs):
    return [td.ProjectTerm(id=f"t{i}", project_id=PID, canonical=c, surface=s, origin="user", created_at="")
            for i, (c, s) in enumerate(pairs)]


TERMS = _terms([
    ("Kubernetes", "Kubernetes"), ("Kubernetes", "쿠버네티스"), ("Kubernetes", "쿠버"),
    ("Redis", "Redis"), ("Redis", "레디스"),
    ("Grafana", "Grafana"), ("Grafana", "그라파나"),
    ("Kafka", "Kafka"), ("Kafka", "카프카"),
    ("OpenSearch", "오픈서치"),
])


def _marks(text):
    return [(m.surface, m.canonical, m.how) for m in td.find_marks(text, TERMS)]


class MatcherTest(unittest.TestCase):
    def test_exact_with_particle(self):
        self.assertEqual(_marks("쿠버네티스로 옮기고 레디스는 유지한다"),
                         [("쿠버네티스", "Kubernetes", "exact"), ("레디스", "Redis", "exact")])

    def test_already_canonical_is_not_marked(self):
        self.assertEqual(_marks("Kafka와 kubernetes 설정"), [])

    def test_space_insensitive(self):
        self.assertEqual(_marks("오픈 서치를 검토"), [("오픈 서치", "OpenSearch", "exact")])

    def test_longest_surface_wins(self):
        self.assertEqual(_marks("쿠버네티스 클러스터"), [("쿠버네티스", "Kubernetes", "exact")])
        self.assertEqual(_marks("쿠버 클러스터"), [("쿠버", "Kubernetes", "exact")])

    def test_no_partial_word(self):
        self.assertEqual(_marks("레디스캐시 정책과 레디 상태"), [])

    def test_fuzzy_stt_variant(self):
        self.assertEqual(_marks("그래파나 대시보드"), [("그래파나", "Grafana", "fuzzy")])

    def test_default_fuzzy_needs_four_syllables(self):
        d = [td.ProjectTerm(id="d", project_id=0, canonical="Ollama", surface="올라마", origin="default", created_at="")]
        self.assertEqual(td.find_marks("지표가 올라가 있다", d), [])

    def test_unrelated_words_not_marked(self):
        self.assertEqual(_marks("설정 파일과 대시보드를 정리하고 일정은 다음 주로"), [])

    def test_ambiguous_surface_not_marked(self):
        terms = _terms([("Amazon S3", "아마존"), ("AWS", "아마존")])
        self.assertEqual(td.find_marks("아마존에 올린다", terms), [])


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls._orig = db.DB_PATH
        db.DB_PATH = Path(cls._tmp.name) / "test.db"
        db.READ_ONLY = False
        import app as app_module
        cls.app = app_module
        # 백그라운드 monitor(재검토·Deep Review)는 켜지 않는다 (실제 Paperclip/지표 서버를 건드리지 않음)
        cls._bg = [mock.patch.object(app_module.deep_review, "ENABLED", False),
                   mock.patch.dict(app_module.review_monitor.STATUS, {"enabled": False})]
        for p in cls._bg:
            p.start()
        cls.client = TestClient(app_module.app).__enter__()  # lifespan → init_db + ensure_schema

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        for p in cls._bg:
            p.stop()
        db.DB_PATH = cls._orig
        cls._tmp.cleanup()

    def test_add_list_delete_and_marks(self):
        r = self.client.post(f"/api/projects/{PID}/terms", json={"canonical": "Karpenter", "surface": "카펜터"})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual({(t["surface"], t["origin"]) for t in r.json()["added"]}, {("Karpenter", "stack"), ("카펜터", "user")})
        # 같은 쌍은 다시 들어가지 않는다
        r2 = self.client.post(f"/api/projects/{PID}/terms", json={"canonical": "Karpenter", "surface": "카펜터"})
        self.assertEqual(r2.json()["added"], [])

        source = db.get_source("meeting_01_database")
        draft = {"topic": "infra", "title": "카펜터 도입", "decision": "노드 확장은 카펜터로 한다", "rationale": "",
                 "assumptions": [], "review_trigger": None, "evidence": "카펜터로 가죠", "evidence_in_source": True}
        cand = db.insert_candidates(PID, source, [draft], extractor="test")[0]
        marks = self.client.get(f"/api/projects/{PID}/term-marks").json()
        self.assertIn(cand.id, marks)
        self.assertEqual([(m["surface"], m["canonical"]) for m in marks[cand.id]["decision"]], [("카펜터", "Karpenter")])
        self.assertEqual(len(marks[cand.id]["evidence"]), 1)
        # 표시는 후보 내용을 바꾸지 않는다
        self.assertEqual(db.get_candidate(cand.id).decision, "노드 확장은 카펜터로 한다")

        terms = self.client.get(f"/api/projects/{PID}/terms").json()
        for t in terms:
            self.assertEqual(self.client.delete(f"/api/projects/{PID}/terms/{t['id']}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/projects/{PID}/terms").json(), [])
        self.assertEqual(self.client.delete(f"/api/projects/{PID}/terms/nope").status_code, 404)

    def test_variant_failure_keeps_canonical(self):
        with mock.patch.object(td.config, "OPENROUTER_API_KEY", ""):
            r = self.client.post(f"/api/projects/{PID}/terms", json={"canonical": "Argo CD", "generate_variants": True})
        self.assertEqual(r.status_code, 201)
        self.assertEqual([t["surface"] for t in r.json()["added"]], ["Argo CD"])
        self.assertIsNotNone(r.json()["warning"])

    def test_generated_variants_are_stored_as_auto(self):
        async def fake(names):
            return {"Helm": ["헬름", "  "]}
        with mock.patch.object(td, "generate_variants", fake):
            r = self.client.post(f"/api/projects/{PID}/terms", json={"canonical": "Helm", "generate_variants": True})
        self.assertEqual({(t["surface"], t["origin"]) for t in r.json()["added"]}, {("Helm", "stack"), ("헬름", "auto")})

    def test_defaults_apply_and_can_be_turned_off(self):
        defaults = self.client.get("/api/term-defaults").json()
        self.assertIn("쿠버네티스", defaults["Kubernetes"])
        source = db.get_source("meeting_01_database")
        draft = {"topic": "infra", "title": "배포", "decision": "쿠버네티스로 옮긴다", "rationale": "", "assumptions": [],
                 "review_trigger": None, "evidence": "쿠버네티스로 가죠", "evidence_in_source": True}
        cand = db.insert_candidates(PID, source, [draft], extractor="test")[0]
        marks = self.client.get(f"/api/projects/{PID}/term-marks").json()
        self.assertEqual([m["canonical"] for m in marks[cand.id]["decision"]], ["Kubernetes"])
        self.assertEqual(self.client.put(f"/api/projects/{PID}/term-defaults/Kubernetes?enabled=false").status_code, 204)
        self.assertNotIn(cand.id, self.client.get(f"/api/projects/{PID}/term-marks").json())
        self.client.put(f"/api/projects/{PID}/term-defaults/Kubernetes?enabled=true")
        self.assertIn(cand.id, self.client.get(f"/api/projects/{PID}/term-marks").json())
        self.assertEqual(self.client.put(f"/api/projects/{PID}/term-defaults/Nope?enabled=false").status_code, 404)
        db.ignore_candidate(cand.id)

    def test_project_term_overrides_default_surface(self):
        self.client.post(f"/api/projects/{PID}/terms", json={"canonical": "K8s 플랫폼", "surface": "쿠버"})
        terms = {(t.surface, t.canonical) for t in td.effective_terms(PID)}
        self.assertIn(("쿠버", "K8s 플랫폼"), terms)
        self.assertNotIn(("쿠버", "Kubernetes"), terms)
        for t in self.client.get(f"/api/projects/{PID}/terms").json():
            self.client.delete(f"/api/projects/{PID}/terms/{t['id']}")

    def test_unknown_project(self):
        self.assertEqual(self.client.get("/api/projects/999/terms").status_code, 404)


if __name__ == "__main__":
    unittest.main()
