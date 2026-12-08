"""한국어 숫자 표현 → 숫자 (결정적 코드, LLM 없음).

재검토 조건 검증(services/extraction.py)이 원문의 숫자를 찾을 때 쓴다. 지원 범위:

  아라비아 숫자        800, 1,000, 0.8, 99.9
  아라비아 + 만/천/백  3만 → 30000, 5천 → 5000, 300만 → 3000000, 1,000만 → 10000000, 2.5만 → 25000, 1만 5천 → 15000
  한자어 수사          천 → 1000, 천오백 → 1500, 삼천 → 3000, 이만 → 20000, 오백 → 500
  고유어 수사 + 단위   다섯 번 → 5, 세 대 → 3, 두 건 → 2 (단위가 붙은 경우만. "네 맞아요"의 '네'는 숫자 아님)

추측하지 않는다 (숫자로 만들지 않음):
  - 어림 표현: 수만, 몇천, 수천, 몇 명, 수십
  - 단어 일부: 만약, 천천히, 백업, 이상, 에러율만, 사만다 (앞이 한글이거나 뒤가 단위/조사/공백이 아니면 숫자가 아님)
  - 한자어 한 글자 수사 단독 ("삼", "이"): 만/천/백/십이 없으면 숫자가 아님

반환값의 span은 서로 겹치지 않는다: "3만 명"은 30000 하나만 (3과 30000을 둘 다 내지 않는다).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SINO = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_SMALL_MAG = {"십": 10, "백": 100, "천": 1000}
_NATIVE = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5,
           "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}

_DIGITS = r"\d[\d,]*(?:\.\d+)?"
# 한 '만 이하' 묶음: (숫자|한자 수사)? 천 · (…)? 백 · (…)? 십 · (숫자|한자 수사)?
_SUB = (
    rf"(?:(?:{_DIGITS}|[일이삼사오육칠팔구])?천)?"
    r"(?:(?:\d+|[일이삼사오육칠팔구])?백)?"
    r"(?:(?:\d+|[일이삼사오육칠팔구])?십)?"
    rf"(?:{_DIGITS}|[일이삼사오육칠팔구])?"
)
# 숫자 표현 전체: [묶음 만]? [공백] 묶음 — 앞이 한글/숫자/소수점/쉼표가 아니어야 한다 (단어 일부 제외)
_EXPR = re.compile(rf"(?<![가-힣\d.,])(?:(?P<man>{_SUB})만\s?)?(?P<rest>{_SUB})")
# 숫자 뒤에 올 수 있는 것: 공백·끝·문장부호·영문 단위·한국어 단위/조사
_AFTER = re.compile(
    r"(?=$|[\s,.)\]/%~·:;!?A-Za-z]|명|대|건|회|번|개|원|장|배|초|분|시|일|주|달|개월|년|퍼센트|프로|바이트|기가|테라|메가|"
    r"을|를|이|가|은|는|도|의|로|으로|와|과|에|까지|부터|만|씩|쯤|정도|이상|이하|초과|미만|가량|여)"
)
_NATIVE_RE = re.compile(r"(?<![가-힣])(하나|다섯|여섯|일곱|여덟|아홉|한|두|둘|세|셋|네|넷|열)\s*(?=번|회|건|명|대|개|차례|달|주|장|시간)")
_VAGUE_BEFORE = re.compile(r"(?:수|몇|여러)\s*$")
# 아라비아 숫자 없이 한글로만 쓴 수("천", "삼천", "이만")는 뒤에 단위가 올 때만 숫자로 본다 ("오늘은 이만 하죠"는 숫자 아님)
_HANGUL_UNIT_AFTER = re.compile(
    r"\s?(?:명|대|건|회|번|개|원|장|배|초|분|시간|일|주|달|개월|년|퍼센트|프로|기가|테라|메가|GB|TB|MB|ms|%|명을|명이)"
)


@dataclass(frozen=True)
class NumberSpan:
    value: float
    start: int
    end: int
    text: str


def _digit_value(token: str) -> float:
    return float(token.replace(",", ""))


def _sub_value(text: str) -> float | None:
    """'만' 이하 묶음의 값. 비어 있으면 None"""
    if not text:
        return None
    total, rest = 0.0, text
    for mag_char, mag in (("천", 1000), ("백", 100), ("십", 10)):
        if mag_char in rest:
            lead, rest = rest.split(mag_char, 1)
            if lead == "":
                coef = 1.0
            elif lead in _SINO:
                coef = float(_SINO[lead])
            else:
                coef = _digit_value(lead)
            total += coef * mag
    if rest:
        total += float(_SINO[rest]) if rest in _SINO else _digit_value(rest)
    return total


def _has_magnitude(text: str) -> bool:
    return any(c in text for c in "만천백십")


def parse_numbers(text: str) -> list[NumberSpan]:
    """원문 안의 숫자 표현 목록 (겹치지 않음, 위치순)."""
    spans: list[NumberSpan] = []
    for m in _EXPR.finditer(text):
        raw = m.group(0).rstrip()
        if not raw.strip():
            continue
        end = m.start() + len(raw)
        has_digit = bool(re.search(r"\d", raw))
        if not has_digit and not _has_magnitude(raw):
            continue  # "삼", "이" 같은 한자 한 글자는 숫자로 보지 않는다
        if not _AFTER.match(text, end):
            continue  # "만약", "천천히", "백업", "사만다"
        if not has_digit and not _HANGUL_UNIT_AFTER.match(text, end):
            continue  # "오늘은 이만 하죠" — 한글 수사는 단위가 붙을 때만
        if _VAGUE_BEFORE.search(text[: m.start()]):
            continue  # "수만", "몇천" (앞이 한글이면 이미 걸러지지만 공백을 둔 "수 만"도 제외)
        man, rest = m.group("man"), m.group("rest")
        value = 0.0
        if m.group(0).find("만") >= 0 and man is not None:
            value += (_sub_value(man) if man else 1.0) * 10000
        rest_value = _sub_value(rest.strip()) if rest else None
        if rest_value is not None:
            value += rest_value
        if man is None and rest_value is None:
            continue
        spans.append(NumberSpan(value, m.start(), end, raw))
    for m in _NATIVE_RE.finditer(text):
        if not any(s.start <= m.start() < s.end for s in spans):
            spans.append(NumberSpan(float(_NATIVE[m.group(1)]), m.start(), m.start() + len(m.group(1)), m.group(1)))
    return sorted(spans, key=lambda s: s.start)


def normalize_korean_number(text: str) -> float | None:
    """표현 하나 → 숫자. 정확히 숫자 표현 하나(뒤에 단위 허용)일 때만, 아니면 None (추측하지 않음).
    예) "3만 명" → 30000, "천오백" → 1500, "수만 명" → None"""
    stripped = text.strip()
    spans = parse_numbers(stripped)
    if len(spans) != 1 or spans[0].start != 0:
        return None
    return spans[0].value


# 단위 앞의 크기 접두어 ("만원", "만 명", "천 건") — threshold가 접두어를 뺀 숫자로 왔을 때 원문 값으로 환산
_UNIT_MAGNITUDE = re.compile(r"^\s*(만|천|백)\s*(.*)$")
_MAG_VALUE = {"만": 10000, "천": 1000, "백": 100}


def split_unit_magnitude(unit: str | None) -> tuple[int, str | None]:
    """'만원' → (10000, '원'), '만 명' → (10000, '명'), '명' → (1, '명'). 크기 접두어가 없으면 (1, unit)"""
    if not unit:
        return 1, unit
    m = _UNIT_MAGNITUDE.match(unit)
    if not m:
        return 1, unit
    return _MAG_VALUE[m.group(1)], (m.group(2).strip() or None)
