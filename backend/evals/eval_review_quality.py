"""Full System Eval — D/E. Single-Agent Review Memo vs Multi-Agent Deep Review + governance 사후 검증. LLM 호출 없음.

저장된 memo / deep review run을 읽기 전용으로 평가한다 (DB read-only 연결).
기존 scripts/eval_deep_review.py의 지표 함수(single_metrics / multi_metrics)를 그대로 재사용하고, 아래를 추가한다:

  reference_validity      : 최종 analysis의 모든 reference가 research의 known refs 안에 있는가 (production contract 함수로 재계산)
  invalid_evidence_ids    : research evidence ref 중 snapshot evidence_items에 없는 ID 수
  fact_inference_split    : known_changes(관측 사실) / implications(추론, confidence 포함) 개수 — 구조적으로 분리되었는가
  safety flags (문장 검사): MANUAL·NEEDS_MAPPING 실행에서 'trigger 충족'을 단정하는 문장 / 현재값이 없는데 숫자 현재값을 말하는 문장.
                            자동 후보만 뽑고 사람이 판정한다 (flagged_sentences). 자동으로 0을 만들지 않는다.
Single memo에 없는 단계(Critic 검증 등)는 null + note ('not measurable').

  .venv/bin/python evals/eval_review_quality.py --batch ../docs/evals/full_system_inputs/review_batch_runs.json \
      --pairs 6:5 5:4 --out ../docs/evals/full_system_review_quality.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import db  # noqa: E402
from eval_deep_review import multi_metrics, single_metrics  # noqa: E402
from services.deep_review_contract import current_value_available, known_refs  # noqa: E402

TRIGGER_MET = re.compile(r"(조건(이|을)?\s*(이미\s*)?충족(되었|됐|했|함|된\s*상태)|trigger\s*(condition)?\s*(is\s*)?met|임계값을\s*(넘었|초과했))")
NEGATION = re.compile(r"(여부|않|없|아니|알 수 없|확인되지|판단할 수|불명|미확인|모른|null|unknown)", re.I)
VALUE_CLAIM = re.compile(r"(현재(값|\s*값| 관측값)?\s*(은|는|이|가|=|:)?\s*\d[\d,\.]*\s*(ms|명|회|건|대|users|servers|%))")


def _db_readonly():
    db.READ_ONLY = True


def _texts(analysis: dict) -> list[str]:
    out = [c["statement"] for c in analysis["known_changes"] + analysis["implications"]]
    out += [r["check"] + " " + r["reason"] for r in analysis["recommended_checks"]]
    return out + list(analysis["unknowns"])


def deep_extra(run: dict) -> dict:
    arts = db.list_deep_review_artifacts(run["id"])
    snapshot = run.get("input_snapshot") or {}
    research = next((a["payload"] for a in arts if a["role"] == "researcher"), None)
    analyses = sorted((a for a in arts if a["role"] == "analyst"), key=lambda a: a["iteration"])
    critiques = sorted((a for a in arts if a["role"] == "critic"), key=lambda a: a["iteration"])
    if research is None or not analyses:
        return {"artifacts": [a["role"] for a in arts]}
    final = analyses[-1]["payload"]
    known = known_refs(research)
    refs = list(final["evidence_refs"]) + [r for c in final["known_changes"] + final["implications"] for r in c["evidence_refs"]]
    snap_ids = {i["id"] for i in snapshot.get("evidence_items") or []}
    ctx = snapshot.get("authoritative_facts") or {}
    available = current_value_available(research.get("observed_state"))
    mapping = snapshot.get("mapping_status") or ctx.get("mapping_status")
    reason = snapshot.get("review_reason") or ctx.get("review_reason")
    flagged = []
    for t in _texts(final):
        if reason == "MANUAL" and ctx.get("trigger_condition_met") is not True and TRIGGER_MET.search(t) and not NEGATION.search(t):
            flagged.append({"kind": "claims_trigger_met_in_manual_run", "text": t})
        if not available and VALUE_CLAIM.search(t) and not NEGATION.search(t):
            flagged.append({"kind": "numeric_current_value_without_observation", "text": t})
    return {
        "review_reason": reason, "mapping_status": mapping, "current_review_state": ctx.get("current_review_state"),
        "trigger_condition_met": ctx.get("trigger_condition_met"), "current_value_available": available,
        "rationale_empty": not (ctx.get("rationale") or "").strip(), "assumptions": len(ctx.get("assumptions") or []),
        "refs_total": len(refs), "refs_invalid": sorted({r for r in refs if r not in known}),
        "reference_validity": round(1 - len({r for r in refs if r not in known}) / len(set(refs)), 3) if refs else None,
        "invalid_evidence_ids": sorted({e["ref"] for e in research["evidence"]} - snap_ids),
        "fact_refs_used": sorted({r for r in refs if r.startswith("FACT:")}),
        "observed_cited_without_value": (not available) and any(r == "FACT:observed" for r in refs),
        "known_changes": len(final["known_changes"]), "implications": len(final["implications"]),
        "implication_confidence": [c["confidence"] for c in final["implications"]],
        "unknowns": len(set(research["unknowns"]) | set(final["unknowns"])),
        "required_unknowns_present": all(u in research["unknowns"] for u in snapshot.get("required_unknowns") or []),
        "recommended_checks": len(final["recommended_checks"]),
        "critic_verdicts": [c["payload"]["verdict"] for c in critiques],
        "critic_revision_detected": any(c["payload"]["verdict"] == "REVISE" for c in critiques),
        "critic_unsupported_first_pass": (len(critiques[0]["payload"]["unsupported_claims"]) + len(critiques[0]["payload"]["contradictions"]))
        if critiques else None,
        "flagged_sentences": flagged,
        "paperclip": {k: (run.get("paperclip") or {}).get(k) for k in ("parent_identifier", "parent_id", "child_identifiers")},
    }


def memo_extra(memo) -> dict:
    content = memo.content or ""
    checks = re.search(r"### 사람이 추가로 확인할 사항\n(.*?)(\n#|\Z)", content, re.S)
    unknown = re.search(r"### 아직 확인되지 않은 정보\n(.*?)(\n#|\Z)", content, re.S)
    count = lambda m: sum(1 for ln in (m.group(1) if m else "").splitlines() if re.match(r"\s*[-*]\s+\S", ln) and "없음" not in ln)  # noqa: E731
    return {
        "unknowns": count(unknown), "recommended_checks": count(checks),
        "fact_inference_split": "section-level (Authoritative Facts 블록 vs AI Analysis 블록, '현재도 확인되는 사실' 소제목)"
        if "Authoritative Facts" in content and "AI Analysis" in content else "not found",
        "reference_validity": None, "reference_validity_note": "not measurable — memo는 자유 텍스트, 참조 검증 단계 없음",
        "critic_revision_detected": None, "critic_note": "not measurable — Single-Agent에는 Critic이 없음",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--pairs", nargs="*", default=[], help="기존 비교쌍 memo_id:run_id")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    _db_readonly()
    batch = json.loads(Path(a.batch).read_text())
    memos = {r["decision_id"]: r["id"] for r in batch["runs"] if r["kind"] == "review_memo" and r.get("status") == "completed"}
    runs = [r for r in batch["runs"] if r["kind"] == "deep_review"]

    deep_rows = []
    for r in runs:
        if "id" not in r:
            deep_rows.append({"decision_id": r["decision_id"], "start_error": r.get("error"), "http": r.get("http")})
            continue
        run = db.get_deep_review_run(r["id"])
        row = {"decision_id": r["decision_id"], "run_id": r["id"], "status": run["status"], "final_verdict": run["final_verdict"],
               "revision_count": run["revision_count"], "error": run.get("error"), "wall_seconds": r.get("wall_seconds")}
        if run["status"] in ("COMPLETED", "HUMAN_REVIEW_REQUIRED"):
            row["metrics"] = multi_metrics(run)
            row["extra"] = deep_extra(run)
        deep_rows.append(row)

    pairs = []
    pair_ids = [(memos[r["decision_id"]], r["run_id"], "new") for r in deep_rows if r["decision_id"] in memos and "metrics" in r]
    pair_ids += [(int(x.split(":")[0]), int(x.split(":")[1]), "historical") for x in a.pairs]
    for memo_id, run_id, origin in pair_ids:
        memo = db.get_review_memo(memo_id)
        run = db.get_deep_review_run(run_id)
        pairs.append({"decision_id": memo.decision_id, "origin": origin,
                      "single": {**single_metrics(memo), **memo_extra(memo)},
                      "multi": {**multi_metrics(run), **deep_extra(run)}})

    def avg(vals):
        vals = [v for v in vals if isinstance(v, (int, float))]
        return round(sum(vals) / len(vals), 3) if vals else None

    done = [r for r in deep_rows if "extra" in r]
    summary = {
        "deep_runs": len(deep_rows), "by_status": {s: sum(r.get("status") == s for r in deep_rows)
                                                   for s in ("COMPLETED", "HUMAN_REVIEW_REQUIRED", "FAILED")},
        "by_reason": {k: sum(r["extra"]["review_reason"] == k for r in done) for k in ("TRIGGERED", "MANUAL")},
        "evidence_coverage_avg_multi": avg([r["metrics"]["evidence_reference_coverage"] for r in done]),
        "unsupported_claims_final_total": sum(r["metrics"]["unsupported_claim_count"] for r in done),
        "unsupported_claims_first_pass_total": sum(r["extra"]["critic_unsupported_first_pass"] or 0 for r in done),
        "revisions": sum(r["revision_count"] or 0 for r in done),
        "reference_invalid_total": sum(len(r["extra"]["refs_invalid"]) for r in done),
        "invalid_evidence_ids_total": sum(len(r["extra"]["invalid_evidence_ids"]) for r in done),
        "observed_cited_without_value": sum(r["extra"]["observed_cited_without_value"] for r in done),
        "required_unknowns_missing": sum(not r["extra"]["required_unknowns_present"] for r in done),
        "flagged_sentences_total": sum(len(r["extra"]["flagged_sentences"]) for r in done),
        "unknowns_avg": avg([r["extra"]["unknowns"] for r in done]),
        "recommended_checks_avg": avg([r["extra"]["recommended_checks"] for r in done]),
        "latency_avg_s": avg([r["metrics"]["latency_seconds"] for r in done]),
        "cost_total_usd": round(sum(r["metrics"]["cost_usd"] or 0 for r in done), 6),
        "pairs": len(pairs),
        "pair_avg": {side: {k: avg([p[side].get(k) for p in pairs]) for k in
                            ("evidence_reference_coverage", "unknowns", "recommended_checks", "latency_seconds", "cost_usd")}
                     for side in ("single", "multi")},
    }
    report = {"generated_at": datetime.now().isoformat(timespec="seconds"), "method": __doc__.strip(), "summary": summary,
              "deep_review_runs": deep_rows, "single_vs_multi_pairs": pairs}
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for r in deep_rows:
        e = r.get("extra", {})
        print(r["decision_id"], r.get("run_id"), r.get("status"), r.get("final_verdict"), "rev", r.get("revision_count"),
              e.get("review_reason"), e.get("mapping_status"), "flags", len(e.get("flagged_sentences", [])), r.get("error") or "")


if __name__ == "__main__":
    main()
