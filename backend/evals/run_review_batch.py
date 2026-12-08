"""Full System Eval — D. Deep Review / Review Memo 실행 (live API, 유료 소액). 순차 실행 (동시에 1건).

backend API(:8001)를 그대로 호출한다. Decision / review state / event는 바꾸지 않는다 (산출물 테이블에 행만 추가).
결과 id 목록만 저장하고, 평가는 eval_review_quality.py가 한다.

  .venv/bin/python evals/run_review_batch.py --out ../docs/evals/full_system_inputs/review_batch_runs.json \
      --memo DEC-A --deep DEC-A DEC-B ...
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import httpx

API = "http://127.0.0.1:8001/api"
TERMINAL_RUN = ("COMPLETED", "HUMAN_REVIEW_REQUIRED", "FAILED")


def _wait(url: str, done, limit_s: int = 900) -> dict:
    started = time.time()
    while time.time() - started < limit_s:
        time.sleep(5)
        body = httpx.get(url, timeout=15).json()
        if done(body):
            return body
    return {"timeout": True}


def run_memo(decision_id: str) -> dict:
    started = time.time()
    res = httpx.post(f"{API}/decisions/{decision_id}/review-memo", timeout=30)
    out = {"decision_id": decision_id, "kind": "review_memo", "http": res.status_code}
    if res.status_code not in (200, 202):
        return {**out, "error": res.text[:400]}
    memo = res.json()
    final = _wait(f"{API}/review-memos/{memo['id']}", lambda b: b.get("status") in ("completed", "failed"))
    return {**out, "id": memo["id"], "status": final.get("status"), "error": final.get("error"),
            "wall_seconds": round(time.time() - started, 1)}


def run_deep(decision_id: str) -> dict:
    started = time.time()
    res = httpx.post(f"{API}/decisions/{decision_id}/deep-review", timeout=30)
    out = {"decision_id": decision_id, "kind": "deep_review", "http": res.status_code}
    if res.status_code not in (200, 202):
        return {**out, "error": res.text[:400]}
    run = res.json()
    final = _wait(f"{API}/deep-reviews/{run['id']}", lambda b: b.get("status") in TERMINAL_RUN)
    return {**out, "id": run["id"], "status": final.get("status"), "final_verdict": final.get("final_verdict"),
            "review_reason": final.get("review_reason"), "revision_count": final.get("revision_count"),
            "error": final.get("error"), "wall_seconds": round(time.time() - started, 1)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--memo", nargs="*", default=[])
    p.add_argument("--deep", nargs="*", default=[])
    a = p.parse_args()
    results = {"started_at": datetime.now().isoformat(timespec="seconds"), "runs": []}
    out = Path(a.out)
    for did in a.memo:
        results["runs"].append(run_memo(did))
        print(json.dumps(results["runs"][-1], ensure_ascii=False), flush=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    for did in a.deep:
        results["runs"].append(run_deep(did))
        print(json.dumps(results["runs"][-1], ensure_ascii=False), flush=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    results["finished_at"] = datetime.now().isoformat(timespec="seconds")
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
