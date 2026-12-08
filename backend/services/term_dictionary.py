"""프로젝트 기술 용어 사전 + 후보 문장 속 용어 표시.

근거: docs/evals/datasets/stt_term_holdout_v2/RESULTS.md (스택 자동 사전 exact + 자모 fuzzy:
스택 용어 재현율 85%, 정밀도 92%. Wikidata 범용 사전과 E2 crop은 효과가 없어 넣지 않는다).

- 사전 = 프로젝트별 (정식 표기, 들린 표기) 쌍. 출처:
    stack = 사용자가 등록한 정식 표기 자체
    auto  = 정식 표기에서 LLM이 만든 한국어 발음 표기 (공개 기술 이름만 보낸다)
    user  = 사용자가 직접 적은 표기 (예: 카펜터 → Karpenter)
    off   = 이 프로젝트에서 끈 기본 사전 용어 (canonical만 의미 있음)
- 기본 사전(backend/data/default_terms.json, scripts/build_default_terms.py로 생성)은 모든 프로젝트에 적용된다.
  프로젝트 용어가 같은 표기를 쓰면 프로젝트 쪽이 우선한다. 기본 사전은 평가하지 않은 목록이라 fuzzy를 4음절 이상에만 쓴다
  (실제 회의 S000007에서 '올라가'→Ollama 오탐 확인 후 정한 규칙).
- 표시는 화면용 제안일 뿐이다. 원문·evidence·후보 내용을 자동으로 바꾸지 않는다.
  바꾸기는 사람이 클릭해서 후보의 구조화 필드(제목·결정·이유)에만 적용한다.
- 테이블은 이 모듈이 CREATE TABLE IF NOT EXISTS로 만든다 (기존 스키마 버전과 독립, 기존 데이터 변경 없음).
"""

from __future__ import annotations

import difflib
import json
import re
import uuid
from functools import lru_cache
from pathlib import Path
from datetime import datetime
from typing import Literal

import httpx
from pydantic import BaseModel, Field

import config
import db

TermOrigin = Literal["stack", "auto", "user", "off", "default"]  # default = 기본 사전 (DB에 저장하지 않음)
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "default_terms.json"
DEFAULT_FUZZY_MIN_SYLLABLES = 4

SCHEMA = """
CREATE TABLE IF NOT EXISTS project_terms (
    id TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    canonical TEXT NOT NULL CHECK(length(trim(canonical)) BETWEEN 1 AND 80),
    surface TEXT NOT NULL CHECK(length(trim(surface)) BETWEEN 1 AND 80),
    origin TEXT NOT NULL CHECK(origin IN ('stack', 'auto', 'user', 'off')),
    created_at TEXT NOT NULL,
    UNIQUE(project_id, canonical, surface)
);
CREATE INDEX IF NOT EXISTS idx_project_terms_project ON project_terms(project_id);
"""


class ProjectTerm(BaseModel):
    id: str
    project_id: int
    canonical: str
    surface: str
    origin: TermOrigin
    created_at: str


class TermCreate(BaseModel):
    canonical: str = Field(min_length=1, max_length=80)
    surface: str | None = Field(default=None, max_length=80)  # 들린 표기. 없으면 정식 표기만 등록
    generate_variants: bool = False  # True면 정식 표기의 한국어 발음 표기를 LLM으로 만든다


class TermCreateResponse(BaseModel):
    added: list[ProjectTerm]
    warning: str | None = None


class TermMark(BaseModel):
    start: int
    end: int
    surface: str
    canonical: str
    how: Literal["exact", "fuzzy"]


class CandidateTermMarks(BaseModel):
    title: list[TermMark] = []
    decision: list[TermMark] = []
    rationale: list[TermMark] = []
    evidence: list[TermMark] = []


# ---------------------------------------------------------------- 저장


def ensure_schema():
    if db.READ_ONLY:
        return
    with db.connect() as conn:
        conn.executescript(SCHEMA)


def _row(r) -> ProjectTerm:
    return ProjectTerm(**dict(r))


def list_terms(project_id: int) -> list[ProjectTerm]:
    with db.connect() as conn:
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_terms'").fetchone()
        if not exists:
            return []
        rows = conn.execute(
            "SELECT * FROM project_terms WHERE project_id = ? ORDER BY lower(canonical), origin, surface", (project_id,)
        ).fetchall()
    return [_row(r) for r in rows]


def add_terms(project_id: int, canonical: str, surfaces: list[tuple[str, TermOrigin]]) -> list[ProjectTerm]:
    """(표기, 출처) 목록을 추가한다. 이미 있는 쌍은 건너뛴다. 새로 들어간 항목만 돌려준다."""
    canonical = canonical.strip()
    now = datetime.now().isoformat(timespec="seconds")
    added = []
    with db.connect() as conn:
        for surface, origin in surfaces:
            surface = re.sub(r"\s+", " ", surface).strip()
            if not surface or len(surface) > 80:
                continue
            tid = f"term_{uuid.uuid4().hex[:10]}"
            cur = conn.execute(
                "INSERT OR IGNORE INTO project_terms (id, project_id, canonical, surface, origin, created_at) VALUES (?,?,?,?,?,?)",
                (tid, project_id, canonical, surface, origin, now),
            )
            if cur.rowcount:
                added.append(ProjectTerm(id=tid, project_id=project_id, canonical=canonical, surface=surface,
                                         origin=origin, created_at=now))
    return added


@lru_cache(maxsize=1)
def _load_defaults() -> tuple[ProjectTerm, ...]:
    if not DEFAULT_PATH.exists():
        return ()
    data = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
    out = []
    for canonical, variants in data.get("terms", {}).items():
        for i, surface in enumerate([canonical, *variants]):
            out.append(ProjectTerm(id=f"default:{canonical}:{i}", project_id=0, canonical=canonical, surface=surface,
                                   origin="default", created_at=""))
    return tuple(out)


def default_terms() -> dict[str, list[str]]:
    """기본 사전: 정식 표기 → 발음 표기 목록"""
    out: dict[str, list[str]] = {}
    for t in _load_defaults():
        if t.surface != t.canonical:
            out.setdefault(t.canonical, []).append(t.surface)
        else:
            out.setdefault(t.canonical, [])
    return out


def effective_terms(project_id: int) -> list[ProjectTerm]:
    """표시에 쓰는 사전 = 프로젝트 용어 + (끄지 않았고 프로젝트 표기와 겹치지 않는) 기본 사전"""
    own = list_terms(project_id)
    off = {t.canonical for t in own if t.origin == "off"}
    active = [t for t in own if t.origin != "off"]
    own_keys = {_squeeze(t.surface)[0]: t.canonical for t in active}
    defaults = [t for t in _load_defaults()
                if t.canonical not in off and own_keys.get(_squeeze(t.surface)[0], t.canonical) == t.canonical]
    return active + defaults


def delete_term(project_id: int, term_id: str) -> bool:
    with db.connect() as conn:
        cur = conn.execute("DELETE FROM project_terms WHERE id = ? AND project_id = ?", (term_id, project_id))
    return cur.rowcount > 0


# ---------------------------------------------------------------- 발음 표기 자동 생성 (OpenRouter)

VARIANT_PROMPT = """다음은 소프트웨어 기술 이름 목록이다. 각 이름에 대해 한국 개발자가 회의에서 소리 내어 말할 때 쓰는 한글 표기를 적어라.
- 실제로 흔히 쓰는 발음·줄임말만 (예: Kubernetes → 쿠버네티스, 쿠버, 케이에이츠 / PostgreSQL → 포스트그레스, 포스트그레스큐엘, 포스그레)
- 이름마다 1~6개. 글자 하나씩 읽기 같은 부자연스러운 형태는 넣지 않는다.
- 이미 영어 약어로만 말하는 것(예: API)은 한글 표기를 비워도 된다.
JSON만 출력: {"variants": {"<영문 이름>": ["한글 표기", ...], ...}}"""


class VariantUnavailable(Exception):
    pass


async def generate_variants(names: list[str]) -> dict[str, list[str]]:
    """공개 기술 이름만 보낸다 (회의 내용 없음). holdout v2에서 쓴 것과 같은 프롬프트."""
    if not (config.OPENROUTER_API_KEY and config.OPENROUTER_MODEL):
        raise VariantUnavailable("OpenRouter 설정이 없어 발음 표기를 만들지 못했습니다. 정식 표기만 등록했습니다.")
    body = {"model": config.OPENROUTER_MODEL, "temperature": 0,
            "messages": [{"role": "system", "content": VARIANT_PROMPT},
                         {"role": "user", "content": json.dumps(names, ensure_ascii=False)}],
            "response_format": {"type": "json_object"}}
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            res = await client.post(f"{config.OPENROUTER_BASE_URL}/chat/completions", json=body,
                                    headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}"})
        res.raise_for_status()
        text = res.json()["choices"][0]["message"]["content"]
        variants = json.loads(text[text.find("{"): text.rfind("}") + 1])["variants"]
    except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError) as e:
        raise VariantUnavailable(f"발음 표기 생성 실패 ({type(e).__name__}). 정식 표기만 등록했습니다.") from e
    out: dict[str, list[str]] = {}
    for name in names:
        vs = variants.get(name) or []
        out[name] = [v for v in vs if isinstance(v, str) and v.strip()][:6]
    return out


# ---------------------------------------------------------------- 문장 속 용어 찾기
# docs/evals/stt_term_dictionary_v1/term_matcher.py 와 같은 규칙 (tier A만 사용).

PARTICLES = r"(?:으로|로|부터|처럼|하고|이나|이랑|에는|에서|에게|은|는|이|가|을|를|의|와|과|도|에|만|랑|이요|요)"
_SUFFIX_OK = re.compile(rf"(?:$|[\s.,!?·/):\"'~]|{PARTICLES}(?=$|[\s.,!?·/):\"'~]))")
_WORDCH = re.compile(r"[A-Za-z0-9가-힣]")
FUZZY_MIN, FUZZY_MARGIN = 0.85, 0.10


def _squeeze(text: str):
    out, idx = [], []
    for i, c in enumerate(text):
        if _WORDCH.match(c):
            out.append(c.lower())
            idx.append(i)
    return "".join(out), idx


def _jamo(s: str) -> str:
    r = []
    for ch in s:
        n = ord(ch) - 0xAC00
        if 0 <= n < 11172:
            r.append(chr(0x1100 + n // 588) + chr(0x1161 + (n % 588) // 28) + (chr(0x11A7 + n % 28) if n % 28 else ""))
        else:
            r.append(ch)
    return "".join(r)


def _same(a: str, b: str) -> bool:
    return _squeeze(a)[0] == _squeeze(b)[0]


def find_marks(text: str, terms: list[ProjectTerm]) -> list[TermMark]:
    """정식 표기와 다르게 적힌 용어 위치. 이미 정식 표기로 적힌 곳은 표시하지 않는다."""
    if not text or not terms:
        return []
    sq, idx = _squeeze(text)
    by_key: dict[str, set[str]] = {}
    for t in terms:
        for s in (t.surface, t.canonical):
            key = _squeeze(s)[0]
            if len(key) >= 2:
                by_key.setdefault(key, set()).add(t.canonical)
    taken = [False] * len(sq)
    marks: list[TermMark] = []
    spans: list[tuple[int, int]] = []
    for key in sorted(by_key, key=len, reverse=True):
        start = 0
        while (p := sq.find(key, start)) >= 0:
            start = p + 1
            if any(taken[p:p + len(key)]):
                continue
            s, e = idx[p], idx[p + len(key) - 1] + 1
            if s > 0 and _WORDCH.match(text[s - 1]):
                continue
            if not _SUFFIX_OK.match(text, e):
                continue
            for k in range(p, p + len(key)):
                taken[k] = True
            spans.append((s, e))
            canon = by_key[key]
            if len(canon) != 1:
                continue  # 여러 정식 표기에 걸리면 표시하지 않는다
            c = next(iter(canon))
            if not _same(text[s:e], c):
                marks.append(TermMark(start=s, end=e, surface=text[s:e], canonical=c, how="exact"))

    hangul = [(t.canonical, _jamo(re.sub(r"\s", "", t.surface)), DEFAULT_FUZZY_MIN_SYLLABLES if t.origin == "default" else 2)
              for t in terms if re.search(r"[가-힣]", t.surface)]
    if hangul:
        words = []
        for m in re.finditer(r"\S+", text):
            core = re.sub(rf"{PARTICLES}?[.,!?~\"')]*$", "", m.group())
            if core:
                words.append((m.start(), m.start() + len(core), core))
        windows = words + [(words[i][0], words[i + 1][1], words[i][2] + words[i + 1][2]) for i in range(len(words) - 1)]
        for s, e, w in sorted(windows, key=lambda x: -(x[1] - x[0])):
            if len(re.findall(r"[가-힣]", w)) < 2 or re.search(r"[A-Za-z]", w):
                continue
            if any(s < b and a < e for a, b in spans):
                continue
            jw = _jamo(w)
            n_syl = len(re.findall(r"[가-힣]", w))
            scores: dict[str, float] = {}
            for canon, js, min_syl in hangul:
                sim = difflib.SequenceMatcher(None, jw, js).ratio() if n_syl >= min_syl else 0.0
                scores[canon] = max(scores.get(canon, 0.0), sim)
            ranked = sorted(scores.values(), reverse=True)
            best = max(scores, key=scores.get)
            second = ranked[1] if len(ranked) > 1 else 0.0
            if scores[best] >= FUZZY_MIN and scores[best] - second >= FUZZY_MARGIN:
                marks.append(TermMark(start=s, end=e, surface=text[s:e], canonical=best, how="fuzzy"))
                spans.append((s, e))
    return sorted(marks, key=lambda m: m.start)


def candidate_marks(candidates, terms: list[ProjectTerm]) -> dict[str, CandidateTermMarks]:
    if not terms:
        return {}
    out = {}
    for c in candidates:
        m = CandidateTermMarks(title=find_marks(c.title, terms), decision=find_marks(c.decision, terms),
                               rationale=find_marks(c.rationale, terms), evidence=find_marks(c.evidence, terms))
        if m.title or m.decision or m.rationale or m.evidence:
            out[c.id] = m
    return out


def set_default_enabled(project_id: int, canonical: str, enabled: bool):
    with db.connect() as conn:
        if enabled:
            conn.execute("DELETE FROM project_terms WHERE project_id = ? AND canonical = ? AND origin = 'off'", (project_id, canonical))
        else:
            conn.execute(
                "INSERT OR IGNORE INTO project_terms (id, project_id, canonical, surface, origin, created_at) VALUES (?,?,?,?,?,?)",
                (f"term_{uuid.uuid4().hex[:10]}", project_id, canonical, canonical, "off", datetime.now().isoformat(timespec="seconds")),
            )
