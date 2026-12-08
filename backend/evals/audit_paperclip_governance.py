"""Full System Eval — E. Paperclip governance 사후 audit (live, GET만 — Paperclip/DB에 쓰지 않음).

각 Deep Review run의 Paperclip ticket(issue) · heartbeat run을 읽어 확인한다:
  - stage 순서: Researcher → Analyst → Critic (→ Analyst rev → Critic) — Paperclip run startedAt 기준
  - agent별 동시 실행 1: 같은 agent의 run 구간이 겹치지 않는가 (company 전체 run 기록)
  - revision 상한: analyst stage <= 2
  - agent 설정: heartbeat off · maxConcurrentRuns · budget policy hardStop

  .venv/bin/python evals/audit_paperclip_governance.py --runs 13 14 ... --out ../docs/evals/full_system_paperclip_audit.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402
from services.paperclip_client import PaperclipClient  # noqa: E402

ROLE_ORDER = {"researcher": 0, "analyst": 1, "critic": 2}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    db.READ_ONLY = True
    out = {"generated_at": datetime.now().isoformat(timespec="seconds"), "method": __doc__.strip(), "runs": []}
    with PaperclipClient() as pc:
        first = db.get_deep_review_run(a.runs[0])
        cid = first["paperclip"]["company_id"]
        agents = {ag["id"]: ag for ag in pc.list_agents(cid)}
        out["agents"] = [{"name": ag["name"], "heartbeat": (ag.get("runtimeConfig") or {}).get("heartbeat"),
                          "budget_monthly_cents": ag.get("budgetMonthlyCents"), "spent_monthly_cents": ag.get("spentMonthlyCents")}
                         for ag in agents.values()]
        bo = pc.budget_overview(cid)
        out["budget_policies"] = [{k: p.get(k) for k in ("scopeType", "amount", "hardStopEnabled", "warnPercent", "observedAmount", "status")}
                                  for p in bo.get("policies", [])]
        out["budget_active_incidents"] = len(bo.get("activeIncidents") or [])
        all_runs = pc.list_runs(cid, limit=1000)

        # agent별 실행 구간 겹침 (company 전체 run 기록)
        overlaps = []
        for agent_id, ag in agents.items():
            spans = sorted((r for r in all_runs if r["agentId"] == agent_id and r.get("startedAt")), key=lambda r: r["startedAt"])
            for prev, nxt in zip(spans, spans[1:]):
                if prev.get("finishedAt") and prev["finishedAt"] > nxt["startedAt"]:
                    overlaps.append({"agent": ag["name"], "run_a": prev["id"], "run_b": nxt["id"]})
                if not prev.get("finishedAt") and prev["status"] not in ("running", "queued"):
                    continue
        out["agent_runs_total"] = len(all_runs)
        out["agent_run_overlaps"] = overlaps

        for run_id in a.runs:
            run = db.get_deep_review_run(run_id)
            pcl = run.get("paperclip") or {}
            stages = pcl.get("stages") or []
            issue_ids = {s["issue_id"]: s for s in stages}
            hb = sorted((r for r in all_runs if r.get("issueId") in issue_ids and r.get("startedAt")), key=lambda r: r["startedAt"])
            seq = [(issue_ids[r["issueId"]]["role"], issue_ids[r["issueId"]]["iteration"]) for r in hb]
            expected = sorted(((s["role"], s["iteration"]) for s in stages), key=lambda x: (x[1], ROLE_ORDER[x[0]]))
            out["runs"].append({
                "deep_review_run": run_id, "decision_id": run["decision_id"], "status": run["status"],
                "final_verdict": run["final_verdict"], "revision_count": run["revision_count"],
                "paperclip_parent": pcl.get("parent_identifier"),
                "tickets": [f"{s['identifier']}:{s['role']}#{s['iteration']}" for s in stages],
                "heartbeat_runs": [{"id": r["id"], "ticket": issue_ids[r["issueId"]]["identifier"], "status": r["status"],
                                    "started": r["startedAt"], "finished": r.get("finishedAt")} for r in hb],
                "order_ok": seq == expected and [x[0] for x in seq[:3]] == ["researcher", "analyst", "critic"],
                "analyst_stages": sum(1 for s in stages if s["role"] == "analyst"),
                "revision_cap_ok": sum(1 for s in stages if s["role"] == "analyst") <= 2,
            })
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({k: out[k] for k in ("agents", "budget_policies", "budget_active_incidents", "agent_runs_total", "agent_run_overlaps")},
                     ensure_ascii=False, indent=1))
    for r in out["runs"]:
        print(r["deep_review_run"], r["decision_id"], r["status"], r["paperclip_parent"], r["tickets"], "order_ok", r["order_ok"],
              "hb", [h["status"] for h in r["heartbeat_runs"]])


if __name__ == "__main__":
    main()
