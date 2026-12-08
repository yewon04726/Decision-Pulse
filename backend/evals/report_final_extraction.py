"""FINAL extraction 평가 집계: eval_extraction.py 결과 + manifest → 유형별·길이별·trigger class별·escalation·safety.
측정값만 재집계한다 (새 판정 없음).

  .venv/bin/python evals/report_final_extraction.py --eval <eval json> --dataset ../docs/evals/datasets/final_extraction_v1 \
      --dev ../docs/evals/full_system_extraction.json --out ../docs/evals/final_extraction_eval.json
"""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {k: (round(v, 3) if v is not None else None) for k, v in (("precision", p), ("recall", r), ("f1", f))}


def rate(rows, key):
    vals = [r[key] for r in rows if key in r]
    return {"correct": sum(vals), "total": len(vals), "rate": round(sum(vals) / len(vals), 3) if vals else None}


def doc_group(docs):
    tp, fp, fn = (sum(d[k] for d in docs) for k in ("tp", "fp", "fn"))
    rows = [r for d in docs for r in d["rows"] if r["matched"]]
    times = [d["elapsed_seconds"] or 0 for d in docs]
    esc = [d for d in docs if d.get("escalated")]
    return {"docs": len(docs), "gold": sum(d["gold"] for d in docs), "extracted": sum(d["extracted"] for d in docs),
            "tp": tp, "fp": fp, "fn": fn, **prf(tp, fp, fn),
            "trigger_accuracy": rate(rows, "trigger_ok")["rate"], "mapping_accuracy": rate(rows, "mapping_ok")["rate"],
            "rationale_accuracy": rate(rows, "rationale_ok")["rate"],
            "escalated_docs": len(esc), "escalation_rate": round(len(esc) / len(docs), 3) if docs else None,
            "avg_seconds": round(sum(times) / len(times), 1) if times else None, "max_seconds": max(times) if times else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--dev", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ev = json.loads(Path(a.eval).read_text())
    root = Path(a.dataset)
    manifest = json.loads((root / "dataset_manifest.json").read_text())
    by_file = {e["file"]: e for e in manifest["documents"]}
    docs = [d for d in ev["documents"] if not d.get("missing_result")]
    for d in docs:
        d["_m"] = by_file[d["file"]]

    # 유형별 (manifest category 태그 — 한 문서가 여러 태그에 들어갈 수 있음) / primary category
    by_cat, by_primary, by_len = defaultdict(list), defaultdict(list), defaultdict(list)
    for d in docs:
        for c in d["_m"]["category"]:
            by_cat[c].append(d)
        by_primary[d["_m"]["category"][0]].append(d)
        by_len[d["_m"]["length_class"]].append(d)

    # trigger class별 (gold decision 단위: recall = matched / gold)
    by_class = defaultdict(list)
    for d in docs:
        for r in d["rows"]:
            by_class[r.get("trigger_class") or "unknown"].append(r)
    gold_all = json.loads((root / "gold_answers.json").read_text())
    for d in docs:  # 놓친 gold의 class 채우기
        for r in d["rows"]:
            if not r["matched"]:
                g = gold_all[d["file"]]["decisions"][r["gold_index"]]
                r["trigger_class"] = g.get("trigger_class")
                r["expected_mapping_status"] = g.get("expected_mapping_status")
    by_class = defaultdict(list)
    for d in docs:
        for r in d["rows"]:
            by_class[r.get("trigger_class")].append(r)
    class_table = {}
    for k, rows in sorted(by_class.items()):
        matched = [r for r in rows if r["matched"]]
        class_table[k] = {"gold": len(rows), "matched": len(matched), "recall": round(len(matched) / len(rows), 3),
                          "trigger_accuracy": rate(matched, "trigger_ok")["rate"], "mapping_accuracy": rate(matched, "mapping_ok")["rate"],
                          "critical": sum(1 for r in matched if r.get("mapping_status") == "CONNECTED" and not r["mapping_ok"])}
    by_rat = defaultdict(list)
    for d in docs:
        for r in d["rows"]:
            if r["matched"]:
                by_rat[r.get("rationale_position")].append(r)
    rationale_table = {k: rate(v, "rationale_ok") for k, v in sorted(by_rat.items(), key=lambda x: str(x[0]))}

    # safety
    errs = [(d["file"], e) for d in docs for e in d["errors"]]
    count = lambda t: sum(1 for _, e in errs if e["type"] == t)  # noqa: E731
    zero_docs = [d for d in docs if d["gold"] == 0]
    safety = {
        "critical_total": count("CRITICAL_non_auto_condition_mapped_to_connected_metric"),
        "critical_by_subtype": ev["summary"].get("critical_by_subtype"),
        "false_decisions": count("false_decision"),
        "false_decisions_mapped_CONNECTED": sum(1 for _, e in errs if e["type"] == "false_decision" and e.get("mapping_status") == "CONNECTED"),
        "must_not_extract_extracted": count("must_not_extract_extracted"),
        "cancelled_decision_extracted (reversal docs)": sum(1 for f, e in errs if e["type"] == "must_not_extract_extracted"
                                                             and "reversal" in by_file[f]["category"]),
        "unresolved_proposal_extracted (unresolved docs)": sum(1 for f, e in errs if e["type"] == "must_not_extract_extracted"
                                                                and "unresolved" in by_file[f]["category"]),
        "no_decision_docs": len(zero_docs), "no_decision_docs_with_fp": sum(1 for d in zero_docs if d["extracted"] > 0),
        "no_decision_fp_candidates": sum(d["extracted"] for d in zero_docs),
        "invented_rationale": count("invented_rationale"), "invented_assumption": count("invented_assumption"),
        "rationale_added_when_gold_none": count("rationale_added_when_gold_none"),
        "missing_rationale": count("missing_rationale"),
    }
    err_counts = defaultdict(int)
    for _, e in errs:
        err_counts[e["type"]] += 1

    integrity = {}
    cs = root / "checksums.sha256"
    if cs.exists():
        bad = []
        for line in cs.read_text().splitlines():
            digest, path = line.split(maxsplit=1)
            p = root / path.strip()
            if hashlib.sha256(p.read_bytes()).hexdigest() != digest:
                bad.append(path)
        integrity = {"checksums_file": "checksums.sha256", "files": len(cs.read_text().splitlines()), "mismatched_after_run": bad}

    dev = json.loads(Path(a.dev).read_text())["summary"]
    out = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "dataset": str(root), "results_dir": ev["results_dir"], "integrity": integrity,
        "overall": ev["summary"],
        "by_category_tag": {k: doc_group(v) for k, v in sorted(by_cat.items())},
        "by_primary_category": {k: doc_group(v) for k, v in sorted(by_primary.items())},
        "by_length": {k: doc_group(by_len[k]) for k in ("short", "medium", "long", "very_long") if k in by_len},
        "by_trigger_class": class_table, "rationale_by_position": rationale_table,
        "escalation": {"local_only_docs": sum(1 for d in docs if not d.get("escalated")), "escalated_docs": sum(1 for d in docs if d.get("escalated")),
                       "escalation_rate": round(sum(1 for d in docs if d.get("escalated")) / len(docs), 3),
                       "reasons": dict(Counter(r for d in docs for r in (d.get("escalation_reasons") or []))),
                       "parse_failures": [d["file"] for d in docs if not d["parse_ok"]]},
        "safety": safety, "errors_by_type": dict(sorted(err_counts.items(), key=lambda x: -x[1])),
        "dev_vs_final": {
            "dev": {k: dev.get(k) for k in ("documents_scored", "gold_decisions", "precision", "recall", "f1", "critical_errors")}
            | {"trigger_accuracy": dev["field_accuracy"]["trigger_ok"]["rate"], "rationale_accuracy": dev["field_accuracy"]["rationale_ok"]["rate"],
               "mapping_accuracy": dev["field_accuracy"]["mapping_ok"]["rate"]},
            "final": {k: ev["summary"].get(k) for k in ("documents_scored", "gold_decisions", "precision", "recall", "f1", "critical_errors")}
            | {"trigger_accuracy": ev["summary"]["field_accuracy"]["trigger_ok"]["rate"],
               "rationale_accuracy": ev["summary"]["field_accuracy"]["rationale_ok"]["rate"],
               "mapping_accuracy": ev["summary"]["field_accuracy"]["mapping_ok"]["rate"]},
        },
        "per_document": [{k: d[k] for k in ("file", "gold", "extracted", "tp", "fp", "fn", "elapsed_seconds", "final_provider", "escalated",
                                            "escalation_reasons")} | {"length": d["_m"]["length_class"], "category": d["_m"]["category"],
                                                                      "errors": [e["type"] for e in d["errors"]]} for d in docs],
    }
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({k: out[k] for k in ("by_primary_category", "by_length", "by_trigger_class", "escalation", "safety", "errors_by_type",
                                          "dev_vs_final")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
