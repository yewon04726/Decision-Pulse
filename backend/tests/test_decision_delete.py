"""결정 삭제: 딸린 기록 정리, 버전 이력/진행 중 작업 보호, 지식 저장소 사본 정리 (외부 호출 없음).
실행 (backend 폴더에서): .venv/bin/python -m unittest tests.test_decision_delete -v
"""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402
from services import decision_delete as dd  # noqa: E402
from services import gbrain_sync  # noqa: E402

PID = 1
DEC = "DEC-2026-0321-CACHE"
NOW = "2026-12-09T10:00:00"


class DecisionDeleteTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = (db.DB_PATH, dd.KNOWLEDGE_TARGETS, gbrain_sync.GBRAIN_SYNC_ENABLED)
        db.DB_PATH = Path(self._tmp.name) / "test.db"
        db.READ_ONLY = False
        db.init_db()
        dd.KNOWLEDGE_TARGETS = {}  # Dify 호출 없음
        gbrain_sync.GBRAIN_SYNC_ENABLED = False

    def tearDown(self):
        db.DB_PATH, dd.KNOWLEDGE_TARGETS, gbrain_sync.GBRAIN_SYNC_ENABLED = self._orig
        self._tmp.cleanup()

    def _attach_records(self, memo_status: str = "completed", run_status: str = "COMPLETED") -> None:
        with db.connect() as c:
            c.execute("INSERT INTO sources (id, project_id, title, type, summary, content, created_at) VALUES ('SRC-T', 1, 't', 'meeting', '', 'x', ?)", (NOW,))
            c.execute(
                "INSERT INTO candidates (id, project_id, source_id, topic, title, decision, rationale, assumptions_json, "
                "evidence, evidence_in_source, status, decision_id, extractor, created_at, resolved_at) "
                "VALUES ('CAND-T', 1, 'SRC-T', 'cache', 't', 'd', '', '[]', 'x', 1, 'approved', ?, 'test', ?, ?)",
                (DEC, NOW, NOW),
            )
            c.execute("INSERT INTO decision_sources (decision_id, source_id, evidence_text) VALUES (?, 'SRC-T', 'x')", (DEC,))
            c.execute(
                "INSERT INTO review_events (project_id, decision_id, previous_status, new_status, detected_at) "
                "VALUES (1, ?, 'ACTIVE', 'REVIEW_DUE', ?)", (DEC, NOW),
            )
            c.execute(
                "INSERT INTO decision_review_memos (project_id, decision_id, detected_by, status, prompt_version, created_at) "
                "VALUES (1, ?, 'review_event', ?, 'v1', ?)", (DEC, memo_status, NOW),
            )
            run = c.execute(
                "INSERT INTO deep_review_runs (project_id, decision_id, status, created_at, updated_at) VALUES (1, ?, ?, ?, ?)",
                (DEC, run_status, NOW, NOW),
            ).lastrowid
            c.execute(
                "INSERT INTO deep_review_artifacts (run_id, role, iteration, payload_json, created_at) VALUES (?, 'critic', 1, '{}', ?)",
                (run, NOW),
            )
            c.execute("INSERT INTO decision_folders (id, project_id, name, created_at) VALUES ('F1', 1, '테스트', ?)", (NOW,))
            c.execute("INSERT INTO decision_folder_members (decision_id, folder_id) VALUES (?, 'F1')", (DEC,))

    def _count(self, sql: str) -> int:
        with db.connect() as c:
            return c.execute(sql, (DEC,)).fetchone()[0]

    def test_deletes_decision_and_related_records_only(self):
        self._attach_records()
        before = len(db.list_decisions(PID))
        result = asyncio.run(dd.delete_decision(PID, DEC))
        self.assertIsNone(db.get_decision(DEC))
        self.assertEqual(len(db.list_decisions(PID)), before - 1)
        for table in ("candidates", "decision_sources", "review_events", "decision_review_memos",
                      "deep_review_runs", "decision_folder_members"):
            self.assertEqual(self._count(f"SELECT count(*) FROM {table} WHERE decision_id = ?"), 0, table)
        with db.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM deep_review_artifacts").fetchone()[0], 0)
            self.assertIsNotNone(c.execute("SELECT 1 FROM sources WHERE id = 'SRC-T'").fetchone())  # 원문은 유지
            self.assertIsNotNone(c.execute("SELECT 1 FROM decision_folders WHERE id = 'F1'").fetchone())  # 폴더는 유지
        self.assertEqual(result.removed["decision"], 1)
        self.assertEqual(result.knowledge, {"gbrain": "disabled", "dify": "not_connected"})

    def test_version_chain_is_protected(self):
        with db.connect() as c:
            c.execute("UPDATE decisions SET status='superseded', superseded_by=? WHERE id='DEC-2026-0314-DB'", (DEC,))
        for target in (DEC, "DEC-2026-0314-DB"):
            with self.assertRaises(dd.DecisionDeleteError) as e:
                asyncio.run(dd.delete_decision(PID, target))
            self.assertEqual(e.exception.status, 409)
        self.assertIsNotNone(db.get_decision(DEC))

    def test_running_review_blocks_delete(self):
        self._attach_records(run_status="ANALYZING")
        with self.assertRaises(dd.DecisionDeleteError) as e:
            asyncio.run(dd.delete_decision(PID, DEC))
        self.assertEqual(e.exception.status, 409)
        self.assertIsNotNone(db.get_decision(DEC))
        self.assertEqual(self._count("SELECT count(*) FROM review_events WHERE decision_id = ?"), 1)  # 아무것도 안 지움

    def test_unknown_or_other_project_is_404(self):
        with db.connect() as c:
            c.execute("INSERT INTO projects (id, name, slug, created_at) VALUES (2, 'other', 'other', ?)", (NOW,))
        for pid, did in ((PID, "DEC-NOPE"), (2, DEC)):
            with self.assertRaises(dd.DecisionDeleteError) as e:
                asyncio.run(dd.delete_decision(pid, did))
            self.assertEqual(e.exception.status, 404)

    def test_gbrain_markdown_removed_and_synced(self):
        brain = Path(self._tmp.name) / "brain"
        brain.mkdir()
        md = brain / gbrain_sync.markdown_filename(DEC)
        md.write_text("x", encoding="utf-8")
        orig = (dd.gbrain_sync.GBRAIN_DECISIONS_DIR, dd.gbrain_sync._gbrain_source_sync)
        synced = []

        async def fake_sync():
            synced.append(md.exists())
            return {}

        gbrain_sync.GBRAIN_SYNC_ENABLED = True
        gbrain_sync.GBRAIN_DECISIONS_DIR, gbrain_sync._gbrain_source_sync = brain, fake_sync
        try:
            result = asyncio.run(dd.delete_decision(PID, DEC))
        finally:
            gbrain_sync.GBRAIN_DECISIONS_DIR, gbrain_sync._gbrain_source_sync = orig
        self.assertEqual(result.knowledge["gbrain"], "deleted")
        self.assertEqual(synced, [False])  # 파일을 지운 뒤 sync


if __name__ == "__main__":
    unittest.main()
