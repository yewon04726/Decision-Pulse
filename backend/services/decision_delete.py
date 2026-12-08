"""승인된 Decision 삭제 (되돌릴 수 없음).

SQLite에서 Decision과 거기에 딸린 기록을 한 트랜잭션으로 지운다:
  근거 연결(decision_sources), 폴더 소속, 재검토 상태/알림(review_events), Review Memo, Deep Review run/artifact,
  Knowledge 동기화 기록, 그리고 이 Decision을 만든 승인 후보(candidates).
  후보까지 지우므로 같은 원문을 다시 추출하면 후보가 다시 나온다. 원문(Source)은 지우지 않는다.

삭제하지 않는 경우 (409):
  - 버전 이력이 있는 Decision (다른 결정을 대체했거나 다른 결정으로 대체됨) → 이력 사슬이 끊기므로
  - Review Memo 작성 중 / Deep Review 진행 중

지식 저장소 사본은 SQLite 삭제가 끝난 뒤 따로 정리한다 (실패해도 삭제는 유지, 결과만 돌려준다):
  - gbrain: Markdown 파일을 지우고 source sync (sync가 삭제를 반영)
  - Dify Knowledge: 이름이 정확히 decision_<ID>인 문서만 지운다
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

import db
from config import DIFY_KNOWLEDGE_TIMEOUT, KNOWLEDGE_TARGETS
from services import gbrain_sync, knowledge_sync

log = logging.getLogger(__name__)

_ACTIVE_RUN = ("PENDING", "RESEARCHING", "ANALYZING", "CRITIQUING", "REVISING")


class DecisionDeleteError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class DeleteResult:
    decision_id: str
    removed: dict[str, int]
    knowledge: dict[str, str]


def delete_from_db(project_id: int, decision_id: str) -> dict[str, int]:
    """SQLite 삭제. 반환: 표별로 지운 행 수"""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT project_id, superseded_by FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        if row is None or row["project_id"] != project_id:
            raise DecisionDeleteError(404, f"결정을 찾을 수 없습니다: {decision_id}")
        newer = row["superseded_by"]
        older = conn.execute("SELECT id FROM decisions WHERE superseded_by = ?", (decision_id,)).fetchone()
        if newer or older:
            other = newer or older["id"]
            raise DecisionDeleteError(409, f"버전 이력이 있는 결정은 삭제할 수 없습니다 ({other}와 연결됨).")
        if conn.execute(
            "SELECT 1 FROM decision_review_memos WHERE decision_id = ? AND status = 'generating'", (decision_id,)
        ).fetchone():
            raise DecisionDeleteError(409, "Review Memo를 작성하는 중입니다. 끝난 뒤 다시 시도하세요.")
        marks = ",".join("?" * len(_ACTIVE_RUN))
        if conn.execute(
            f"SELECT 1 FROM deep_review_runs WHERE decision_id = ? AND status IN ({marks})", (decision_id, *_ACTIVE_RUN)
        ).fetchone():
            raise DecisionDeleteError(409, "Deep Review가 진행 중입니다. 끝난 뒤 다시 시도하세요.")

        removed: dict[str, int] = {}

        def run(label: str, sql: str) -> None:
            n = conn.execute(sql, (decision_id,)).rowcount
            if n:
                removed[label] = removed.get(label, 0) + n

        run("deep_review_artifacts", "DELETE FROM deep_review_artifacts WHERE run_id IN (SELECT id FROM deep_review_runs WHERE decision_id = ?)")
        run("deep_review_runs", "DELETE FROM deep_review_runs WHERE decision_id = ?")
        run("review_memos", "DELETE FROM decision_review_memos WHERE decision_id = ?")
        run("review_events", "DELETE FROM review_events WHERE decision_id = ?")
        run("review_state", "DELETE FROM decision_review_state WHERE decision_id = ?")
        run("knowledge_sync", "DELETE FROM decision_knowledge_sync WHERE decision_id = ?")
        run("folder", "DELETE FROM decision_folder_members WHERE decision_id = ?")
        run("sources", "DELETE FROM decision_sources WHERE decision_id = ?")
        run("candidates", "DELETE FROM candidates WHERE decision_id = ?")
        run("decision", "DELETE FROM decisions WHERE id = ?")
    log.info("decision %s deleted: %s", decision_id, removed)
    return removed


async def _delete_gbrain(decision_id: str) -> str:
    if not gbrain_sync.GBRAIN_SYNC_ENABLED:
        return "disabled"
    path = gbrain_sync.GBRAIN_DECISIONS_DIR / gbrain_sync.markdown_filename(decision_id)
    if not path.exists():
        return "none"
    try:
        path.unlink()
        async with gbrain_sync._LOCK:
            await gbrain_sync._gbrain_source_sync()
    except Exception as e:  # noqa: BLE001
        log.warning("gbrain 삭제 반영 실패 %s: %s", decision_id, e)
        return f"failed: {str(e)[:200]}"
    return "deleted"


async def _delete_dify(decision_id: str, agent_source: str | None) -> str:
    target = KNOWLEDGE_TARGETS.get(agent_source) if agent_source else None
    if target is None:
        return "not_connected"
    name = f"decision_{decision_id}"
    try:
        base, api_key, dataset_id = knowledge_sync._settings(target)
        url = f"{base}/datasets/{dataset_id}"
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {api_key}"}, timeout=DIFY_KNOWLEDGE_TIMEOUT) as client:
            found = await knowledge_sync._request(client, "GET", f"{url}/documents", "문서 조회", params={"keyword": name, "limit": 100})
            docs = [d for d in found.get("data") or [] if d.get("name") == name]
            for doc in docs:
                res = await client.delete(f"{url}/documents/{doc['id']}")
                knowledge_sync._raise_for_status(res, "문서 삭제")
    except Exception as e:  # noqa: BLE001
        msg = knowledge_sync._safe_message(str(e), target)
        log.warning("Dify 문서 삭제 실패 %s: %s", decision_id, msg)
        return f"failed: {msg}"
    return "deleted" if docs else "none"


async def delete_decision(project_id: int, decision_id: str) -> DeleteResult:
    project = db.get_project(project_id)
    if project is None:
        raise DecisionDeleteError(404, f"Project not found: {project_id}")
    removed = delete_from_db(project_id, decision_id)
    knowledge = {
        "gbrain": await _delete_gbrain(decision_id),
        "dify": await _delete_dify(decision_id, getattr(project, "agent_source", None)),
    }
    return DeleteResult(decision_id, removed, knowledge)
