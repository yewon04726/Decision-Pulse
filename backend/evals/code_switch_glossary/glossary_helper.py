"""[평가 전용 — production 코드 아님] Meeting glossary 실험(C1) 재현용 helper.

2026-12-05 실험 후 production 적용은 철회되었다 (docs/evals/code_switch_glossary_evaluation.md).
아래는 실험 당시 backend/services/glossary.py 내용을 그대로 옮긴 것이다. production은 이 파일을 import하지 않는다.

원래 설명 — Meeting glossary (선택 입력): 회의에서 쓰는 제품명·기술명·약어의 표기 힌트.

EMNLP 2026 Industry "When Does User-Scoped Glossary Injection Recover ASR-Corrupted Domain Terms…"의 핵심만 따른다:
  - 원문(transcript)은 고치지 않는다. evidence는 원문 그대로만 저장된다 (extraction의 exact-span 검증이 그대로 적용).
  - 회의 단위의 '좁은' 목록만 쓴다 (최대 MAX_TERMS개). 조직 전체 사전은 쓰지 않는다 (논문: 큰 목록은 over-biasing).
  - glossary는 구조화 출력(decision/rationale/trigger)의 표기 힌트일 뿐, 결정을 만드는 근거가 아니다.
glossary는 Source/추출 맥락 메타데이터다. Decision의 truth field가 아니며 승인·Dify·gbrain sync와 무관하다.
"""

from __future__ import annotations

import re

MAX_TERMS = 30
MAX_TERM_LENGTH = 40


def normalize_glossary(raw: str | list[str] | None) -> list[str]:
    """입력(줄바꿈/쉼표 구분 문자열 또는 목록) → 정리된 용어 목록.
    공백 정리, 앞뒤 기호 제거, 대소문자 무시 중복 제거(처음 표기 유지), 너무 긴 항목 제외, 최대 MAX_TERMS개."""
    if not raw:
        return []
    items = raw if isinstance(raw, list) else [raw]
    pieces: list[str] = []
    for item in items:
        if isinstance(item, str):
            pieces += re.split(r"[\n,，;]+", item)
    out: list[str] = []
    seen: set[str] = set()
    for p in pieces:
        term = re.sub(r"\s+", " ", p).strip().strip("-*•·").strip()
        if not term or len(term) > MAX_TERM_LENGTH:
            continue
        key = term.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(term)
        if len(out) >= MAX_TERMS:
            break
    return out


def prompt_block(terms: list[str]) -> str:
    """Stage 1 prompt에 붙이는 블록. terms가 비면 빈 문자열 (기존 prompt와 완전히 같음)."""
    if not terms:
        return ""
    lines = "\n".join(f"- {t}" for t in terms)
    return f"""

[회의 용어집 (Meeting glossary)]
이 회의와 관련된 용어 목록이다. 원문에는 한영 혼용이나 음성 인식 오류로 변형된 표기(예: "프로그레스 SQL", "기터브 액션")로 나올 수 있다.
{lines}
규칙:
1. 목록에 있다는 이유만으로 그 용어가 회의에서 논의됐다고 가정하지 않는다.
2. 원문에 그 용어(또는 변형된 표기)가 실제로 나올 때만 decision, rationale, title에 표준 표기를 쓴다.
3. 용어집에서 결정, 이유, 전제, 재검토 조건을 만들지 않는다.
4. evidence와 review_condition은 원문을 한 글자도 바꾸지 않고 그대로 복사한다 (표준 표기로 고치지 않는다)."""
