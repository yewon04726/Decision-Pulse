"""Full System Eval — 영역별 결과 파일을 합쳐 docs/evals/full_system_eval.json을 만든다 (측정값만 옮김, 새 수치 생성 없음).

  .venv/bin/python evals/build_full_system_eval.py
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT.parent / "docs" / "evals"
INP = EV / "full_system_inputs"


def load(p: Path):
    return json.loads(p.read_text()) if p.exists() else None


def stt():
    c = sqlite3.connect(f"file:{ROOT / 'decision_debt.db'}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    rows = []
    for r in c.execute("SELECT a.*, s.content FROM source_audio a JOIN sources s ON s.id = a.source_id ORDER BY a.uploaded_at"):
        seg = json.loads(r["segments_json"] or "[]")
        lines = [ln for ln in r["content"].splitlines() if ln.strip()]
        ts = [ln for ln in lines if ln.startswith("[")]
        rows.append({
            "source_id": r["source_id"], "file": r["original_filename"], "audio_duration_sec": r["duration_seconds"],
            "stt_success": r["transcription_status"] == "ready", "processing_time_sec": r["transcription_seconds"], "rtf": r["rtf"],
            "segments": r["segments"], "last_segment_end_sec": seg[-1]["end_ms"] / 1000 if seg else None,
            "last_timestamp": ts[-1][1:9] if ts else None, "timestamped_lines": f"{len(ts)}/{len(lines)}",
            "timestamps_monotonic": all(seg[i]["start_ms"] <= seg[i + 1]["start_ms"] for i in range(len(seg) - 1)),
            "transcript_nonempty": bool(r["content"].strip()), "transcript_chars": len(r["content"]),
            "engine": f"{r['transcription_engine']} {r['transcription_model']}", "error": r["error"],
            "candidate_count_in_db": c.execute("SELECT COUNT(*) FROM candidates WHERE source_id = ?", (r["source_id"],)).fetchone()[0],
        })
    return rows


def db_unchanged():
    before = load(INP / "db_snapshot_before.json")
    after = load(INP / "db_snapshot_after.json")
    if not before or not after:
        return None
    keys = ("decisions", "review_events", "candidates", "review_state_status")
    return {"before": before, "after": after, "unchanged": {k: before[k] == after[k] for k in keys}}


def main():
    ext = load(EV / "full_system_extraction.json")
    hist = load(EV / "full_system_extraction_historical_openrouter_20261103.json")
    trig = load(EV / "full_system_trigger_monitor.json")
    rq = load(EV / "full_system_review_quality.json")
    audit = load(EV / "full_system_paperclip_audit.json")
    reg = load(INP / "regression.json")
    long_extra = next((d for d in (ext or {}).get("extra_inputs", []) if d.get("file", "").startswith("S000007")), None)
    out = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "files": {k: f"docs/evals/{v}" for k, v in {
            "extraction": "full_system_extraction.json", "extraction_historical": "full_system_extraction_historical_openrouter_20261103.json",
            "trigger_monitor": "full_system_trigger_monitor.json", "review_quality": "full_system_review_quality.json",
            "paperclip_audit": "full_system_paperclip_audit.json"}.items()},
        "A_stt": {"sources": stt(), "long_audio_extraction": long_extra and {k: long_extra.get(k) for k in (
            "extracted", "fp", "elapsed_seconds", "final_provider", "escalated", "escalation_reasons")}},
        "B_extraction": ext and ext["summary"], "B_extraction_historical_openrouter_20261103": hist and hist["summary"],
        "C_trigger_monitor": trig and {k: trig[k] for k in ("classification_summary", "boundary_summary", "unknown_summary")} | {
            "monitor_checks": trig["monitor"]["checks"], "monitor_review_due_events": trig["monitor"]["review_due_events_total"],
            "monitor_telegram_calls": trig["monitor"]["telegram_total"]},
        "D_review_quality": rq and rq["summary"],
        "E_governance_live": audit and {k: audit[k] for k in ("agents", "budget_policies", "budget_active_incidents", "agent_runs_total",
                                                              "agent_run_overlaps")} | {
            "runs": [{k: r[k] for k in ("deep_review_run", "decision_id", "status", "revision_count", "paperclip_parent", "tickets",
                                        "order_ok", "revision_cap_ok")} for r in audit["runs"]]},
        "F_regression": reg,
        "decision_db_unchanged": db_unchanged(),
    }
    (EV / "full_system_eval.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print("saved", EV / "full_system_eval.json")


if __name__ == "__main__":
    main()
