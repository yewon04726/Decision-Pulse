"""FINAL extraction set 무결성 검사 (평가 실행 전, freeze 전에 실행). LLM 호출 없음.

  .venv/bin/python evals/validate_final_dataset.py ../docs/evals/datasets/final_extraction_v1        # 40문서
  .venv/bin/python evals/validate_final_dataset.py ../docs/evals/datasets/final_extraction_v2 20     # v2 holdout

확인: 문서 수 / 파일명 중복 / gold·manifest·문서 1:1 / 모든 인용 문자열이 원문 한 줄 안에 존재 / decision count 일치 /
      trigger schema / expected_mapping_status가 production 정책(아래)과 일치 / 길이 class 범위.
production 정책 (services/trigger_status.classify와 같은 규칙을 gold 쪽에서 독립적으로 계산해 대조):
  연결 지표(user_count·search_api_p95_ms·server_count) 단일 비교 → CONNECTED, 그 밖의 측정 지표 → NEEDS_MAPPING,
  manual/event/date/duration → MANUAL, compound → 연결 안 된 측정 leaf가 하나라도 있으면 NEEDS_MAPPING, 아니면 MANUAL.
"""

import json
import sys
from collections import Counter
from pathlib import Path

CONNECTED = {"user_count", "search_api_p95_ms", "server_count"}
OPS = {">", ">=", "<", "<=", "==", "!="}
LENGTH = {"short": (300, 700), "medium": (1000, 2500), "long": (3000, 6000), "very_long": (7000, 10 ** 9)}
TYPES = {"metric", "manual", "event", "date", "duration", "compound"}
QUOTED = ("decision", "rationale", "evidence", "decision_evidence")


def leaf_type(leaf: dict) -> str:
    return leaf.get("type") or ("duration" if "duration" in leaf else "event" if "event" in leaf else "metric")


def expected_status(t: dict) -> str:
    kind = t["type"]
    if kind == "metric":
        return "CONNECTED" if t["metric"] in CONNECTED else "NEEDS_MAPPING"
    if kind == "compound":
        measurable = [c for c in t["conditions"] if leaf_type(c) == "metric"]
        return "NEEDS_MAPPING" if any(c["metric"] not in CONNECTED for c in measurable) else "MANUAL"
    return "MANUAL"


def check_trigger(t: dict, where: str, problems: list):
    if t.get("type") not in TYPES:
        problems.append(f"{where}: unknown trigger type {t.get('type')}")
        return
    leaves = t["conditions"] if t["type"] == "compound" else [t]
    if t["type"] == "compound" and (t.get("logic") not in ("AND", "OR") or len(leaves) < 2):
        problems.append(f"{where}: compound needs logic AND/OR and >=2 conditions")
    for leaf in leaves:
        if leaf_type(leaf) == "metric":
            if leaf.get("operator") not in OPS or not isinstance(leaf.get("threshold"), (int, float)) or not leaf.get("metric"):
                problems.append(f"{where}: bad metric leaf {leaf}")
            if leaf.get("metric") in CONNECTED and leaf.get("window"):
                problems.append(f"{where}: connected metric with window (brief 위반 — production은 window 무시하고 CONNECTED)")


def main(root: Path, expected_docs: int = 40) -> int:
    docs_dir = root / "documents"
    gold = json.loads((root / "gold_answers.json").read_text())
    manifest = json.loads((root / "dataset_manifest.json").read_text())
    entries = manifest["documents"]
    files = sorted(p.name for p in docs_dir.glob("*.md"))
    problems = []
    if len(files) != expected_docs:
        problems.append(f"documents: {len(files)} != {expected_docs}")
    if len(set(files)) != len(files):
        problems.append("duplicate file names")
    if set(gold) != set(files):
        problems.append(f"gold/file mismatch: missing gold {sorted(set(files) - set(gold))}, gold without file {sorted(set(gold) - set(files))}")
    mf = [e["file"] for e in entries]
    if sorted(mf) != files or len(set(mf)) != len(mf):
        problems.append("manifest/file mismatch")
    stats = Counter()
    for name in files:
        text = (docs_dir / name).read_text()
        lines = text.splitlines()
        g = gold.get(name, {})
        e = next((x for x in entries if x["file"] == name), {})

        def on_line(s):
            return any(s in ln for ln in lines)

        n = len(text)
        lo, hi = LENGTH.get(e.get("length_class"), (0, 0))
        if not lo <= n <= hi:
            problems.append(f"{name}: {n} chars outside {e.get('length_class')} {lo}-{hi}")
        decs = g.get("decisions", [])
        if g.get("expected_decisions") != len(decs) or e.get("gold_decision_count") != len(decs):
            problems.append(f"{name}: decision count mismatch gold={g.get('expected_decisions')} list={len(decs)} manifest={e.get('gold_decision_count')}")
        for i, d in enumerate(decs):
            where = f"{name}#{i}"
            for k in QUOTED:
                v = d.get(k)
                if k == "rationale" and v is None:
                    if d.get("rationale_position") != "none":
                        problems.append(f"{where}: rationale null but position {d.get('rationale_position')}")
                    continue
                if not isinstance(v, str) or not v.strip() or "\n" in v or not on_line(v):
                    problems.append(f"{where}: {k} not found verbatim on one line: {str(v)[:60]}")
            check_trigger(d["review_trigger"], where, problems)
            exp = expected_status(d["review_trigger"])
            if d.get("expected_mapping_status") != exp:
                problems.append(f"{where}: expected_mapping_status {d.get('expected_mapping_status')} but policy gives {exp}")
            stats[f"status:{exp}"] += 1
            stats[f"class:{d.get('trigger_class')}"] += 1
            stats[f"rationale:{d.get('rationale_position')}"] += 1
        for x in g.get("must_not_extract") or []:
            if not on_line(x):
                problems.append(f"{name}: must_not_extract not found verbatim: {x[:60]}")
        if not decs and len(g.get("must_not_extract") or []) < 2:
            problems.append(f"{name}: zero-decision doc needs >=2 must_not_extract")
        stats["gold"] += len(decs)
        stats[f"length:{e.get('length_class')}"] += 1
    print(json.dumps({"documents": len(files), "stats": dict(sorted(stats.items())), "problems": problems}, ensure_ascii=False, indent=1))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 40))
