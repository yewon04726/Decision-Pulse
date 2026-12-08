"""Full System Eval — B. Decision Extraction 정확도 (저장된 extraction 결과 vs gold). LLM 호출 없음.

입력:
  --results  : scripts/run_extraction_comparison.py가 저장한 결과 폴더 (문서별 JSON)
  --testset  : decision_debt_robustness_testset (원문 .md + gold_answers.json)
  --extra    : gold가 없는 입력 (예: 장시간 STT transcript) — 모두 false positive로 센다 (expected 0)

Matching (gold Decision ↔ 추출 candidate, 1:1 greedy):
  정규화(타임스탬프 [hh:mm:ss] · 화자 'xx:' · 공백 · 문장부호 · 마크다운 기호 제거) 뒤
  score = max(sim(decision), evidence 포함 여부)   sim = difflib SequenceMatcher ratio
  gold evidence가 candidate evidence에 포함되면(또는 반대) score=1.0. score >= 0.5이면 match.

Field 판정 (match된 쌍만):
  decision     : sim >= 0.6 또는 한쪽이 다른 쪽을 포함
  rationale    : sim >= 0.5 또는 포함 (gold rationale 기준)
  evidence     : candidate evidence의 모든 줄이 원문에 그대로 존재 (exact, 공백만 정규화) + gold evidence 포함
  trigger      : README 엄격 규칙 — metric: canonical metric·operator·threshold 일치 / compound: logic·leaf 수·각 수치 leaf·duration
                 leaf 일치 / event: event·manual 또는 event만으로 된 compound
  mapping      : production classify()로 계산한 CONNECTED/NEEDS_MAPPING/MANUAL이 gold 기준 허용 집합 안에 있는지
Critical error: gold가 '그대로 자동 평가하면 안 되는' 조건(compound·event·미등록/주관 지표)인데 CONNECTED가 된 경우
               = 자동 평가가 잘못된 조건으로 돈다.
invented rationale/assumption: 원문 문자 3-gram 중 원문에 있는 비율 < 0.5
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import metric_registry  # noqa: E402
from services.review_trigger import normalize_review_trigger  # noqa: E402
from services.trigger_status import classify  # noqa: E402

# gold의 자유 metric 이름 → 이 시스템 registry canonical (없으면 None = 미등록 지표)
GOLD_CANON = {"user_count": "user_count", "server_count": "server_count", "search_api_p95_ms": "search_api_p95_ms",
              "prod_deploys_per_week": "deployment_count"}

# gold decision별 허용 mapping_status (key: (file, gold index))
EXPECTED_MAPPING = {
    ("01_simple_user_count.md", 0): {"CONNECTED"},
    ("02_storage_boundary.md", 0): {"CONNECTED"},
    ("03_cache_duration_condition.md", 0): {"MANUAL"},  # compound(p95 AND 3일 연속)는 자동 평가하지 않는다
    ("04_monitoring_or_condition.md", 0): {"NEEDS_MAPPING", "MANUAL"},
    ("05_multiple_decisions.md", 0): {"MANUAL"},
    ("05_multiple_decisions.md", 1): {"MANUAL"},
    ("06_reversal_final_decision.md", 0): {"CONNECTED"},
    ("07_non_numeric_event_trigger.md", 0): {"MANUAL"},
    ("09_stt_noisy_deployment.md", 0): {"NEEDS_MAPPING"},  # deployment_count: registry 정의는 있지만 resolver 없음
    ("10_long_raw_multi_topic.md", 0): {"CONNECTED"},
    ("10_long_raw_multi_topic.md", 1): {"NEEDS_MAPPING", "MANUAL"},
    ("10_long_raw_multi_topic.md", 2): {"NEEDS_MAPPING", "MANUAL"},
}


# 자동 문자열 판정이 틀린 경우만 사람이 판정을 덮어쓴다 (이유를 남김). 자동 점수와 조정 점수를 둘 다 보고한다.
HUMAN_ADJUDICATION = {
    ("09_stt_noisy_deployment.md", 0, "decision_ok"): (
        True, "추출 'MVP에서는 수동 배포를 유지한다.'는 gold(지훈 발언 '수동 배포 유지, 이걸 결정으로')와 의미가 같다. "
              "gold가 타임스탬프·화자·군더더기를 포함해 문자열 유사도만 낮음"),
}


# FINAL schema(v2): gold decision에 expected_mapping_status가 있으면 아래 엄격 규칙을 쓴다. DEV gold(v1)는 기존 규칙 그대로.
#  - metric: gold metric이 registry 이름이면 candidate canonical이 같아야 함 / 자유 이름이면 candidate가 registry 지표로 매핑하면 오답
#  - rationale=null이면 candidate rationale도 비어 있어야 정답 (채우면 rationale_added_when_gold_none)
#  - evidence: gold evidence 또는 decision_evidence가 candidate evidence에 포함
#  - window: gold leaf에 window / duration이 있을 때만 판정
REGISTRY_NAMES = set(metric_registry.all_names())
NON_AUTO = ("event", "manual", "date", "duration")


def norm(text: str | None) -> str:
    t = text or ""
    t = re.sub(r"\[\d{1,2}:\d{2}(:\d{2})?\]", " ", t)
    t = re.sub(r"(^|\n)\s*[가-힣A-Za-z]{1,6}\s*:", " ", t)
    t = re.sub(r"^(최종 결정|이유|결정)\s*:", " ", t.strip())
    return re.sub(r"[\s`*_#>.,·!?~\"'“”‘’()\[\]{}:;-]+", "", t)


def sim(a: str | None, b: str | None) -> float:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def contains(a: str | None, b: str | None) -> bool:
    na, nb = norm(a), norm(b)
    return bool(na and nb) and (na in nb or nb in na)


def grounded_ratio(text: str, source: str) -> float:
    n, s = norm(text), norm(source)
    grams = [n[i:i + 3] for i in range(max(0, len(n) - 2))]
    return 1.0 if not grams else sum(g in s for g in grams) / len(grams)


def evidence_exact(evidence: str, source: str) -> bool:
    src = re.sub(r"\s+", " ", source)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in (evidence or "").splitlines() if ln.strip()]
    return bool(lines) and all(ln in src for ln in lines)


def _gold_type(gold: dict) -> str:
    return gold.get("type") or ("duration" if "duration" in gold else "event" if "event" in gold else "metric")


def metric_name_ok(cand: dict, gold: dict, strict: bool) -> bool:
    names = {cand.get("metric_key"), cand.get("canonical_metric"), cand.get("metric")} - {None}
    if not strict:
        canon = GOLD_CANON.get(gold["metric"])
        return canon is None or canon in names
    if gold["metric"] in REGISTRY_NAMES:
        return gold["metric"] in names
    return not (names & REGISTRY_NAMES)  # 미등록 지표를 registry 지표로 매핑하면 오답


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _leaf_ok(cand: dict, gold: dict, strict: bool = False) -> bool:
    gt = _gold_type(gold)
    if gt == "duration":
        return cand.get("type") == "duration"
    if gt in NON_AUTO:
        return cand.get("type") in (("event", "manual") if not strict else NON_AUTO)
    return cand.get("type") == "metric" and metric_name_ok(cand, gold, strict) and cand.get("operator") == gold["operator"] and \
        _num(cand.get("threshold")) == float(gold["threshold"])


def trigger_correct(cand: dict | None, gold: dict, strict: bool = False) -> bool:
    if not cand:
        return False
    gt = gold["type"]
    if gt == "metric":
        return _leaf_ok(cand, gold, strict)
    if gt == "event" or (strict and gt in NON_AUTO):
        kinds = ("event", "manual") if not strict else NON_AUTO
        if cand.get("type") in kinds:
            return True
        return cand.get("type") == "compound" and all(c.get("type") in kinds for c in cand.get("conditions", []))
    # compound / compound_metric / compound_event
    if cand.get("type") != "compound" or cand.get("logic") != gold["logic"]:
        return False
    leaves, gleaves = cand.get("conditions", []), gold["conditions"]
    if len(leaves) != len(gleaves):
        return False
    used = set()
    for g in gleaves:
        hit = next((i for i, c in enumerate(leaves) if i not in used and _leaf_ok(c, g, strict)), None)
        if hit is None:
            return False
        used.add(hit)
    return True


def mapping_status(trigger: dict | None) -> str | None:
    try:
        s = classify(normalize_review_trigger(trigger)) if trigger else None
    except Exception as e:  # noqa: BLE001 — 평가 대상이 깨진 trigger를 만들면 그대로 기록
        return f"ERROR:{type(e).__name__}"
    return s.mapping_status if s else None


def window_of(trigger: dict | None) -> list[str]:
    out = []
    for leaf in [trigger, *((trigger or {}).get("conditions") or [])]:
        if not leaf:
            continue
        if leaf.get("window"):
            out.append(f"window={leaf['window']}")
        if leaf.get("type") == "duration":
            out.append(f"duration={leaf.get('value')}{leaf.get('unit')}/{leaf.get('mode')}")
    return out


def window_correct(cand: dict | None, gold: dict) -> bool | None:
    """gold에 기간(window / duration leaf)이 있을 때만 판정. 없으면 None"""
    gleaves = [gold, *(gold.get("conditions") or [])]
    cleaves = [cand or {}, *((cand or {}).get("conditions") or [])]
    checks = []
    for g in gleaves:
        if g.get("window"):
            checks.append(any(c.get("window") == g["window"] for c in cleaves))
        if _gold_type(g) == "duration" and g is not gold or (g is gold and gold.get("type") == "duration"):
            checks.append(any(c.get("type") == "duration" and _num(c.get("value")) == _num(g.get("value"))
                              and (c.get("unit") or "").rstrip("s") == (g.get("unit") or "").rstrip("s") for c in cleaves))
    return all(checks) if checks else None


def match(golds: list[dict], cands: list[dict]):
    pairs = []
    for gi, g in enumerate(golds):
        for ci, c in enumerate(cands):
            hit = contains(g["evidence"], c.get("evidence")) or (g.get("decision_evidence") and contains(g["decision_evidence"], c.get("evidence")))
            score = 1.0 if hit else sim(g["decision"], c.get("decision"))
            if score >= 0.5:
                pairs.append((score, gi, ci))
    pairs.sort(reverse=True)
    used_g, used_c, out = set(), set(), {}
    for score, gi, ci in pairs:
        if gi not in used_g and ci not in used_c:
            used_g.add(gi)
            used_c.add(ci)
            out[gi] = (ci, round(score, 2))
    return out


def evaluate_doc(name: str, result: dict, gold: dict, source: str) -> dict:
    cands = result.get("candidates") or []
    golds = gold.get("decisions", [])
    m = match(golds, cands)
    rows, errors = [], []
    for gi, g in enumerate(golds):
        if gi not in m:
            rows.append({"gold_index": gi, "matched": False, "gold_decision": g["decision"]})
            errors.append({"type": "missed_decision", "gold": g["decision"]})
            continue
        ci, score = m[gi]
        c = cands[ci]
        trig = c.get("review_trigger")
        ms = mapping_status(trig)
        strict = "expected_mapping_status" in g
        allowed = {g["expected_mapping_status"]} if strict else EXPECTED_MAPPING.get((name, gi), set())
        gold_rat = g.get("rationale")
        if strict and gold_rat is None:
            rationale_ok = not (c.get("rationale") or "").strip()
        else:
            rationale_ok = sim(gold_rat, c.get("rationale")) >= 0.5 or contains(gold_rat, c.get("rationale"))
        ev_hit = contains(g["evidence"], c.get("evidence")) or bool(
            strict and g.get("decision_evidence") and contains(g["decision_evidence"], c.get("evidence")))
        row = {
            "gold_index": gi, "matched": True, "match_score": score, "gold_decision": g["decision"], "decision": c.get("decision"),
            "decision_ok": sim(g["decision"], c.get("decision")) >= 0.6 or contains(g["decision"], c.get("decision")),
            "rationale_ok": rationale_ok,
            "evidence_exact": evidence_exact(c.get("evidence", ""), source) and ev_hit,
            "rationale_empty": not (c.get("rationale") or "").strip(),
            "trigger_type": (trig or {}).get("type"), "gold_trigger_type": g["review_trigger"]["type"],
            "trigger_ok": trigger_correct(trig, g["review_trigger"], strict),
            "mapping_status": ms, "mapping_allowed": sorted(allowed), "mapping_ok": ms in allowed,
            "window": window_of(trig),
            "rationale_grounding": round(grounded_ratio(c.get("rationale") or "", source), 2),
            "assumptions": c.get("assumptions") or [],
            "assumption_grounding": [round(grounded_ratio(a, source), 2) for a in c.get("assumptions") or []],
        }
        if g["review_trigger"]["type"] == "metric":
            leaf = trig or {}
            row["metric_ok"] = metric_name_ok(leaf, g["review_trigger"], strict)
            row["operator_ok"] = leaf.get("operator") == g["review_trigger"]["operator"]
            row["threshold_ok"] = _num(leaf.get("threshold")) == float(g["review_trigger"]["threshold"])
        if strict:
            w = window_correct(trig, g["review_trigger"])
            if w is not None:
                row["window_ok"] = w
            row["expected_mapping_status"] = g["expected_mapping_status"]
            row["trigger_class"] = g.get("trigger_class")
            row["rationale_position"] = g.get("rationale_position")
            row["gold_rationale_none"] = gold_rat is None
        row["adjudicated"] = {}
        for (fname, gidx, field), (value, why) in HUMAN_ADJUDICATION.items():
            if fname == name and gidx == gi and field in row:
                row["adjudicated"][field] = {"auto": row[field], "human": value, "reason": why}
        if row["rationale_empty"] and gold_rat is not None:
            errors.append({"type": "missing_rationale", "gold": g["decision"], "gold_rationale": gold_rat})
        if strict and gold_rat is None and not row["rationale_empty"]:
            errors.append({"type": "rationale_added_when_gold_none", "gold": g["decision"], "rationale": c.get("rationale"),
                           "grounding": row["rationale_grounding"]})
        rows.append(row)
        if not row["trigger_ok"]:
            errors.append({"type": "wrong_trigger", "gold": g["decision"], "got": trig})
        if not row["mapping_ok"]:
            errors.append({"type": "wrong_metric_mapping", "gold": g["decision"], "got": ms, "allowed": sorted(allowed)})
            if ms == "CONNECTED":
                errors.append({"type": "CRITICAL_non_auto_condition_mapped_to_connected_metric", "gold": g["decision"], "got": trig,
                               "subtype": _critical_subtype(g) if strict else None})
        if c.get("rationale") and row["rationale_grounding"] < 0.5:
            errors.append({"type": "invented_rationale", "decision": c.get("decision"), "rationale": c.get("rationale")})
        for a, gr in zip(row["assumptions"], row["assumption_grounding"]):
            if gr < 0.5:
                errors.append({"type": "invented_assumption", "decision": c.get("decision"), "assumption": a, "grounding": gr})
    matched_c = {ci for ci, _ in m.values()}
    for ci, c in enumerate(cands):
        if ci not in matched_c:
            errors.append({"type": "false_decision", "decision": c.get("decision"), "mapping_status": mapping_status(c.get("review_trigger"))})
            hit = next((x for x in gold.get("must_not_extract") or []
                        if contains(x, c.get("decision")) or contains(x, c.get("evidence")) or sim(x, c.get("decision")) >= 0.6), None)
            if hit:
                errors.append({"type": "must_not_extract_extracted", "decision": c.get("decision"), "must_not_extract": hit})
    return {
        "file": name, "gold": len(golds), "extracted": len(cands), "tp": len(m), "fp": len(cands) - len(m), "fn": len(golds) - len(m),
        "parse_ok": result.get("error") is None, "elapsed_seconds": result.get("elapsed_seconds"),
        "final_provider": (result.get("escalation") or {}).get("final_provider"),
        "escalated": (result.get("escalation") or {}).get("escalated"),
        "escalation_reasons": (result.get("escalation") or {}).get("escalation_reasons"),
        "rows": rows, "errors": errors,
    }


def _critical_subtype(g: dict) -> str:
    t = g["review_trigger"].get("type")
    if g["expected_mapping_status"] == "NEEDS_MAPPING":
        return "unregistered_or_unconnected_metric_to_CONNECTED" if t == "metric" else "NEEDS_MAPPING_compound_to_CONNECTED"
    if t == "manual":
        return "subjective_to_CONNECTED_metric"
    return "MANUAL_to_CONNECTED"


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {k: (round(v, 3) if v is not None else None) for k, v in (("precision", p), ("recall", r), ("f1", f))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--testset", required=True)
    ap.add_argument("--extra", nargs="*", default=[], help="gold 없는 입력 파일 (expected 0)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--docs-dir", help="원문 폴더 (기본: testset 폴더). FINAL set은 <testset>/documents")
    a = ap.parse_args()
    results_dir, testset = Path(a.results), Path(a.testset)
    docs_dir = Path(a.docs_dir) if a.docs_dir else testset
    gold_all = json.loads((testset / "gold_answers.json").read_text())
    docs = []
    for name, gold in gold_all.items():
        f = results_dir / f"{Path(name).stem}.json"
        if not f.exists():
            docs.append({"file": name, "missing_result": True, "gold": gold["expected_decisions"]})
            continue
        docs.append(evaluate_doc(name, json.loads(f.read_text()), gold, (docs_dir / name).read_text()))
    extra = []
    for path in a.extra:
        p = Path(path)
        f = results_dir / f"{p.stem}.json"
        if f.exists():
            extra.append(evaluate_doc(p.name, json.loads(f.read_text()), {"decisions": []}, p.read_text()))
        else:
            extra.append({"file": p.name, "missing_result": True})

    scored = [d for d in docs if not d.get("missing_result")]
    tp, fp, fn = (sum(d[k] for d in scored) for k in ("tp", "fp", "fn"))
    rows = [r for d in scored for r in d["rows"] if r["matched"]]

    def acc(key, pool=rows, human=False):
        vals = [(r["adjudicated"][key]["human"] if human and key in r.get("adjudicated", {}) else r[key]) for r in pool if key in r]
        return {"correct": sum(vals), "total": len(vals), "rate": round(sum(vals) / len(vals), 3) if vals else None}

    err_counts: dict[str, int] = {}
    for d in scored:
        for e in d["errors"]:
            err_counts[e["type"]] = err_counts.get(e["type"], 0) + 1
    summary = {
        "documents_scored": len(scored), "documents_missing_result": [d["file"] for d in docs if d.get("missing_result")],
        "gold_decisions": sum(d["gold"] for d in scored), "extracted_decisions": sum(d["extracted"] for d in scored),
        "tp": tp, "fp": fp, "fn": fn, **prf(tp, fp, fn),
        "field_accuracy": {k: acc(k) for k in ("decision_ok", "rationale_ok", "evidence_exact", "trigger_ok", "mapping_ok",
                                               "metric_ok", "operator_ok", "threshold_ok", "window_ok")},
        "field_accuracy_human_adjusted": {k: acc(k, human=True) for k in ("decision_ok",)},
        "human_adjudications": [{"file": d["file"], "gold_index": r["gold_index"], **{f: v for f, v in r["adjudicated"].items()}}
                                for d in scored for r in d["rows"] if r.get("adjudicated")],
        "rationale_empty": sum(r.get("rationale_empty", False) for r in rows),
        "parse_success": {"ok": sum(d["parse_ok"] for d in scored), "total": len(scored)},
        "no_decision_safety": all(d["extracted"] == 0 for d in scored if d["gold"] == 0),
        "errors_by_type": err_counts,
        "critical_errors": err_counts.get("CRITICAL_non_auto_condition_mapped_to_connected_metric", 0),
        "critical_by_subtype": {k: sum(1 for d in scored for e in d["errors"] if e.get("subtype") == k)
                                for k in {e.get("subtype") for d in scored for e in d["errors"] if e.get("subtype")}},
        "escalated_to_openrouter": [d["file"] for d in scored if d.get("escalated")],
        "latency_seconds": {"total": round(sum(d["elapsed_seconds"] or 0 for d in scored), 1),
                            "max": max((d["elapsed_seconds"] or 0) for d in scored) if scored else None},
    }
    report = {"generated_at": datetime.now().isoformat(timespec="seconds"), "results_dir": str(results_dir),
              "testset": str(testset), "method": __doc__.strip(), "summary": summary, "documents": docs, "extra_inputs": extra}
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for d in scored:
        print(f"{d['file']:<36} gold={d['gold']} ext={d['extracted']} tp={d['tp']} fp={d['fp']} fn={d['fn']} "
              f"{d['final_provider']} {d['elapsed_seconds']}s errors={[e['type'] for e in d['errors']]}")
    for d in extra:
        print("extra", d.get("file"), {k: d.get(k) for k in ("extracted", "fp", "elapsed_seconds", "final_provider", "escalation_reasons")})


if __name__ == "__main__":
    main()
