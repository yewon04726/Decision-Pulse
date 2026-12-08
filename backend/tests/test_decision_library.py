"""Folder and replacement lifecycle tests. Temporary SQLite only; external services mocked."""
import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db
from schemas import AgentChatResponse, RetrievedChunk, KnowledgeSyncStatus, Metric
from services import decision_library as library, knowledge_sync, review_monitor


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original, self.read_only = db.DB_PATH, db.READ_ONLY
        db.DB_PATH = Path(self.tmp.name) / 'test.db'
        db.READ_ONLY = False
        db.init_db()
        self.pid = 1
        self.source = db.get_source('meeting_01_database')
        self.folder = library.save_folder(1, 'DB 운영')

    def tearDown(self):
        db.DB_PATH, db.READ_ONLY = self.original, self.read_only
        self.tmp.cleanup()

    def candidate(self, threshold=1200):
        return db.insert_candidates(self.pid, self.source, [{
            'topic': 'database', 'title': 'SQLite 유지', 'decision': 'SQLite를 유지한다',
            'rationale': '운영 부담', 'assumptions': [],
            'review_trigger': {'type': 'metric', 'metric': 'user_count', 'operator': '>', 'threshold': threshold, 'description': f'사용자 {threshold}명 초과'},
            'evidence': 'SQLite를 유지한다', 'evidence_in_source': True,
        }], 'test')[0]

    def approved(self, threshold=1200):
        return db.approve_candidate(self.candidate(threshold).id, {'folder_id': self.folder['id']})[1]

    def test_migration_preserves_rows_and_makes_v8_backup(self):
        with sqlite3.connect(db.DB_PATH) as c:
            c.execute('DROP TABLE decision_folder_members')
            c.execute('DROP TABLE decision_folders')
            c.execute('PRAGMA user_version=8')
            before = c.execute('SELECT * FROM decisions ORDER BY id').fetchall()
        db.init_db()
        db.init_db()  # idempotent
        with sqlite3.connect(db.DB_PATH) as c:
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0], 9)
            self.assertEqual(c.execute('SELECT * FROM decisions ORDER BY id').fetchall(), before)
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
        backups = list(Path(self.tmp.name).glob('*.v8-backup-*'))
        self.assertEqual(len(backups), 1)
        with sqlite3.connect(backups[0]) as c:
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0], 8)

    def test_folder_move_undo_delete_never_changes_decision(self):
        d = self.approved()
        before = d.model_dump(exclude={'folder_id'})
        f2 = library.save_folder(1, '배포')
        moved = library.move(1, [d.id], f2['id'])
        self.assertEqual(db.get_decision(d.id).folder_id, f2['id'])
        library.undo(1, moved['previous'], moved['folder_id'])
        self.assertEqual(db.get_decision(d.id).folder_id, self.folder['id'])
        library.save_folder(1, '데이터베이스', self.folder['id'])
        library.delete_folder(1, self.folder['id'])
        self.assertIsNone(db.get_decision(d.id).folder_id)
        self.assertEqual(db.get_decision(d.id).model_dump(exclude={'folder_id'}), before)

    def test_cross_project_move_and_undo_are_atomic(self):
        d = self.approved()
        p2 = db.create_project('다른 프로젝트', '')
        foreign = library.save_folder(p2.id, 'DB')
        with self.assertRaises(db.ProjectScopeError): library.move(1, [d.id], foreign['id'])
        with self.assertRaises(db.ProjectScopeError): library.move(1, [d.id, 'missing'], None)
        self.assertEqual(db.get_decision(d.id).folder_id, self.folder['id'])
        moved = library.move(1, [d.id], None)
        library.move(1, [d.id], self.folder['id'])
        with self.assertRaises(db.InvalidState): library.undo(1, moved['previous'], None)

    def test_duplicate_or_empty_folder_name_rejected(self):
        with self.assertRaises(db.InvalidState): library.save_folder(1, '   ')
        with self.assertRaises(db.InvalidState): library.save_folder(1, 'DB 운영')

    def test_replacement_keeps_evidence_history_inherits_folder(self):
        old = self.approved()
        new = db.approve_candidate(self.candidate(1000).id, {'supersedes': old.id})[1]
        stored = db.get_decision(old.id)
        self.assertEqual((stored.status, stored.superseded_by), ('superseded', new.id))
        self.assertEqual(stored.evidence, old.evidence)
        self.assertEqual(stored.review_trigger.threshold, 1200)
        self.assertEqual(new.review_trigger.threshold, 1000)
        self.assertEqual(new.folder_id, self.folder['id'])
        self.assertEqual(new.supersedes, old.id)
        self.assertEqual(library.list_folders(1)[0]['decision_count'], 1)
        exported = library.export_markdown(1, self.folder['id'])
        self.assertIn(old.id, exported)
        self.assertIn(new.id, exported)
        self.assertIn('이전 버전', exported)

    def test_explicit_unfiled_override_and_replacement_chain(self):
        old = self.approved()
        new = db.approve_candidate(self.candidate(1000).id, {'supersedes': old.id, 'folder_id': None})[1]
        latest = db.approve_candidate(self.candidate(900).id, {'supersedes': new.id})[1]
        self.assertIsNone(latest.folder_id)
        self.assertIn(old.id, library.export_markdown(1, unfiled=True))

    def test_stale_replacement_is_rejected_without_creating_decision(self):
        old = self.approved()
        db.approve_candidate(self.candidate(1000).id, {'supersedes': old.id})
        candidate = self.candidate(900)
        count = len(db.list_decisions(1))
        with self.assertRaises(db.InvalidState): db.approve_candidate(candidate.id, {'supersedes': old.id})
        self.assertEqual(len(db.list_decisions(1)), count)
        self.assertEqual(db.get_candidate(candidate.id).status, 'pending')

    def test_concurrent_replacement_has_one_winner(self):
        old = self.approved()
        ids = [self.candidate(1000).id, self.candidate(900).id]
        def approve(cid):
            try: return db.approve_candidate(cid, {'supersedes': old.id})[1].id
            except db.InvalidState: return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(approve, ids))
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertIn(db.get_decision(old.id).superseded_by, results)

    def test_batch_approval_rolls_back_on_processed_candidate(self):
        first, second = self.candidate(), self.candidate()
        db.approve_candidate(second.id)
        with self.assertRaises(db.InvalidState): db.approve_candidates(1, [first.id, second.id], None)
        self.assertEqual(db.get_candidate(first.id).status, 'pending')
        result = db.approve_candidates(1, [first.id], self.folder['id'])
        self.assertEqual(result[0][1].folder_id, self.folder['id'])

    def test_invalid_replacement_folder_and_duplicate_batch_leave_candidates_pending(self):
        old = self.approved()
        other = db.create_project('another', '')
        foreign_folder = library.save_folder(other.id, 'foreign')
        candidate = self.candidate(1000)
        with self.assertRaises(db.ProjectScopeError):
            db.approve_candidate(candidate.id, {'supersedes': old.id, 'folder_id': foreign_folder['id']})
        self.assertEqual(db.get_decision(old.id).status, 'active')
        with self.assertRaises(db.InvalidState):
            db.approve_candidates(1, [candidate.id, candidate.id], None)
        self.assertEqual(db.get_candidate(candidate.id).status, 'pending')

    def test_bulk_api_approval_is_explicit_and_rejects_replacement_payload(self):
        from fastapi.testclient import TestClient
        import app
        client = TestClient(app.app)
        c = self.candidate()
        self.assertEqual(client.post('/api/candidates/approve-selected', json={
            'project_id': 1, 'ids': [c.id], 'supersedes': 'some-id'}).status_code, 422)
        self.assertEqual(db.get_candidate(c.id).status, 'pending')
        with patch.object(app, 'sync_after_approve', new=AsyncMock(return_value=KnowledgeSyncStatus(status='failed', message='mock failure'))), patch.object(app.gbrain_sync, 'GBRAIN_SYNC_ENABLED', False):
            response = client.post('/api/candidates/approve-selected', json={
                'project_id': 1, 'ids': [c.id], 'folder_id': self.folder['id']})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()[0]['knowledge_sync']['status'], 'failed')
        self.assertEqual(db.get_candidate(c.id).status, 'approved')

    def test_old_alert_resolved_and_stale_monitor_write_ignored(self):
        old = self.approved()
        event = {'previous_status': 'ACTIVE', 'new_status': 'REVIEW_DUE', 'trigger': old.review_trigger.model_dump()}
        eid = db.record_review_check(1, old.id, 'REVIEW_DUE', 'REVIEW_DUE', None, None, event)
        db.approve_candidate(self.candidate(1000).id, {'supersedes': old.id})
        with db.connect() as conn:
            r = conn.execute('SELECT acknowledged,resolved_at FROM review_events WHERE id=?', (eid,)).fetchone()
            self.assertEqual(r['acknowledged'], 1)
            self.assertTrue(r['resolved_at'])
        self.assertIsNone(db.record_review_check(1, old.id, 'REVIEW_DUE', 'REVIEW_DUE', None, None, event))

    def test_1100_users_emits_review_due_for_new_1000_condition_only(self):
        old = self.approved()
        new = db.approve_candidate(self.candidate(1000).id, {'supersedes': old.id})[1]
        reading = Metric(metric_name='user_count', value=1100, unit='users')
        with patch.object(review_monitor, 'resolve_metrics', new=AsyncMock(return_value=({'user_count': reading}, {}))), patch.object(review_monitor, '_notify_review_due', new=AsyncMock()) as notify:
            asyncio.run(review_monitor.check_project(db.get_project(1)))
            asyncio.run(review_monitor.check_project(db.get_project(1)))
        events = [e for e in db.list_review_events(1) if e.decision_id in [old.id, new.id]]
        self.assertEqual([(e.decision_id, e.new_status) for e in events], [(new.id, 'REVIEW_DUE')])
        self.assertIn(new.id, [call.args[0].id for call in notify.call_args_list])

    def test_retrieved_old_version_never_returns_stale_model_answer(self):
        old = self.approved()
        new = db.approve_candidate(self.candidate(1000).id, {'supersedes': old.id})[1]
        response = AgentChatResponse(answer='1200명 기준입니다', raw_answer='1200명 기준입니다', retrieval=[RetrievedChunk(source_id=f'decision_{old.id}', title='DB', score=1, snippet=old.decision)], tool_calls=[], conversation_id=None, message_id=None, latency_ms=1)
        guarded = library.guard_superseded_answer(response, db.list_decisions(1))
        self.assertEqual(guarded.guard, 'superseded_evidence')
        self.assertIn(new.id, guarded.answer)
        self.assertIn('1000', guarded.answer)
        self.assertEqual(guarded.raw_answer, '')
        current_response = response.model_copy(update={
            'retrieval': [RetrievedChunk(source_id=f'decision_{new.id}', title='DB', score=1,
                snippet=f'Decision ID: {new.id}\nReplaces: {old.id}')], 'answer': '1000명 기준입니다'})
        self.assertIsNone(library.guard_superseded_answer(current_response, db.list_decisions(1)).guard)

    def test_api_folder_and_explicit_approval_options(self):
        from fastapi.testclient import TestClient
        import app
        client = TestClient(app.app)  # no lifespan / scheduler
        c = self.candidate()
        with patch.object(app, 'sync_after_approve', new=AsyncMock(return_value=KnowledgeSyncStatus(status='synced', message='mock'))), patch.object(app.gbrain_sync, 'GBRAIN_SYNC_ENABLED', False):
            response = client.post(f'/api/candidates/{c.id}/approve', json={'folder_id': self.folder['id']})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['decision']['folder_id'], self.folder['id'])
        self.assertEqual(client.get('/api/folders', params={'project_id': 1}).status_code, 200)
        self.assertEqual(client.post('/api/folders', json={'project_id': 1, 'name': ' '}).status_code, 409)
        self.assertEqual(client.get('/api/decision-folders/export', params={'project_id': 1}).headers['content-type'], 'text/markdown; charset=utf-8')

    def test_dify_refresh_updates_retired_document_and_includes_successor(self):
        old = self.approved()
        new = db.approve_candidate(self.candidate(1000).id, {'supersedes': old.id})[1]
        retired = db.get_decision(old.id)
        mock = AsyncMock(side_effect=[{'data': [{'name': f'decision_{old.id}', 'id': 'doc-old'}]}, {'batch': 'batch'}])
        with patch.object(knowledge_sync, '_request', new=mock):
            asyncio.run(knowledge_sync.sync_decision_to_dify(retired, target={'api_base':'http://invalid', 'api_key':'test', 'dataset_id':'test'}, refresh_existing=True))
        self.assertTrue(mock.call_args.args[2].endswith('/documents/doc-old/update-by-text'))
        self.assertIn(new.id, mock.call_args.kwargs['json']['text'])


if __name__ == '__main__':
    unittest.main()
