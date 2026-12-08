"""프로젝트 이름·설명 수정. 화면에 보이는 이름만 바꾸고 slug(내부 식별자)는 그대로 둔다
(노션·Dify·gbrain 연결과 기존 데이터에 영향 없음)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import db
from schemas import Project

router = APIRouter()


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=500)


@router.patch("/api/projects/{project_id}", response_model=Project)
def update_project(project_id: int, body: ProjectUpdate):
    if db.get_project(project_id) is None:
        raise HTTPException(404, f"Project not found: {project_id}")
    sets, args = [], []
    if body.name is not None:
        name = " ".join(body.name.split())
        if not name:
            raise HTTPException(422, "프로젝트 이름을 입력하세요")
        sets.append("name = ?")
        args.append(name)
    if body.description is not None:
        sets.append("description = ?")
        args.append(body.description.strip())
    if sets:
        with db.connect() as conn:
            conn.execute(f"UPDATE projects SET {', '.join(sets)} WHERE id = ?", (*args, project_id))
    return db.get_project(project_id)
