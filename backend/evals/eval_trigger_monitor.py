"""Full System Eval — C. Trigger Mapping & Review Monitor (deterministic, LLM 없음).

실제 DB를 건드리지 않는다: 임시 SQLite + 가짜 check_metric + Telegram 발송 함수 가로채기.
production 코드(trigger_status.classify, review.to_view, review_monitor.check_project)를 그대로 호출한다.

실행 (backend 폴더에서):
  .venv/bin/python evals/eval_trigger_monitor.py --out ../docs/evals/full_system_trigger_monitor.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402
from schemas import Decision, Metric  # noqa: E402
from services import metrics as metric_service  # noqa: E402
from services import review_monitor  # noqa: E402
from services.review import to_view  # noqa: E402
from services.review_trigger import normalize_review_trigger  # noqa: E402
from services.trigger_status import classify  # noqa: E402

PID = 1
UNITS = {"user_count": "users", "search_api_p95_ms": "ms", "server_count": "servers"}

# (decision id, trigger, 기대 mapping_status)
DECISIONS = [
    ("EV-USERS-GT-1000", {"type": "metric", "metric": "user_count", "operator": ">", "threshold": 1000}, "CONNECTED"),
    ("EV-P95-GT-800", {"type": "metric", "metric": "search_api_p95_ms", "operator": ">", "threshold": 800}, "CONNECTED"),
    ("EV-SERVERS-GTE-2", {"type": "metric", "metric": "server_count", "operator": ">=", "threshold": 2}, "CONNECTED"),
    ("EV-SERVERS-GT-2", {"type": "metric", "metric": "server_count", "operator": ">", "threshold": 2}, "CONNECTED"),
    ("EV-DEPLOY-NEEDS-MAPPING", {
        "type": "metric", "raw_metric": "프로덕션 배포 횟수", "metric_key": None, "operator": ">", "threshold": 5, "unit": "회",
        "needs_mapping": True, "raw_condition": "프로덕션 배포가 일주일에 5회를 넘으면 자동 배포를 다시 검토"}, "NEEDS_MAPPING"),
    ("EV-UNREGISTERED-NEEDS-MAPPING", {"type": "metric", "raw_metric": "결제 실패 건수", "operator": ">", "threshold": 3},
     "NEEDS_MAPPING"),
    ("EV-MANUAL", {"type": "manual", "description": "고객 불만이 많아지면 다시 검토"}, "MANUAL"),
    ("EV-EVENT", {"type": "event", "description": "첫 유료 기업 고객이 SSO를 요구하면 다시 검토"}, "MANUAL"),
    ("EV-SUBJECTIVE", {"type": "metric", "raw_metric": "고객 불만", "operator": ">", "threshold": 10}, "MANUAL"),
    ("EV-COMPOUND-DURATION", {"type": "compound", "logic": "AND", "conditions": [
        {"type": "metric", "metric": "search_api_p95_ms", "operator": ">", "threshold": 800},
        {"type": "duration", "value": 3, "unit": "day"}]}, "MANUAL"),
]

# boundary: (metric, decision, [(value, 기대 display_status)])
BOUNDARIES = [
    ("user_count", "EV-USERS-GT-1000", [(999, "ACTIVE"), (1000, "ACTIVE"), (1001, "REVIEW_DUE")]),
    ("search_api_p95_ms", "EV-P95-GT-800", [(799, "ACTIVE"), (800, "ACTIVE"), (801, "REVIEW_DUE")]),
    ("server_count", "EV-SERVERS-GTE-2", [(1, "ACTIVE"), (2, "REVIEW_DUE"), (3, "REVIEW_DUE")]),
    ("server_count", "EV-SERVERS-GT-2", [(1, "ACTIVE"), (2, "ACTIVE"), (3, "REVIEW_DUE")]),
]

BASE = {"user_count": 900, "search_api_p95_ms": 500, "server_count": 1}


def _decision(did, trigger):
    return Decision(id=did, project_id=PID, topic="eval", title=did, decision="d", rationale="r", assumptions=[],
                    review_trigger=trigger, status="active", origin="review_approved", human_verified=True, evidence=[],
                    created_at="2026-12-02", updated_at="2026-12-02", history=[])


def _reading(name, value):
    return Metric(metric_name=name, value=value, unit=UNITS[name], source="eval:fake", observed_at="2026-12-02T00:00:00+00:00")


def classification_cases():
    rows = []
    for did, trig, expected in DECISIONS:
        s = classify(normalize_review_trigger(trig))
        rows.append({"decision": did, "expected": expected, "actual": s.mapping_status if s else None,
                     "pass": (s.mapping_status if s else None) == expected})
    return rows


def boundary_cases():
    rows = []
    by_id = {d: t for d, t, _ in DECISIONS}
    for metric, did, points in BOUNDARIES:
        d = _decision(did, by_id[did])
        for value, expected in points:
            v = to_view(d, {metric: _reading(metric, value)}, {})
            rows.append({"decision": did, "metric": metric, "value": value, "expected": expected,
                         "actual": v.display_status, "pass": v.display_status == expected})
    return rows


def unknown_cases():
    """UNKNOWN은 CONNECTED + 실제 read 실패일 때만"""
    by_id = {d: t for d, t, _ in DECISIONS}
    err = metric_service.MetricError("unavailable", "check_metric 서버 꺼짐 (eval)")
    cases = [
        ("CONNECTED + read failure", "EV-USERS-GT-1000", {"user_count": err}, "UNKNOWN"),
        ("CONNECTED + project has no metric source", "EV-USERS-GT-1000",
         {"user_count": metric_service.MetricError("not_connected", "Metric not connected")}, "ACTIVE"),
        ("NEEDS_MAPPING + metric source down", "EV-DEPLOY-NEEDS-MAPPING", {"user_count": err}, "ACTIVE"),
        ("MANUAL + metric source down", "EV-MANUAL", {"user_count": err}, "ACTIVE"),
    ]
    rows = []
    for label, did, errors, expected in cases:
        v = to_view(_decision(did, by_id[did]), {}, errors)
        rows.append({"case": label, "decision": did, "expected": expected, "actual": v.display_status,
                     "mapping_status": v.trigger_status.mapping_status if v.trigger_status else None,
                     "pass": v.display_status == expected})
    return rows


def monitor_cases():
    """실제 review_monitor.check_project를 임시 DB에서 여러 사이클 돌린다"""
    tmp = tempfile.TemporaryDirectory()
    orig = (db.DB_PATH, db.READ_ONLY, metric_service.check_metrics, review_monitor._notify_review_due)
    sent: list[str] = []
    asked: list[list[str]] = []
    try:
        db.DB_PATH = Path(tmp.name) / "eval.db"
        db.READ_ONLY = False
        db.init_db()
        with db.connect() as conn:
            for did, trig, _ in DECISIONS:
                db.insert_decision(conn, _decision(did, trig))
        with sqlite3.connect(db.DB_PATH) as c:
            before = c.execute("SELECT id, review_trigger_json, status, updated_at FROM decisions ORDER BY id").fetchall()

        async def notify(decision, view):
            sent.append(decision.id)

        review_monitor._notify_review_due = notify
        state = {"values": dict(BASE), "fail": False}

        async def check(_project, names):
            asked.append(sorted(names))
            if state["fail"]:
                return {}, {n: metric_service.MetricError("unavailable", "eval: source down") for n in names}
            return {n: _reading(n, state["values"][n]) for n in names if n in state["values"]}, {}

        metric_service.check_metrics = check
        cycles = [
            ("baseline", dict(BASE), False),
            ("users=1000 (equal)", {**BASE, "user_count": 1000}, False),
            ("users=1001 (above)", {**BASE, "user_count": 1001}, False),
            ("users=1001 again (no duplicate)", {**BASE, "user_count": 1001}, False),
            ("check_metric down", {**BASE, "user_count": 1001}, True),
            ("users=900 (recover)", dict(BASE), False),
            ("servers=2, p95=801", {**BASE, "server_count": 2, "search_api_p95_ms": 801}, False),
        ]
        log = []
        for label, values, fail in cycles:
            state["values"], state["fail"] = values, fail
            sent_before, events_before = len(sent), len(db.list_review_events(PID, limit=1000))
            asyncio.run(review_monitor.check_project(db.get_project(PID)))
            events = db.list_review_events(PID, limit=1000)
            new = events[: len(events) - events_before]
            log.append({"cycle": label, "new_events": [f"{e.decision_id}:{e.previous_status}->{e.new_status}" for e in reversed(new)],
                        "telegram": sent[sent_before:], "states": dict(sorted(
                            (k, v["last_review_status"]) for k, v in db.get_review_states(PID).items()))})

        events = db.list_review_events(PID, limit=1000)
        with sqlite3.connect(db.DB_PATH) as c:
            after = c.execute("SELECT id, review_trigger_json, status, updated_at FROM decisions ORDER BY id").fetchall()
        non_auto = {"EV-DEPLOY-NEEDS-MAPPING", "EV-UNREGISTERED-NEEDS-MAPPING", "EV-MANUAL", "EV-EVENT", "EV-SUBJECTIVE",
                    "EV-COMPOUND-DURATION"}
        states = db.get_review_states(PID)
        checks = {
            "non_auto_events": sorted({e.decision_id for e in events if e.decision_id in non_auto}),
            "non_auto_telegram": sorted(set(sent) & non_auto),
            "non_auto_review_state_rows": sorted(set(states) & non_auto),
            "unconnected_metrics_requested": sorted({n for a in asked for n in a} - set(UNITS)),
            "decisions_table_unchanged": before == after,
            "unknown_events": [f"{e.decision_id}:{e.previous_status}->{e.new_status}" for e in events if e.new_status == "UNKNOWN"],
        }
        return {"cycles": log, "checks": checks, "telegram_total": len(sent),
                "review_due_events_total": len([e for e in events if e.new_status == "REVIEW_DUE"])}
    finally:
        db.DB_PATH, db.READ_ONLY, metric_service.check_metrics, review_monitor._notify_review_due = orig
        tmp.cleanup()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    a = p.parse_args()
    result = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "method": "임시 SQLite + 가짜 check_metric. production classify / to_view / review_monitor.check_project 그대로 호출",
        "classification": classification_cases(),
        "boundary": boundary_cases(),
        "unknown": unknown_cases(),
        "monitor": monitor_cases(),
    }
    for k in ("classification", "boundary", "unknown"):
        rows = result[k]
        result[f"{k}_summary"] = {"pass": sum(r["pass"] for r in rows), "total": len(rows)}
    Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k.endswith("_summary")}, ensure_ascii=False))
    print(json.dumps(result["monitor"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
