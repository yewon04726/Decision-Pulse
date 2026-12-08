"""GitHub Actions data source adapter — 프로젝트에 연결한 저장소의 최근 7일 CI 실패율 / 소요 시간.

- 프로젝트마다 저장소 하나(owner/repo)를 project_github_repos 테이블에 둔다 (CREATE TABLE IF NOT EXISTS, DB 스키마 버전과 독립).
- 저장소가 없으면 not_connected (다른 프로젝트 값을 빌려오지 않는다).
- GITHUB_TOKEN(.env)은 선택이다. 공개 저장소는 토큰 없이도 읽지만 시간당 60회 제한이 있어 결과를 CACHE_SECONDS 동안 재사용한다.
- 읽기만 한다 (GET /repos/{repo}, GET /repos/{repo}/actions/runs).
- 계산 대상은 최근 7일 끝난 run 중 success / failure만이다 (취소·건너뜀은 빼서 비율을 왜곡하지 않는다).
  해당 run이 하나도 없으면 값을 0으로 만들지 않고 unavailable로 돌려준다 (판정 보류).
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

# 이 adapter가 읽는 지표 (metric_registry의 resolver="github_actions") → 단위
METRICS = {
    "ci_failure_rate": "%",  # 최근 7일 (failure / (success + failure)) × 100
    "ci_duration_minutes": "분",  # 최근 7일 run 소요 시간(시작 → 마지막 갱신)의 중앙값
}
MAX_PAGES = 3  # 7일에 300회 넘는 run은 앞의 300개로 계산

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


_cache: dict[str, tuple[float, dict[str, Metric]]] = {}


def _minutes(run: dict) -> float | None:
    try:
        a = datetime.fromisoformat(run["run_started_at"].replace("Z", "+00:00"))
        b = datetime.fromisoformat(run["updated_at"].replace("Z", "+00:00"))
    except (KeyError, AttributeError, ValueError):
        return None
    return max(0.0, (b - a).total_seconds() / 60)


def summarize(runs: list[dict], repo: str, observed: str) -> dict[str, Metric]:
    done = [r for r in runs if r.get("status") == "completed" and r.get("conclusion") in ("success", "failure")]
    if not done:
        return {}  # 값 없음 → 0%로 만들지 않는다 (adapter가 unavailable로 돌려줌)
    failed = sum(1 for r in done if r["conclusion"] == "failure")
    durations = sorted(m for m in (_minutes(r) for r in done) if m is not None)
    source = f"github:{repo} (최근 {WINDOW_DAYS}일 Actions {len(done)}회)"
    out = {"ci_failure_rate": Metric(metric_name="ci_failure_rate", value=round(failed / len(done) * 100, 1), unit="%",
                                     source=source, observed_at=observed)}
    if durations:
        mid = len(durations) // 2
        median = durations[mid] if len(durations) % 2 else (durations[mid - 1] + durations[mid]) / 2
        out["ci_duration_minutes"] = Metric(metric_name="ci_duration_minutes", value=round(median, 1), unit="분",
                                            source=source, observed_at=observed)
    return out


async def read_metrics(repo: str, client: httpx.AsyncClient | None = None) -> dict[str, Metric]:
    hit = _cache.get(repo)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    since = (datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    runs: list[dict] = []
    async with (client or _client()) as c:
        for page in range(1, MAX_PAGES + 1):
            data = await _get(c, f"/repos/{repo}/actions/runs",
                              {"created": f">={since}", "status": "completed", "per_page": 100, "page": page})
            batch = data.get("workflow_runs", [])
            runs += batch
            if len(batch) < 100:
                break
    out = summarize(runs, repo, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    _cache[repo] = (time.monotonic(), out)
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
            all_found = await read_metrics(link.repo)
        except GitHubError as e:
            return {}, {**errors, **{n: MetricError("unavailable", str(e)) for n in wanted}}
        found = {n: all_found[n] for n in wanted if n in all_found}
        errors.update({n: MetricError("unavailable", f"{n}: 최근 {WINDOW_DAYS}일 동안 끝난 CI 실행이 없습니다") for n in wanted if n not in all_found})
        return found, errors
