"""예정된 회의 일정 (Sources 캘린더에서 오늘 이후 날짜에 제목만 등록). 결정·원문과는 별개인 사용자 입력이다.

테이블은 CREATE TABLE IF NOT EXISTS로 만든다 (DB 스키마 버전과 독립, 기존 데이터 변경 없음).
"""

import re
import uuid
from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

import db

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS scheduled_meetings (
    id TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    date TEXT NOT NULL,
    title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 80),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scheduled_meetings_project ON scheduled_meetings(project_id, date);
"""


class ScheduledMeeting(BaseModel):
    id: str
    project_id: int
    date: str  # YYYY-MM-DD
    title: str
    created_at: str


class ScheduledMeetingCreate(BaseModel):
    project_id: int
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    title: str = Field(min_length=1, max_length=80)


def ensure_schema():
    if db.READ_ONLY:
        return
    with db.connect() as conn:
        conn.executescript(SCHEMA)


def _project_id(project_id: int) -> int:
    if db.get_project(project_id) is None:
        raise HTTPException(404, f"Project not found: {project_id}")
    return project_id


def _has_table(conn) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='scheduled_meetings'").fetchone())


@router.get("/api/scheduled-meetings", response_model=list[ScheduledMeeting])
def list_scheduled(project_id: int = Query(...)):
    pid = _project_id(project_id)
    with db.connect() as conn:
        if not _has_table(conn):
            return []
        rows = conn.execute("SELECT * FROM scheduled_meetings WHERE project_id = ? ORDER BY date, created_at", (pid,)).fetchall()
    return [ScheduledMeeting(**dict(r)) for r in rows]


@router.post("/api/scheduled-meetings", response_model=ScheduledMeeting, status_code=201)
def add_scheduled(body: ScheduledMeetingCreate):
    pid = _project_id(body.project_id)
    try:
        day = date.fromisoformat(body.date)
    except ValueError:
        raise HTTPException(422, "날짜 형식이 올바르지 않습니다")
    if day < date.today():
        raise HTTPException(422, "오늘 이후 날짜에만 회의 일정을 추가할 수 있습니다")
    title = re.sub(r"\s+", " ", body.title).strip()
    if not title:
        raise HTTPException(422, "회의 제목을 입력하세요")
    m = ScheduledMeeting(id=f"mtg-{uuid.uuid4().hex[:8]}", project_id=pid, date=day.isoformat(), title=title,
                         created_at=datetime.now().isoformat(timespec="seconds"))
    with db.connect() as conn:
        conn.execute("INSERT INTO scheduled_meetings VALUES (?, ?, ?, ?, ?)", (m.id, m.project_id, m.date, m.title, m.created_at))
    return m


@router.delete("/api/scheduled-meetings/{meeting_id}", status_code=204)
def delete_scheduled(meeting_id: str, project_id: int = Query(...)):
    pid = _project_id(project_id)
    with db.connect() as conn:
        cur = conn.execute("DELETE FROM scheduled_meetings WHERE id = ? AND project_id = ?", (meeting_id, pid))
    if cur.rowcount == 0:
        raise HTTPException(404, f"Scheduled meeting not found: {meeting_id}")
    return Response(status_code=204)
