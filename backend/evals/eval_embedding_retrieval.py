"""Decision retrieval 임베딩 비교 (소규모 평가). production 코드·gbrain index·설정은 건드리지 않는다.

  A. production    : Qwen3-Embedding-0.6B — llama-swap(:8080) OpenAI 호환 /v1/embeddings, model "qwen3-embedding".
                     gbrain과 같은 방식: query에 instruction prefix 없음 (gbrain config embedding_query_prefix 미설정).
  B. 실험          : SamilPwC-AXNode-GenAI/PwC-Embedding_expr (multilingual-e5-large-instruct 기반) — sentence-transformers,
                     로컬 메모리에서만. query = "Instruct: {task}\\nQuery: {q}" (e5-instruct 권장 형식), document는 원문 그대로.
  A' (참고, 비 production): Qwen3에 B와 같은 instruction 형식을 붙인 경우 — query formatting 차이의 영향을 분리해 보기 위함.

Corpus: SQLite decisions (status=active, human_verified=1) read-only. 문서 = title + decision + rationale + assumptions + 재검토 조건 원문.
점수: cosine similarity로 전체 corpus ranking → Recall@1/3/5, MRR (정답이 여러 개면 가장 높은 정답 순위).

실행 (sentence-transformers가 있는 별도 venv에서. backend venv에는 설치하지 않음):
  <venv>/bin/python backend/evals/eval_embedding_retrieval.py \\
      --db backend/decision_debt.db --queries docs/evals/embedding_retrieval_queries.json --out docs/evals/embedding_comparison.json
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import numpy as np

TASK = "주어진 한국어 질의와 관련된 기술 의사결정을 검색하라"
PWC_MODEL = "SamilPwC-AXNode-GenAI/PwC-Embedding_expr"
QWEN_URL = "http://localhost:8080/v1/embeddings"
QWEN_MODEL = "qwen3-embedding"


def load_corpus(db: str) -> list[dict]:
    conn = sqlite3.connect(f"file:{Path(db).resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    docs = []
    for r in conn.execute("SELECT * FROM decisions WHERE status = 'active' AND human_verified = 1 ORDER BY id"):
        trigger = json.loads(r["review_trigger_json"] or "null") or {}
        assumptions = json.loads(r["assumptions_json"] or "[]")
        parts = [r["title"], f"결정: {r['decision']}"]
        if (r["rationale"] or "").strip():
            parts.append(f"이유: {r['rationale']}")
        if assumptions:
            parts.append("전제: " + " / ".join(assumptions))
        cond = trigger.get("raw_condition") or trigger.get("description")
        if cond:
            parts.append(f"재검토 조건: {cond}")
        docs.append({"id": r["id"], "text": "\n".join(parts)})
    conn.close()
    return docs


def normalize(m: np.ndarray) -> np.ndarray:
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def qwen_embed(texts: list[str]) -> np.ndarray:
    body = json.dumps({"model": QWEN_MODEL, "input": texts}).encode()
    req = urllib.request.Request(QWEN_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as res:
        data = json.loads(res.read())
    return np.array([d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])], dtype=np.float32)


def instruct(q: str) -> str:
    return f"Instruct: {TASK}\nQuery: {q}"


def rank_all(doc_emb: np.ndarray, q_emb: np.ndarray, doc_ids: list[str], queries: list[dict]) -> list[dict]:
    sims = normalize(q_emb) @ normalize(doc_emb).T
    out = []
    for q, row in zip(queries, sims):
        order = np.argsort(-row)
        ranked = [doc_ids[i] for i in order]
        gold_rank = min(ranked.index(g) + 1 for g in q["gold"])
        out.append({"id": q["id"], "type": q["type"], "gold_rank": gold_rank,
                    "top3": [(doc_ids[i], round(float(row[i]), 4)) for i in order[:3]]})
    return out


def metrics(rows: list[dict]) -> dict:
    n = len(rows)
    return {"n": n, **{f"recall@{k}": round(sum(r["gold_rank"] <= k for r in rows) / n, 3) for k in (1, 3, 5)},
            "mrr": round(sum(1 / r["gold_rank"] for r in rows) / n, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--queries", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    qs = json.loads(Path(a.queries).read_text())["queries"]
    docs = load_corpus(a.db)
    ids, texts = [d["id"] for d in docs], [d["text"] for d in docs]
    missing = {g for q in qs for g in q["gold"]} - set(ids)
    if missing:
        raise SystemExit(f"gold not in corpus: {missing}")

    from sentence_transformers import SentenceTransformer  # 실험 모델은 이 프로세스 메모리에서만 쓴다
    pwc = SentenceTransformer(PWC_MODEL, device="mps")
    tok = pwc.tokenizer
    doc_tokens = [len(tok(t)["input_ids"]) for t in texts]
    q_tokens = [len(tok(instruct(q["query"]))["input_ids"]) for q in qs]

    runs, timing = {}, {}
    t = time.time()
    d_q, q_q = qwen_embed(texts), qwen_embed([q["query"] for q in qs])
    timing["qwen3_production"] = round(time.time() - t, 2)
    runs["qwen3_production"] = rank_all(d_q, q_q, ids, qs)
    t = time.time()
    q_qi = qwen_embed([instruct(q["query"]) for q in qs])
    timing["qwen3_instruct_reference"] = round(time.time() - t, 2)
    runs["qwen3_instruct_reference"] = rank_all(d_q, q_qi, ids, qs)
    t = time.time()
    d_p = pwc.encode(texts, normalize_embeddings=True)
    q_p = pwc.encode([instruct(q["query"]) for q in qs], normalize_embeddings=True)
    timing["pwc_expr"] = round(time.time() - t, 2)
    runs["pwc_expr"] = rank_all(np.asarray(d_p), np.asarray(q_p), ids, qs)

    types = sorted({q["type"] for q in qs})
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "corpus": {"filter": "status=active AND human_verified=1", "size": len(docs), "ids": ids,
                   "document_format": "title / 결정 / 이유 / 전제 / 재검토 조건 원문 (source 전문 제외)",
                   "pwc_doc_tokens": {"max": max(doc_tokens), "mean": round(sum(doc_tokens) / len(doc_tokens), 1), "limit": pwc.max_seq_length},
                   "pwc_query_tokens_max": max(q_tokens)},
        "queries": len(qs),
        "models": {
            "qwen3_production": {"model": "Qwen3-Embedding-0.6B (qwen3-embedding-0.6b-f16.gguf)", "endpoint": "llama-swap /v1/embeddings",
                                 "query_format": "원문 그대로 (gbrain production과 같음: embedding_query_prefix 미설정)", "dim": int(d_q.shape[1])},
            "qwen3_instruct_reference": {"note": "비 production 참고: Qwen3 query에 PwC와 같은 Instruct 형식", "query_format": "Instruct: …\\nQuery: …"},
            "pwc_expr": {"model": PWC_MODEL, "runtime": "sentence-transformers (mps), 로컬 메모리만",
                         "query_format": "Instruct: …\\nQuery: … (e5-instruct 권장)", "document_format": "instruction 없음", "dim": int(d_p.shape[1])},
        },
        "instruction": TASK, "similarity": "cosine", "embed_seconds": timing,
        "summary": {name: metrics(rows) for name, rows in runs.items()},
        "by_type": {name: {t_: metrics([r for r in rows if r["type"] == t_]) for t_ in types} for name, rows in runs.items()},
        "per_query": [{"id": q["id"], "type": q["type"], "query": q["query"], "gold": q["gold"],
                       **{name: {"gold_rank": runs[name][i]["gold_rank"], "top3": runs[name][i]["top3"]} for name in runs}}
                      for i, q in enumerate(qs)],
        "documents": docs,
    }
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({"summary": report["summary"], "by_type": report["by_type"], "tokens": report["corpus"]["pwc_doc_tokens"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
