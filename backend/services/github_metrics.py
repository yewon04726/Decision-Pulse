"""GitHub Actions data source adapter — 프로젝트에 연결한 저장소의 최근 7일 CI 실행 / 실패 횟수.

- 프로젝트마다 저장소 하나(owner/repo)를 project_github_repos 테이블에 둔다 (CREATE TABLE IF NOT EXISTS, DB 스키마 버전과 독립).
- 저장소가 없으면 not_connected (다른 프로젝트 값을 빌려오지 않는다).
- GITHUB_TOKEN(.env)은 선택이다. 공개 저장소는 토큰 없이도 읽지만 시간당 60회 제한이 있어 결과를 CACHE_SECONDS 동안 재사용한다.
- 읽기만 한다 (GET /repos/{repo}, GET /repos/{repo}/actions/runs).
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

import httpx
from pydantic import BaseModel

import config
import db
from schemas import Metric, Project
from services.metrics import MetricError

API = "https://api.github.com"
CACHE_SECONDS = 300
WINDOW_DAYS = 7
REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")

# 이 adapter가 읽는 지표 (metric_registry의 resolver="github_actions")
METRICS = {
    "ci_run_count": ("회", None),  # 최근 7일 workflow run 수
    "ci_failure_count": ("회", "failure"),  # 최근 7일 실패(conclusion=failure) run 수
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS project_github_repos (
    project_id INTEGER PRIMARY KEY REFERENCES projects(id),
    repo TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class GitHubRepoLink(BaseModel):
    project_id: int
    repo: str
    url: str
    updated_at: str


class GitHubError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def ensure_schema():
    if db.READ_ONLY:
        return
    with db.connect() as conn:
        conn.executescript(SCHEMA)


def _has_table(conn) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_github_repos'").fetchone())


def get_link(project_id: int) -> GitHubRepoLink | None:
    with db.connect() as conn:
        if not _has_table(conn):
            return None
        r = conn.execute("SELECT * FROM project_github_repos WHERE project_id = ?", (project_id,)).fetchone()
    if not r:
        return None
    return GitHubRepoLink(project_id=r["project_id"], repo=r["repo"], url=f"https://github.com/{r['repo']}", updated_at=r["updated_at"])


def set_link(project_id: int, repo: str) -> GitHubRepoLink:
    with db.connect() as conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT OR REPLACE INTO project_github_repos VALUES (?, ?, ?)",
            (project_id, repo, datetime.now().isoformat(timespec="seconds")),
        )
    _cache.clear()
    return get_link(project_id)  # type: ignore[return-value]


def delete_link(project_id: int):
    with db.connect() as conn:
        if _has_table(conn):
            conn.execute("DELETE FROM project_github_repos WHERE project_id = ?", (project_id,))
    _cache.clear()


def parse_repo(text: str) -> str | None:
    """'owner/repo' 또는 github.com 링크 → 'owner/repo'"""
    t = (text or "").strip()
    m = re.match(r"^(?:https?://)?(?:www\.)?github\.com/([^/\s]+/[^/\s#?]+)", t)
    if m:
        t = m.group(1)
    t = t.removesuffix(".git").strip("/")
    return t if REPO_RE.match(t) else None


def has_token() -> bool:
    return bool(config.GITHUB_TOKEN)


def _headers() -> dict[str, str]:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "decision-pulse"}
    if config.GITHUB_TOKEN:
        h["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"
    return h


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=API, headers=_headers(), timeout=15)


async def _get(client: httpx.AsyncClient, path: str, params: dict | None = None) -> dict:
    try:
        res = await client.get(path, params=params)
    except httpx.TransportError as e:
        raise GitHubError(503, f"GitHub에 연결할 수 없습니다 ({type(e).__name__})") from e
    if res.status_code == 404:
        raise GitHubError(404, "저장소를 찾을 수 없습니다. 이름을 확인하거나, 비공개 저장소면 GITHUB_TOKEN 권한을 확인하세요.")
    if res.status_code in (401, 403):
        limited = res.headers.get("x-ratelimit-remaining") == "0"
        raise GitHubError(429 if limited else 403, "GitHub 요청 한도를 넘었습니다. 잠시 후 다시 시도하세요." if limited
                          else "GitHub 접근이 거부되었습니다. GITHUB_TOKEN 권한(Actions: Read)을 확인하세요.")
    if res.status_code >= 400:
        raise GitHubError(502, f"GitHub 오류 ({res.status_code})")
    return res.json()


async def check_repo(repo: str, client: httpx.AsyncClient | None = None) -> dict:
    """저장소가 읽히는지 확인 (연결 저장 전에 호출)"""
    async with (client or _client()) as c:
        data = await _get(c, f"/repos/{repo}")
    return {"repo": data.get("full_name", repo), "private": bool(data.get("private"))}


_cache: dict[tuple[str, str], tuple[float, Metric]] = {}


async def read_metrics(repo: str, names: list[str], client: httpx.AsyncClient | None = None) -> dict[str, Metric]:
    now = time.monotonic()
    out: dict[str, Metric] = {}
    todo = []
    for n in names:
        hit = _cache.get((repo, n))
        if hit and now - hit[0] < CACHE_SECONDS:
            out[n] = hit[1]
        else:
            todo.append(n)
    if not todo:
        return out
    since = (datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    observed = datetime.now(timezone.utc).isoformat(timespec="seconds")
    async with (client or _client()) as c:
        for n in todo:
            unit, status = METRICS[n]
            params = {"created": f">={since}", "per_page": 1}
            if status:
                params["status"] = status
            data = await _get(c, f"/repos/{repo}/actions/runs", params)
            m = Metric(metric_name=n, value=int(data.get("total_count", 0)), unit=unit,
                       source=f"github:{repo} (최근 {WINDOW_DAYS}일 Actions)", observed_at=observed)
            _cache[(repo, n)] = (now, m)
            out[n] = m
    return out


class GitHubActionsAdapter:
    name = "github_actions"

    async def resolve(self, project: Project, names: list[str]):
        link = get_link(project.id)
        if link is None:
            return {}, {n: MetricError("not_connected", f"{n}: 이 프로젝트에 연결된 GitHub 저장소가 없습니다") for n in names}
        wanted = [n for n in names if n in METRICS]
        errors = {n: MetricError("not_found", f"{n}: GitHub에서 읽지 않는 지표입니다") for n in names if n not in METRICS}
        try:
            found = await read_metrics(link.repo, wanted)
        except GitHubError as e:
            return {}, {**errors, **{n: MetricError("unavailable", str(e)) for n in wanted}}
        return found, errors
