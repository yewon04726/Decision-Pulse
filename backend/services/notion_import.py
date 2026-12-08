"""노션 페이지 → Source 가져오기 (내부 통합 토큰 방식).

설정 (backend/.env):
  NOTION_TOKEN=ntn_...           노션 내부 통합(internal integration) 토큰. 회의록 페이지를 이 통합에 공유해야 읽힌다.
  NOTION_VERSION=2022-06-28      (선택) Notion-Version 헤더

흐름: 링크 → 페이지 ID → 블록을 텍스트로 변환 → 기존 추출(/api/extract와 같은 과정) → Candidate (사람 승인 대기)
- 출처: source_links 테이블에 (source_id, 노션 page id, url, 마지막 수정 시각) 저장.
- 중복 방지: 같은 프로젝트에서 같은 페이지·같은 수정 시각이면 다시 추출하지 않는다.
  수정된 페이지는 새 Source로 가져오고(이전 Source id를 돌려줌), 승인된 결정은 바꾸지 않는다.
- 노션 AI 회의록(녹음 전사) 등 API가 지원하지 않는 블록은 건너뛰고 개수만 알린다.
"""

from __future__ import annotations

import re
from datetime import datetime

import httpx
from pydantic import BaseModel

import config
import db

API = "https://api.notion.com/v1"
MAX_BLOCKS = 3000
MAX_DEPTH = 6

LINKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS source_links (
    source_id TEXT PRIMARY KEY REFERENCES sources(id),
    project_id INTEGER NOT NULL REFERENCES projects(id),
    provider TEXT NOT NULL CHECK(provider IN ('notion')),
    external_id TEXT NOT NULL,
    url TEXT NOT NULL,
    external_edited_at TEXT,
    imported_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_source_links_external ON source_links(project_id, provider, external_id);
"""


class NotionError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class NotionPageInfo(BaseModel):
    id: str
    title: str
    url: str
    last_edited_time: str | None = None


class NotionPage(NotionPageInfo):
    text: str
    skipped_blocks: int = 0
    truncated: bool = False


class SourceLink(BaseModel):
    source_id: str
    provider: str
    external_id: str
    url: str
    external_edited_at: str | None
    imported_at: str


# ---------------------------------------------------------------- 저장


def ensure_schema():
    if db.READ_ONLY:
        return
    with db.connect() as conn:
        conn.executescript(LINKS_SCHEMA)


def _has_table(conn) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_links'").fetchone())


def list_links(project_id: int) -> dict[str, SourceLink]:
    with db.connect() as conn:
        if not _has_table(conn):
            return {}
        rows = conn.execute("SELECT * FROM source_links WHERE project_id = ?", (project_id,)).fetchall()
    return {r["source_id"]: SourceLink(**{k: r[k] for k in SourceLink.model_fields}) for r in rows}


def latest_link(project_id: int, page_id: str) -> SourceLink | None:
    with db.connect() as conn:
        if not _has_table(conn):
            return None
        r = conn.execute(
            """SELECT l.* FROM source_links l JOIN sources s ON s.id = l.source_id
               WHERE l.project_id = ? AND l.provider = 'notion' AND l.external_id = ?
               ORDER BY l.imported_at DESC, l.rowid DESC LIMIT 1""",
            (project_id, page_id),
        ).fetchone()
    return SourceLink(**{k: r[k] for k in SourceLink.model_fields}) if r else None


def record_link(project_id: int, source_id: str, page: NotionPageInfo):
    with db.connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO source_links VALUES (?, ?, 'notion', ?, ?, ?, ?)",
            (source_id, project_id, page.id, page.url, page.last_edited_time,
             datetime.now().isoformat(timespec="seconds")),
        )


# ---------------------------------------------------------------- 노션 API


def configured() -> bool:
    return bool(config.NOTION_TOKEN)


def parse_page_id(value: str) -> str:
    """노션 링크 또는 ID → 하이픈 있는 page ID. 링크 끝(쿼리 앞)의 32자리 16진수를 쓴다."""
    v = value.strip()
    path = re.split(r"[?#]", v)[0]
    m = re.findall(r"[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}", path)
    if not m:
        raise NotionError("노션 페이지 링크나 ID를 찾을 수 없습니다", 422)
    h = m[-1].replace("-", "").lower()
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def _headers():
    if not configured():
        raise NotionError("노션이 연결되지 않았습니다. backend/.env에 NOTION_TOKEN을 넣고 backend를 재시작하세요.", 503)
    return {"Authorization": f"Bearer {config.NOTION_TOKEN}", "Notion-Version": config.NOTION_VERSION,
            "Content-Type": "application/json"}


async def _call(client: httpx.AsyncClient, method: str, path: str, **kw) -> dict:
    try:
        res = await client.request(method, f"{API}{path}", headers=_headers(), **kw)
    except httpx.TransportError as e:
        raise NotionError(f"노션에 연결할 수 없습니다: {type(e).__name__}") from e
    if res.status_code == 404:
        raise NotionError("페이지를 찾을 수 없습니다. 링크를 확인하고, 노션에서 그 페이지를 이 통합(연결)에 공유했는지 확인하세요.", 404)
    if res.status_code in (401, 403):
        raise NotionError("노션 토큰이 유효하지 않거나 이 페이지에 접근 권한이 없습니다.", 403)
    if res.status_code == 429:
        raise NotionError("노션 요청 한도를 넘었습니다. 잠시 후 다시 시도하세요.", 429)
    if res.status_code != 200:
        raise NotionError(f"노션 API 오류 HTTP {res.status_code}")
    return res.json()


def _plain(rich: list | None) -> str:
    return "".join(r.get("plain_text", "") for r in rich or [])


def _title_of(page: dict) -> str:
    for prop in (page.get("properties") or {}).values():
        if prop.get("type") == "title":
            return _plain(prop.get("title")).strip()
    return ""


def _info(page: dict) -> NotionPageInfo:
    return NotionPageInfo(id=page["id"], title=_title_of(page) or "제목 없는 노션 페이지", url=page.get("url") or "",
                          last_edited_time=page.get("last_edited_time"))


TEXT_PREFIX = {
    "paragraph": "", "heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "bulleted_list_item": "- ",
    "numbered_list_item": "1. ", "quote": "> ", "callout": "", "toggle": "", "code": "",
}
SILENT = {"divider", "table_of_contents", "breadcrumb", "column_list", "column", "synced_block", "image", "file",
          "pdf", "video", "audio", "embed", "bookmark", "link_preview", "equation"}


def _block_line(b: dict) -> str | None:
    """블록 한 개 → 텍스트 한 줄. None = 지원하지 않는 블록"""
    t = b.get("type")
    data = b.get(t) or {}
    if t in TEXT_PREFIX:
        return TEXT_PREFIX[t] + _plain(data.get("rich_text"))
    if t == "to_do":
        return ("- [x] " if data.get("checked") else "- [ ] ") + _plain(data.get("rich_text"))
    if t == "table_row":
        return " | ".join(_plain(c) for c in data.get("cells", []))
    if t == "child_page":
        return f"(하위 페이지: {data.get('title', '')})"
    if t == "child_database":
        return f"(하위 데이터베이스: {data.get('title', '')})"
    if t in SILENT or t == "table":
        return ""
    return None


async def fetch_page(page_ref: str) -> NotionPage:
    page_id = parse_page_id(page_ref)
    lines: list[str] = []
    state = {"blocks": 0, "skipped": 0, "truncated": False}
    async with httpx.AsyncClient(timeout=30) as client:
        info = _info(await _call(client, "GET", f"/pages/{page_id}"))

        async def walk(block_id: str, depth: int):
            cursor = None
            while True:
                params = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
                data = await _call(client, "GET", f"/blocks/{block_id}/children", params=params)
                for b in data.get("results", []):
                    state["blocks"] += 1
                    if state["blocks"] > MAX_BLOCKS:
                        state["truncated"] = True
                        return
                    line = _block_line(b)
                    if line is None:
                        state["skipped"] += 1
                    elif line.strip():
                        lines.append(("  " * depth) + line)
                    # 하위 페이지 내용은 따로 가져온다 (여기서는 제목만)
                    if b.get("has_children") and b.get("type") not in ("child_page", "child_database") and depth < MAX_DEPTH:
                        await walk(b["id"], depth + 1)
                if not data.get("has_more"):
                    return
                cursor = data.get("next_cursor")

        await walk(page_id, 0)
    return NotionPage(**info.model_dump(), text="\n".join(lines).strip(), skipped_blocks=state["skipped"],
                      truncated=state["truncated"])


async def search_pages(query: str = "") -> list[NotionPageInfo]:
    """이 통합에 공유된 페이지 (최근 수정순, 최대 20개)"""
    body = {"page_size": 20, "filter": {"property": "object", "value": "page"},
            "sort": {"direction": "descending", "timestamp": "last_edited_time"}}
    if query.strip():
        body["query"] = query.strip()
    async with httpx.AsyncClient(timeout=30) as client:
        data = await _call(client, "POST", "/search", json=body)
    return [_info(p) for p in data.get("results", []) if p.get("object") == "page"]
