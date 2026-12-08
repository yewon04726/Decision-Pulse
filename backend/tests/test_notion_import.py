"""노션 가져오기. 임시 DB만 쓰고, 노션 API와 LLM 추출은 가짜로 바꾼다 (네트워크 호출 없음).

실행 (backend 폴더에서): .venv/bin/python -m unittest tests.test_notion_import -v
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
from services import notion_import as ni  # noqa: E402

PID = 1
PAGE_ID = "1c2a3b4c-5d6e-7f80-9a1b-2c3d4e5f6a7b"
URL = "https://www.notion.so/team/0410-1c2a3b4c5d6e7f809a1b2c3d4e5f6a7b?pvs=4"


def rt(text):
    return [{"plain_text": text}]


def fake_notion(edited="2026-12-06T01:00:00.000Z"):
    pages = {PAGE_ID: {"object": "page", "id": PAGE_ID, "url": URL, "last_edited_time": edited,
                       "properties": {"이름": {"type": "title", "title": rt("검색 인프라 회의")}}}}
    children = {
        PAGE_ID: [
            {"id": "b1", "type": "heading_2", "heading_2": {"rich_text": rt("결정")}, "has_children": False},
            {"id": "b2", "type": "bulleted_list_item", "bulleted_list_item": {"rich_text": rt("검색은 오픈서치로 옮긴다")}, "has_children": True},
            {"id": "b3", "type": "to_do", "to_do": {"rich_text": rt("색인 스크립트 작성"), "checked": True}, "has_children": False},
            {"id": "b4", "type": "transcription", "transcription": {}, "has_children": False},
            {"id": "b5", "type": "table", "table": {}, "has_children": True},
        ],
        "b2": [{"id": "c1", "type": "paragraph", "paragraph": {"rich_text": rt("p95가 800ms를 넘으면 다시 본다")}, "has_children": False}],
        "b5": [{"id": "r1", "type": "table_row", "table_row": {"cells": [rt("항목"), rt("값")]}, "has_children": False}],
    }

    async def call(client, method, path, **kw):
        if path.startswith("/pages/"):
            pid = path.split("/")[2]
            if pid not in pages:
                raise ni.NotionError("페이지를 찾을 수 없습니다", 404)
            return pages[pid]
        if path.startswith("/blocks/"):
            return {"results": children.get(path.split("/")[2], []), "has_more": False}
        if path == "/search":
            return {"results": list(pages.values())}
        raise AssertionError(path)

    return call


async def fake_extract(content, metrics, provider="local", stats=None):
    return ([{"topic": "search", "title": "오픈서치 이전", "decision": "검색은 오픈서치로 옮긴다", "rationale": "",
              "assumptions": [], "review_trigger": None, "evidence": "검색은 오픈서치로 옮긴다", "evidence_in_source": True}], [])


class ParseTest(unittest.TestCase):
    def test_parse_page_id(self):
        self.assertEqual(ni.parse_page_id(URL), PAGE_ID)
        self.assertEqual(ni.parse_page_id(PAGE_ID), PAGE_ID)
        self.assertEqual(ni.parse_page_id(PAGE_ID.replace("-", "")), PAGE_ID)
        with self.assertRaises(ni.NotionError):
            ni.parse_page_id("https://www.notion.so/no-id-here")


class ImportTest(unittest.TestCase):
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
        cls.client = TestClient(app_module.app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        for p in cls._bg:
            p.stop()
        db.DB_PATH = cls._orig
        cls._tmp.cleanup()

    def _patches(self, edited="2026-12-06T01:00:00.000Z"):
        return [mock.patch.object(ni.config, "NOTION_TOKEN", "test-token"),
                mock.patch.object(ni, "_call", fake_notion(edited)),
                mock.patch.object(self.app, "EXTRACTION_MODE", "local"),
                mock.patch.object(self.app.extraction, "extract", fake_extract)]

    def _import(self, edited="2026-12-06T01:00:00.000Z", **extra):
        ps = self._patches(edited)
        for p in ps:
            p.start()
        try:
            return self.client.post("/api/notion/import", json={"project_id": PID, "page": URL, **extra})
        finally:
            for p in ps:
                p.stop()

    def test_not_configured(self):
        with mock.patch.object(ni.config, "NOTION_TOKEN", ""):
            r = self.client.post("/api/notion/import", json={"project_id": PID, "page": URL})
            status = self.client.get("/api/notion/status").json()
        self.assertEqual(r.status_code, 503)
        self.assertEqual(status, {"configured": False})

    def test_import_dedupe_and_update(self):
        r = self._import()
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["status"], "imported")
        self.assertEqual(body["source"]["title"], "검색 인프라 회의")
        content = body["source"]["content"]
        self.assertIn("## 결정", content)
        self.assertIn("- 검색은 오픈서치로 옮긴다", content)
        self.assertIn("  p95가 800ms를 넘으면 다시 본다", content)  # 하위 블록은 들여쓰기
        self.assertIn("- [x] 색인 스크립트 작성", content)
        self.assertIn("항목 | 값", content)
        self.assertEqual(body["skipped_blocks"], 1)  # transcription (API 미지원)
        self.assertTrue(any("건너뛰었습니다" in w for w in body["warnings"]))
        self.assertEqual(len(body["candidates"]), 1)
        self.assertEqual(body["candidates"][0]["status"], "pending")  # 자동 승인 없음
        first_source = body["source"]["id"]

        links = self.client.get(f"/api/source-links?project_id={PID}").json()
        self.assertEqual(links[first_source]["url"], URL)

        # 같은 수정 시각 → 다시 추출하지 않는다
        again = self._import().json()
        self.assertEqual(again["status"], "unchanged")
        self.assertEqual(again["source"]["id"], first_source)
        self.assertEqual(again["candidates"], [])

        # 노션에서 수정됨 → 새 Source, 이전 Source를 알려준다
        upd = self._import(edited="2026-12-07T09:00:00.000Z").json()
        self.assertEqual(upd["status"], "updated")
        self.assertEqual(upd["previous_source_id"], first_source)
        self.assertNotEqual(upd["source"]["id"], first_source)

    def test_page_not_shared(self):
        ps = self._patches()
        for p in ps:
            p.start()
        try:
            r = self.client.post("/api/notion/import", json={"project_id": PID, "page": "0" * 32})
        finally:
            for p in ps:
                p.stop()
        self.assertEqual(r.status_code, 404)

    def test_search(self):
        ps = self._patches()
        for p in ps:
            p.start()
        try:
            pages = self.client.get("/api/notion/pages").json()
        finally:
            for p in ps:
                p.stop()
        self.assertEqual([(p["id"], p["title"]) for p in pages], [(PAGE_ID, "검색 인프라 회의")])


if __name__ == "__main__":
    unittest.main()
