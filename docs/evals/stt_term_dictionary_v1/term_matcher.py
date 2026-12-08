"""전사문에서 기술 용어 후보 찾기 (평가 전용, production 아님). 원문은 바꾸지 않고 (span, 정식 표기) 후보만 낸다.

사전 항목: {"canonical": "Kubernetes", "surface": "쿠버네티스", "tier": "A"|"B", "source": "..."}
  tier A = 프로젝트 스택 (자동 발음 표기 + Wikidata 한글 이름 + 정식 표기 자체)
  tier B = 범용 Wikidata 소프트웨어 한글 이름 (프로젝트와 무관)

규칙 (holdout v2 녹음 전에 고정):
  1. exact: 공백 무시 정규화 후 사전 표기와 일치. 앞은 한글·영숫자가 아니어야 하고, 뒤는 끝/공백/문장부호/조사.
     긴 표기 우선, 겹치지 않게. 같은 표기가 여러 정식 표기에 걸리면 tier A 우선, 그래도 여럿이면 보류(후보 없음).
  2. fuzzy (tier A만): exact로 안 잡힌 한글 단어(조사 제거) 1개 또는 연속 2개 묶음과 tier A 한글 표기의 자모 유사도.
     최고 ≥ 0.85, 2등과 차이 ≥ 0.10일 때만. 2음절 미만은 제외.
"""

from __future__ import annotations

import difflib
import re

PARTICLES = r"(?:으로|로|부터|처럼|하고|이나|이랑|에는|에서|에게|은|는|이|가|을|를|의|와|과|도|에|만|랑|이요|요)"
_SUFFIX_OK = re.compile(rf"(?:$|[\s.,!?·/):\"'~]|{PARTICLES}(?=$|[\s.,!?·/):\"'~]))")


def _norm_ch(c: str) -> str:
    return c.lower() if re.match(r"[A-Za-z0-9가-힣]", c) else ""


def _squeeze(text: str):
    """공백·기호 제거 문자열 + 원문 위치 대응표"""
    out, idx = [], []
    for i, c in enumerate(text):
        n = _norm_ch(c)
        if n:
            out.append(n)
            idx.append(i)
    return "".join(out), idx


def jamo(s: str) -> str:
    r = ""
    for ch in s:
        n = ord(ch) - 0xAC00
        if 0 <= n < 11172:
            r += chr(0x1100 + n // 588) + chr(0x1161 + (n % 588) // 28) + (chr(0x11A7 + n % 28) if n % 28 else "")
        else:
            r += ch
    return r


def exact_candidates(text: str, entries: list[dict]) -> list[dict]:
    sq, idx = _squeeze(text)
    by_surface: dict[str, list[dict]] = {}
    for e in entries:
        key, _ = _squeeze(e["surface"])
        if len(key) >= 2:
            by_surface.setdefault(key, []).append(e)
    taken = [False] * len(sq)
    found = []
    for key in sorted(by_surface, key=len, reverse=True):
        start = 0
        while True:
            p = sq.find(key, start)
            if p < 0:
                break
            start = p + 1
            if any(taken[p:p + len(key)]):
                continue
            o_start, o_end = idx[p], idx[p + len(key) - 1] + 1
            before = text[o_start - 1] if o_start > 0 else " "
            if re.match(r"[A-Za-z0-9가-힣]", before):
                continue
            if not _SUFFIX_OK.match(text, o_end):
                continue
            ents = by_surface[key]
            tier_a = [e for e in ents if e["tier"] == "A"]
            pool = tier_a or ents
            canon = {e["canonical"] for e in pool}
            for k in range(p, p + len(key)):
                taken[k] = True
            if len(canon) != 1:
                found.append({"span": (o_start, o_end), "surface": text[o_start:o_end], "canonical": None, "how": "exact_ambiguous",
                              "tier": pool[0]["tier"], "options": sorted(canon)})
                continue
            found.append({"span": (o_start, o_end), "surface": text[o_start:o_end], "canonical": canon.pop(), "how": "exact",
                          "tier": pool[0]["tier"], "source": pool[0].get("source")})
    return sorted(found, key=lambda c: c["span"])


def _words(text: str):
    for m in re.finditer(r"\S+", text):
        w = m.group()
        core = re.sub(rf"{PARTICLES}?[.,!?~]*$", "", w)
        if core:
            yield m.start(), m.start() + len(core), core


def fuzzy_candidates(text: str, entries: list[dict], taken_spans: list[tuple[int, int]]) -> list[dict]:
    a_hangul = [e for e in entries if e["tier"] == "A" and re.search(r"[가-힣]", e["surface"])]
    if not a_hangul:
        return []
    words = list(_words(text))
    windows = [(s, e, w) for s, e, w in words] + [(words[i][0], words[i + 1][1], words[i][2] + words[i + 1][2]) for i in range(len(words) - 1)]
    out, used = [], list(taken_spans)
    for s, e, w in sorted(windows, key=lambda x: -(x[1] - x[0])):
        if len(re.findall(r"[가-힣]", w)) < 2 or re.search(r"[A-Za-z]", w):
            continue
        if any(s < b and a < e for a, b in used):
            continue
        scores: dict[str, float] = {}
        for ent in a_hangul:
            sim = difflib.SequenceMatcher(None, jamo(w), jamo(re.sub(r"\s", "", ent["surface"]))).ratio()
            scores[ent["canonical"]] = max(scores.get(ent["canonical"], 0), sim)
        ranked = sorted(scores.items(), key=lambda x: -x[1])
        best, second = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0)
        if best[1] >= 0.85 and best[1] - second >= 0.10:
            out.append({"span": (s, e), "surface": text[s:e], "canonical": best[0], "how": "fuzzy", "tier": "A",
                        "similarity": round(best[1], 3), "margin": round(best[1] - second, 3)})
            used.append((s, e))
    return sorted(out, key=lambda c: c["span"])


def candidates(text: str, entries: list[dict], use_fuzzy: bool = True) -> list[dict]:
    ex = exact_candidates(text, entries)
    fz = fuzzy_candidates(text, entries, [c["span"] for c in ex]) if use_fuzzy else []
    return sorted(ex + fz, key=lambda c: c["span"])
