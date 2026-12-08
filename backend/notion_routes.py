"""노션 회의록 가져오기 API (app.py에 include_router로 연결). 설명은 services/notion_import.py 참고."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

import db
from schemas import Candidate, ExtractRequest, Source
from services import notion_import

router = APIRouter()


class NotionImportRequest(BaseModel):
    project_id: int
    page: str  # 노션 페이지 링크 또는 ID
    force: bool = False  # 같은 버전이어도 다시 추출


class NotionImportResponse(BaseModel):
    status: Literal["imported", "updated", "unchanged"]
    page: notion_import.NotionPageInfo
    source: Source
    candidates: list[Candidate] = []
    warnings: list[str] = []
    previous_source_id: str | None = None  # 이전 버전을 가져온 Source (updated일 때)
    skipped_blocks: int = 0


def _project_id(project_id: int) -> int:
    if db.get_project(project_id) is None:
        raise HTTPException(404, f"Project not found: {project_id}")
    return project_id


@router.get("/api/notion/status")
def notion_status():
    return {"configured": notion_import.configured()}


@router.get("/api/notion/pages", response_model=list[notion_import.NotionPageInfo])
async def notion_pages(q: str = ""):
    """이 통합에 공유된 노션 페이지 목록 (최근 수정순)"""
    try:
        return await notion_import.search_pages(q)
    except notion_import.NotionError as e:
        raise HTTPException(e.status, str(e))


@router.get("/api/source-links", response_model=dict[str, notion_import.SourceLink])
def source_links(project_id: int = Query(...)):
    """외부에서 가져온 Source의 원본 링크 (source_id → 링크)"""
    return notion_import.list_links(_project_id(project_id))


@router.post("/api/notion/import", response_model=NotionImportResponse)
async def notion_import_page(body: NotionImportRequest):
    """노션 페이지 → Source + Candidate. 같은 페이지·같은 수정 시각이면 다시 추출하지 않는다.
    수정된 페이지는 새 Source로 추출하고, 승인된 결정은 바꾸지 않는다 (사람이 Review에서 판단)."""
    from app import extract_decisions  # 순환 import 방지: 기존 추출 과정을 그대로 쓴다

    pid = _project_id(body.project_id)
    try:
        page = await notion_import.fetch_page(body.page)
    except notion_import.NotionError as e:
        raise HTTPException(e.status, str(e))
    prev = notion_import.latest_link(pid, page.id)
    if prev and prev.external_edited_at == page.last_edited_time and not body.force:
        return NotionImportResponse(status="unchanged", page=page, source=db.get_source(prev.source_id),
                                    skipped_blocks=page.skipped_blocks)
    if not page.text.strip():
        raise HTTPException(422, "가져올 텍스트가 없습니다 (노션 AI 회의록처럼 API가 읽지 못하는 블록만 있을 수 있습니다)")
    result = await extract_decisions(ExtractRequest(project_id=pid, title=page.title, type="meeting", content=page.text))
    notion_import.record_link(pid, result.source.id, page)
    warnings = list(result.warnings)
    if page.skipped_blocks:
        warnings.append(f"노션 블록 {page.skipped_blocks}개는 API가 지원하지 않아 건너뛰었습니다 (예: AI 회의록 전사)")
    if page.truncated:
        warnings.append(f"블록이 {notion_import.MAX_BLOCKS}개를 넘어 앞부분만 가져왔습니다")
    return NotionImportResponse(status="updated" if prev else "imported", page=page, source=result.source,
                                candidates=result.candidates, warnings=warnings,
                                previous_source_id=prev.source_id if prev else None,
                                skipped_blocks=page.skipped_blocks)
