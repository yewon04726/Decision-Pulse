"""GitHub 저장소 연결 API (app.py에 include_router로 연결). 설명은 services/github_metrics.py 참고."""

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

import db
from schemas import Metric
from services import github_metrics as gh

router = APIRouter()


class GitHubConnectRequest(BaseModel):
    repo: str  # owner/repo 또는 github.com 링크


class GitHubConnection(BaseModel):
    token: bool  # .env에 GITHUB_TOKEN이 있는지 (값은 노출하지 않음)
    link: gh.GitHubRepoLink | None = None
    metrics: list[Metric] = []
    error: str | None = None


def _project_id(project_id: int) -> int:
    if db.get_project(project_id) is None:
        raise HTTPException(404, f"Project not found: {project_id}")
    return project_id


@router.get("/api/projects/{project_id}/github", response_model=GitHubConnection)
async def github_connection(project_id: int):
    link = gh.get_link(_project_id(project_id))
    if link is None:
        return GitHubConnection(token=gh.has_token())
    try:
        found = await gh.read_metrics(link.repo)
        empty = None if found else f"최근 {gh.WINDOW_DAYS}일 동안 끝난 CI 실행이 없습니다."
        return GitHubConnection(token=gh.has_token(), link=link, metrics=list(found.values()), error=empty)
    except gh.GitHubError as e:
        return GitHubConnection(token=gh.has_token(), link=link, error=str(e))


@router.put("/api/projects/{project_id}/github", response_model=GitHubConnection)
async def github_connect(project_id: int, body: GitHubConnectRequest):
    _project_id(project_id)
    repo = gh.parse_repo(body.repo)
    if repo is None:
        raise HTTPException(422, "owner/repo 형식이나 github.com 저장소 링크를 입력하세요.")
    try:
        info = await gh.check_repo(repo)
    except gh.GitHubError as e:
        raise HTTPException(e.status, str(e))
    gh.set_link(project_id, info["repo"])
    return await github_connection(project_id)


@router.delete("/api/projects/{project_id}/github", status_code=204)
def github_disconnect(project_id: int):
    gh.delete_link(_project_id(project_id))
    return Response(status_code=204)
