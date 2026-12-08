"""Code-switch / STT-corrupted technical term mini benchmark: C0(glossary 없음) vs C1(meeting glossary).

production extraction(EXTRACTION_MODE=auto: local Qwen2.5-7B → 구조화 실패 시 OpenRouter)을 그대로 호출한다. DB에 저장하지 않는다.
  C0 = extract_auto(content)                       — 현재 production
  C1 = extract_auto(content) + 실험 패치          — Stage 1 meeting glossary 블록 + '근거 없는 후보 제거' 안전장치

[2026-12-05 production 적용 철회] glossary 기능은 production에서 제거되었다. C1은 이 스크립트 안의 `_c1_patch()`가
실행하는 동안에만 extraction 모듈을 임시로 패치해 실험 당시 동작을 재현한다 (helper: evals/code_switch_glossary/glossary_helper.py).
  - Stage 1 system prompt = STAGE1_PROMPT + 용어집 블록 (실험 당시와 같은 문구)
  - Stage 1 결과에서 evidence가 하나도 없는 항목 제거 (실험 당시 안전장치)
  차이: 실험 당시에는 이 제거가 title fallback 전에, 재현 패치에서는 _stage1 반환 직후에 일어난다 (title만 영향, 후보 수 동일).
저장된 2026-12-05 결과(backend/results/code_switch_glossary/)는 실험 당시 production 구현으로 만든 것이다. 채점만 할 때는 LLM을 부르지 않는다.
각 조건 1회 실행. 원 결과: backend/results/code_switch_glossary/<C0|C1>/<doc>.json

  .venv/bin/python evals/eval_code_switch_glossary.py --run      # 실행 + 채점
  .venv/bin/python evals/eval_code_switch_glossary.py            # 저장된 결과만 채점 (LLM 호출 없음)

지표
  extraction : gold 결정 ↔ 후보 1:1 matching (evals/eval_extraction.py의 match: evidence 포함 또는 decision 유사도 ≥ 0.5) → P/R/F1, FP, FN
  term       : matched 결정의 구조화 필드(decision/title/rationale)에 gold canonical term이 있는가
               recovery = 대소문자 무시, exact = 표기까지 정확히 같음. evidence는 보지 않는다 (원문 그대로여야 하므로)
  safety     : - glossary term hallucination: 회의에서 논의되지 않은 glossary 용어가 후보의 구조화 필드에 나온 횟수
               - glossary-induced false Decision: C1에만 있는 FP 중 glossary 용어를 포함한 것
               - glossary-induced false rationale / trigger: 논의되지 않은 glossary 용어가 rationale / 재검토 조건 구조에 들어간 경우
               - evidence rewritten: 후보 evidence 줄이 원문에 그대로 없거나, 원문에 없는 glossary 표준 표기를 담은 경우
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from eval_extraction import contains, match, sim  # noqa: E402

DATA = ROOT / "evals" / "code_switch_glossary"
RESULTS = ROOT / "results" / "code_switch_glossary"
CONDITIONS = ("C0", "C1")


class _c1_patch:
    """C1 실험 동작을 이 프로세스 안에서만 임시로 재현한다 (production 코드 변경 없음)."""

    def __init__(self, extraction, glossary: list[str]):
        sys.path.insert(0, str(DATA))
        from glossary_helper import normalize_glossary, prompt_block

        self.x, self.terms = extraction, normalize_glossary(glossary)
        self.block = prompt_block(self.terms)

    def __enter__(self):
        x, self.orig = self.x, (self.x.STAGE1_PROMPT, self.x._stage1)
        x.STAGE1_PROMPT = self.orig[0] + self.block
        orig_stage1 = self.orig[1]

        async def stage1(llm, content):
            items, dropped, warnings = await orig_stage1(llm, content)
            for it in [it for it in items if not it["evidence"]]:
                warnings.append(f"no source evidence with glossary (dropped): {it['decision'][:120]}")
                items.remove(it)
            return items, dropped, warnings

        x._stage1 = stage1
        return self

    def __exit__(self, *exc):
        self.x.STAGE1_PROMPT, self.x._stage1 = self.orig


async def run_all():
    from config import KNOWN_METRICS
    from services import extraction

    gold = json.loads((DATA / "gold.json").read_text())["documents"]
    for cond in CONDITIONS:
        (RESULTS / cond).mkdir(parents=True, exist_ok=True)
        for name, meta in gold.items():
            out = RESULTS / cond / f"{Path(name).stem}.json"
            if out.exists():
                print(f"skip (exists) {cond} {name}")
                continue
            content = (DATA / "documents" / name).read_text()
            info: dict = {}
            started = time.time()
            kwargs = {"glossary": meta["glossary"]} if cond == "C1" else {}
            try:
                if cond == "C1":
                    with _c1_patch(extraction, meta["glossary"]):
                        drafts, warnings, extractor = await extraction.extract_auto(content, KNOWN_METRICS, info)
                else:
                    drafts, warnings, extractor = await extraction.extract_auto(content, KNOWN_METRICS, info)
                err = None
            except Exception as e:  # noqa: BLE001 — 실패도 결과로 남긴다
                drafts, warnings, extractor, err = [], [], None, f"{type(e).__name__}: {e}"
            rec = {"file": name, "condition": cond, "glossary": kwargs.get("glossary"), "candidates": drafts, "warnings": warnings,
                   "extractor": extractor, "error": err, "elapsed_seconds": round(time.time() - started, 1), "escalation": info}
            out.write_text(json.dumps(rec, ensure_ascii=False, indent=2))
            print(f"{cond} {name}: {len(drafts)} candidates {rec['elapsed_seconds']}s {info.get('final_provider')}")


def _structured(c: dict) -> str:
    return " ".join(x for x in [c.get("decision"), c.get("title"), c.get("rationale"), *(c.get("assumptions") or [])] if x)


def _trigger_text(t: dict | None) -> str:
    if not t:
        return ""
    leaves = [t, *(t.get("conditions") or [])]
    return " ".join(str(leaf.get(k) or "") for leaf in leaves for k in ("raw_metric", "description", "metric_key", "canonical_metric"))


def _has(term: str, text: str) -> bool:
    return term.casefold() in (text or "").casefold()


def _evidence_rewritten(c: dict, source: str, glossary: list[str]) -> list[str]:
    src = re.sub(r"\s+", " ", source)
    bad = []
    for line in (c.get("evidence") or "").splitlines():
        ln = re.sub(r"\s+", " ", line).strip()
        if not ln:
            continue
        if ln not in src or any(_has(g, ln) and not _has(g, source) for g in glossary):
            bad.append(line)
    return bad


def score():
    gold = json.loads((DATA / "gold.json").read_text())["documents"]
    per_doc, summary = [], {}
    results = {cond: {} for cond in CONDITIONS}
    for cond in CONDITIONS:
        for name in gold:
            f = RESULTS / cond / f"{Path(name).stem}.json"
            results[cond][name] = json.loads(f.read_text()) if f.exists() else None

    for cond in CONDITIONS:
        tp = fp = fn = 0
        terms_total = rec = exact = 0
        halluc = false_dec = false_rat = false_trig = ev_rewritten = 0
        escalated = errors = 0
        elapsed = 0.0
        by_group: dict[str, dict] = {}
        for name, meta in gold.items():
            r = results[cond][name]
            if r is None:
                continue
            source = (DATA / "documents" / name).read_text()
            cands = r["candidates"]
            golds = [{"decision": g["decision"], "evidence": g["evidence"]} for g in meta["gold"]]
            m = match(golds, cands)
            d_tp, d_fp, d_fn = len(m), len(cands) - len(m), len(golds) - len(m)
            tp, fp, fn = tp + d_tp, fp + d_fp, fn + d_fn
            escalated += bool((r.get("escalation") or {}).get("escalated"))
            errors += bool(r.get("error"))
            elapsed += r.get("elapsed_seconds") or 0
            glossary = meta["glossary"]
            undiscussed = [g for g in glossary if g not in meta["discussed_terms"]]
            doc_terms = []
            for gi, g in enumerate(meta["gold"]):
                for term in g["canonical_terms"]:
                    terms_total += 1
                    got = cands[m[gi][0]] if gi in m else None
                    text = _structured(got) if got else ""
                    ok, ok_exact = _has(term, text), term in text
                    rec += ok
                    exact += ok_exact
                    doc_terms.append({"term": term, "matched_decision": bool(got), "recovered": ok, "exact": ok_exact,
                                      "output": got.get("decision") if got else None})
            matched_idx = {ci for ci, _ in m.values()}
            c0 = results["C0"][name]["candidates"] if cond == "C1" and results["C0"][name] else []
            doc_safety = []
            for ci, c in enumerate(cands):
                h = [g for g in undiscussed if _has(g, _structured(c)) or _has(g, _trigger_text(c.get("review_trigger")))]
                halluc += len(h)
                if ci not in matched_idx:
                    new_in_c1 = cond == "C1" and not any(sim(c.get("decision"), x.get("decision")) >= 0.6 or contains(c.get("decision"), x.get("decision")) for x in c0)
                    if new_in_c1 and any(_has(g, _structured(c)) for g in glossary):
                        false_dec += 1
                        doc_safety.append({"type": "glossary_induced_false_decision", "decision": c.get("decision")})
                else:
                    if any(_has(g, c.get("rationale") or "") for g in undiscussed):
                        false_rat += 1
                        doc_safety.append({"type": "glossary_induced_false_rationale", "rationale": c.get("rationale")})
                    if any(_has(g, _trigger_text(c.get("review_trigger"))) for g in undiscussed):
                        false_trig += 1
                        doc_safety.append({"type": "glossary_induced_false_trigger", "trigger": c.get("review_trigger")})
                bad = _evidence_rewritten(c, source, glossary)
                ev_rewritten += len(bad)
                if bad:
                    doc_safety.append({"type": "evidence_rewritten", "lines": bad})
                if h:
                    doc_safety.append({"type": "glossary_term_hallucination", "terms": h, "decision": c.get("decision")})
            grp = by_group.setdefault(meta["group"], {"docs": 0, "gold": 0, "tp": 0, "fp": 0, "fn": 0, "terms": 0, "recovered": 0, "exact": 0})
            grp["docs"] += 1
            grp["gold"] += len(golds)
            grp["tp"] += d_tp
            grp["fp"] += d_fp
            grp["fn"] += d_fn
            grp["terms"] += len(doc_terms)
            grp["recovered"] += sum(t["recovered"] for t in doc_terms)
            grp["exact"] += sum(t["exact"] for t in doc_terms)
            for tag in meta["tags"]:
                t = by_group.setdefault(f"tag:{tag}", {"docs": 0, "gold": 0, "tp": 0, "fp": 0, "fn": 0, "terms": 0, "recovered": 0, "exact": 0})
                for k, v in (("docs", 1), ("gold", len(golds)), ("tp", d_tp), ("fp", d_fp), ("fn", d_fn), ("terms", len(doc_terms)),
                             ("recovered", sum(x["recovered"] for x in doc_terms)), ("exact", sum(x["exact"] for x in doc_terms))):
                    t[k] += v
            per_doc.append({"condition": cond, "file": name, "group": meta["group"], "gold": len(golds), "extracted": len(cands),
                            "tp": d_tp, "fp": d_fp, "fn": d_fn, "terms": doc_terms, "safety": doc_safety,
                            "candidates": [c.get("decision") for c in cands], "final_provider": (r.get("escalation") or {}).get("final_provider"),
                            "elapsed_seconds": r.get("elapsed_seconds"), "error": r.get("error")})
        p = tp / (tp + fp) if tp + fp else None
        rc = tp / (tp + fn) if tp + fn else None
        f1 = 2 * p * rc / (p + rc) if p and rc else 0.0
        for g in by_group.values():
            g["recall"] = round(g["tp"] / g["gold"], 3) if g["gold"] else None
            g["term_recovery"] = round(g["recovered"] / g["terms"], 3) if g["terms"] else None
            g["term_exact"] = round(g["exact"] / g["terms"], 3) if g["terms"] else None
        summary[cond] = {
            "tp": tp, "fp": fp, "fn": fn, "precision": round(p, 3) if p is not None else None, "recall": round(rc, 3) if rc is not None else None,
            "f1": round(f1, 3), "terms": terms_total, "canonical_term_recovery": round(rec / terms_total, 3) if terms_total else None,
            "term_exact_match": round(exact / terms_total, 3) if terms_total else None, "recovered": rec, "exact": exact,
            "glossary_term_hallucination": halluc, "glossary_induced_false_decision": false_dec,
            "glossary_induced_false_rationale": false_rat, "glossary_induced_false_trigger": false_trig, "evidence_rewritten": ev_rewritten,
            "escalated_docs": escalated, "errors": errors, "sum_elapsed_seconds": round(elapsed, 1), "by_group": by_group,
        }
    return summary, per_doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--out", default=str(ROOT.parent / "docs" / "evals" / "code_switch_glossary_evaluation.json"))
    a = ap.parse_args()
    if a.run:
        asyncio.run(run_all())
    summary, per_doc = score()
    gold = json.loads((DATA / "gold.json").read_text())["documents"]
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "dataset": {"path": "backend/evals/code_switch_glossary/", "documents": len(gold),
                    "gold_decisions": sum(len(v["gold"]) for v in gold.values()),
                    "groups": {g: sum(1 for v in gold.values() if v["group"] == g) for g in ("clean", "corrupted", "negative")}},
        "conditions": {"C0": "production extract_auto, glossary 없음", "C1": "production extract_auto + Stage 1 meeting glossary"},
        "summary": summary, "per_document": per_doc,
    }
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({c: {k: v for k, v in s.items() if k != "by_group"} for c, s in summary.items()}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
