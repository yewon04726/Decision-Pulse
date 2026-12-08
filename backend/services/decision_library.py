"""User-owned organization. Folder changes never edit Decision content or lifecycle."""
import sqlite3
import uuid
import re

import db
from services.knowledge_sync import decision_to_rag_text


def _folder(conn, project_id, folder_id):
    if folder_id is None:
        return
    row = conn.execute("SELECT * FROM decision_folders WHERE id=? AND project_id=?", (folder_id, project_id)).fetchone()
    if row is None:
        raise db.ProjectScopeError("현재 프로젝트의 폴더가 아닙니다")
    return row


def list_folders(project_id):
    with db.connect() as conn:
        return [dict(r) for r in conn.execute("""SELECT f.*, COUNT(d.id) AS decision_count
            FROM decision_folders f LEFT JOIN decision_folder_members m ON m.folder_id=f.id
            LEFT JOIN decisions d ON d.id=m.decision_id AND d.status='active'
            WHERE f.project_id=? GROUP BY f.id ORDER BY f.created_at,f.id""", (project_id,))]


def save_folder(project_id, name, folder_id=None):
    name = name.strip()
    if not 1 <= len(name) <= 80:
        raise db.InvalidState("폴더 이름은 1~80자로 입력하세요")
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if folder_id:
                _folder(conn, project_id, folder_id)
                conn.execute("UPDATE decision_folders SET name=? WHERE id=?", (name, folder_id))
            else:
                folder_id = f"folder-{uuid.uuid4().hex}"
                conn.execute("INSERT INTO decision_folders VALUES (?,?,?,?)", (folder_id, project_id, name, db._now()))
        except sqlite3.IntegrityError as exc:
            raise db.InvalidState("같은 이름의 폴더가 있습니다") from exc
    return next(f for f in list_folders(project_id) if f['id'] == folder_id)


def delete_folder(project_id, folder_id):
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _folder(conn, project_id, folder_id)
        conn.execute("DELETE FROM decision_folders WHERE id=?", (folder_id,))
    return {"deleted": folder_id}


def move(project_id, ids, folder_id):
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _folder(conn, project_id, folder_id)
        previous = {}
        for did in dict.fromkeys(ids):
            row = conn.execute("SELECT d.project_id,m.folder_id FROM decisions d LEFT JOIN decision_folder_members m ON m.decision_id=d.id WHERE d.id=?", (did,)).fetchone()
            if row is None or row['project_id'] != project_id:
                raise db.ProjectScopeError("현재 프로젝트의 결정만 이동할 수 있습니다")
            previous[did] = row['folder_id']
            _set_folder(conn, did, folder_id)
    return {"previous": previous, "folder_id": folder_id}


def _set_folder(conn, did, folder_id):
    conn.execute("DELETE FROM decision_folder_members WHERE decision_id=?", (did,))
    if folder_id:
        conn.execute("INSERT INTO decision_folder_members VALUES (?,?)", (did, folder_id))


def undo(project_id, previous, expected_folder_id):
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for did, folder_id in previous.items():
            _folder(conn, project_id, folder_id)
            row = conn.execute("SELECT d.project_id,m.folder_id FROM decisions d LEFT JOIN decision_folder_members m ON m.decision_id=d.id WHERE d.id=?", (did,)).fetchone()
            if row is None or row['project_id'] != project_id:
                raise db.ProjectScopeError("현재 프로젝트의 결정만 되돌릴 수 있습니다")
            if row['folder_id'] != expected_folder_id:
                raise db.InvalidState("이후에 이동된 결정이 있어 되돌리지 않았습니다. 목록을 확인하세요")
            _set_folder(conn, did, folder_id)
    return {"restored": list(previous)}


def export_markdown(project_id, folder_id=None, unfiled=False):
    with db.connect() as conn:
        folder = _folder(conn, project_id, folder_id)
    title = folder['name'] if folder else ('미분류' if unfiled else '전체 결정')
    decisions = db.list_decisions(project_id)
    selected = [d for d in decisions if d.status == 'active' and
                (d.folder_id == folder_id if folder_id else not unfiled or d.folder_id is None)]
    sources = {s.id: s for s in db.list_sources(project_id)}
    by_id = {d.id: d for d in decisions}
    sections = [f"# {title}", "현재 결정과 변경 이력입니다. 각 항목에 사람 승인 여부를 표시합니다. 원본은 Decision Pulse에 보관됩니다."]
    for d in selected:
        sections += [f"## {d.title}", decision_to_rag_text(d, sources)]
        seen = {d.id}
        old_id = d.supersedes
        while old_id and old_id not in seen and old_id in by_id:
            seen.add(old_id)
            old = by_id[old_id]
            sections += [f"### 이전 버전: {old.title} ({old.id})", decision_to_rag_text(old, sources)]
            old_id = old.supersedes
    return '\n\n'.join(sections) + '\n'


def guard_superseded_answer(result, decisions):
    """Never present an answer grounded in a retired revision as the current policy.

    Knowledge indexing is asynchronous. SQLite remains authoritative even if a
    downstream sync fails; this check runs after retrieval and reads fresh rows.
    """
    by_id = {d.id: d for d in decisions}
    # A current document may mention its predecessor in "Replaces". That is not
    # the same thing as retrieving the predecessor as the supporting document.
    retired = [d for d in decisions if d.superseded_by and any(
        r.source_id in (d.id, f'decision_{d.id}') or r.title in (d.id, f'decision_{d.id}') or
        re.search(r'Decision ID:\s*' + re.escape(d.id) + r'(?![A-Za-z0-9-])', r.snippet)
        for r in result.retrieval)]
    if not retired:
        return result
    lines = ["검색 근거에 대체된 과거 결정이 포함되어 있어 AI 답변을 보류했습니다. 현재 승인된 기준을 확인하세요."]
    seen = set()
    for old in retired:
        current = old
        chain = set()
        while current.superseded_by in by_id and current.id not in chain:
            chain.add(current.id)
            current = by_id[current.superseded_by]
        if current.id not in seen and current.status == 'active':
            from services.review_trigger import format_review_trigger_v2
            lines.append(f"- {current.id} · {current.title}: {current.decision}\n  재검토 조건: {format_review_trigger_v2(current.review_trigger)}")
            seen.add(current.id)
    return result.model_copy(update={"answer": '\n'.join(lines), "raw_answer": "", "guard": "superseded_evidence"})
