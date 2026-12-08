# Decision Retrieval Embedding Comparison — Qwen3-Embedding (production) vs PwC-Embedding_expr

- 실행: 2026-12-03, 1회
- 원본: [embedding_comparison.json](embedding_comparison.json) · 질의/정답: [embedding_retrieval_queries.json](embedding_retrieval_queries.json) · 스크립트: [backend/evals/eval_embedding_retrieval.py](../../backend/evals/eval_embedding_retrieval.py)

## 1. 실험 목적

같은 Decision corpus, 같은 query set, 같은 gold, 같은 similarity(cosine)에서 두 임베딩 모델의 검색 성능을 비교한다. **모델 교체가 목적이 아니다.** 모델 이름이나 MTEB 점수가 아니라 Decision Pulse의 실제 검색 질문 기준 결과만 해석한다.

## 2. Corpus

- SQLite `decisions` 중 `status='active' AND human_verified=1`을 read-only로 읽었다: **10개 Decision**
- 문서 형식: `title / 결정 / 이유 / 전제 / 재검토 조건 원문`. 회의록 전문과 source 원문은 넣지 않았다.
- 문서 길이 (PwC tokenizer 기준): 평균 88.5, 최대 120 tokens. 모델 한도 512 이내라 잘림이 없다.
- 거의 같은 결정이 2쌍 있다:
  - `1106-DATABASE` ≈ `1113-DATABASE`: SQLite 유지 / 사용자 1,000명 → Postgres. DB 관련 질의는 둘 다 정답으로 둔다.
  - `1021-DEPLOY`(알림 발송) vs `1029-CACHE`(이미지 리사이징): 둘 다 "가입자 수 → Worker 도입" 조건이라, 이 둘을 구분할 수 있는지를 본다.

## 3. Query set

27개. 하나의 결정을 묻되, 정답이 여러 개면 그중 가장 높은 순위를 쓴다.

| 유형 | 수 | 예 |
|---|---:|---|
| keyword | 6 | "SendGrid 메일 발송 서비스 사용" |
| paraphrase | 6 | "회원 가입 확인 이메일을 외부 업체에 맡기기로 한 결정" |
| rationale | 6 | "캐시 무효화 문제가 걱정돼서 미룬 결정" |
| trigger | 7 | "가입자가 1,300명을 넘으면 다시 봐야 하는 결정" |
| ambiguous | 2 | "사용자가 늘어나면 다시 봐야 하는 데이터베이스 결정" |

## 4. 두 모델

| | A. 현재 production | B. 실험 |
|---|---|---|
| 모델 | Qwen3-Embedding-0.6B (`qwen3-embedding-0.6b-f16.gguf`) | `SamilPwC-AXNode-GenAI/PwC-Embedding_expr` (multilingual-e5-large-instruct 기반) |
| 실행 | llama-swap `:8080/v1/embeddings`, model `qwen3-embedding` (gbrain과 같은 endpoint) | sentence-transformers, 별도 venv, 로컬 메모리에서만 |
| 차원 | 1024 | 1024 |
| **query 형식** | **원문 그대로**. gbrain production과 같다 (`embedding_query_prefix` 미설정) | `Instruct: 주어진 한국어 질의와 관련된 기술 의사결정을 검색하라\nQuery: {질의}` (e5-instruct 권장 형식) |
| 문서 형식 | 원문 그대로 | 원문 그대로 (instruction 없음) |

**공정성 메모**
- corpus, query, gold, cosine은 완전히 같다.
- 다른 점은 각 모델의 권장 query 형식뿐이다. PwC는 instruction을 붙이고, Qwen3 production은 붙이지 않는다.
- 이 차이가 결과에 주는 영향을 분리하려고 **참고 실행 A'** 를 추가했다: Qwen3 query에 PwC와 같은 instruction을 붙인 것. production 설정이 아니다.

## 5. Evaluation method

각 query마다 전체 10개 문서를 cosine similarity로 정렬하고 정답의 순위(gold rank)를 기록한다.
- Recall@k: 정답 순위 ≤ k인 query 비율
- MRR: 1/정답 순위의 평균

## 6. 결과

| 모델 | Recall@1 | Recall@3 | Recall@5 | MRR |
|---|---:|---:|---:|---:|
| **A. Qwen3 production** (query 원문) | **0.926** | 0.926 | 0.963 | **0.940** |
| **B. PwC-Embedding_expr** (Instruct query) | 0.889 | **1.000** | **1.000** | 0.932 |
| A'. Qwen3 + 같은 Instruct (참고, 비 production) | 0.963 | 0.963 | 0.963 | 0.969 |

유형별 (Recall@1 / Recall@3 / MRR)

| 유형 | A. Qwen3 production | B. PwC | A'. Qwen3 + Instruct |
|---|---|---|---|
| keyword (6) | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| paraphrase (6) | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| rationale (6) | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| **trigger (7)** | **0.714 / 0.714 / 0.770** | **0.571 / 1.000 / 0.738** | 0.857 / 0.857 / 0.881 |
| ambiguous (2) | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |

## 7. Query별 결과

27개 중 **23개는 세 실행 모두 1위**였다. 차이가 난 것은 아래 4개이고, 모두 trigger 유형이다.

| Query | 정답 | A. Qwen3 | B. PwC | A'. Qwen3+Inst |
|---|---|---:|---:|---:|
| t1 "가입자가 1,300명을 넘으면 다시 봐야 하는 결정" | 1021-DEPLOY | **4** (1위 MONITORING) | 1 | 1 |
| t3 "검색 응답이 사흘 연속 느리면 다시 봐야 하는 결정" | 1106-SEARCH | 1 | **3** (1위 MONITORING) | 1 |
| t4 "운영 서버를 두 대로 늘리면 바꿔야 하는 결정" | 1021-STORAGE | 1 | **2** (1위 1029-CACHE) | 1 |
| t7 "가입자 2천 명이 넘으면 전용 Worker를 검토하기로 한 결정" | 1029-CACHE | **7** (1위 1021-DEPLOY) | 3 (1위 1021-DEPLOY) | 6 |

전체 query별 순위와 top-3 점수는 JSON `per_query`에 있다.

## 8. 각 모델이 잘한 사례

- **두 모델 공통**: keyword · paraphrase · rationale · ambiguous 20개는 모두 1위다.
  - "사진 크기 변환을 따로 서버 두지 않고" → 이미지 리사이징 결정
  - "스팸 평판 관리 부담" → SendGrid 결정
  - 이처럼 핵심 용어 없이 표현을 바꾼 질의도 맞췄다.
- **Qwen3 production이 더 잘한 것**: t3 "사흘 연속 느리면"(= "3일 연속 800ms"), t4 "두 대로 늘리면"(= "2대 이상") → 1위. PwC는 각각 3위, 2위였다.
- **PwC가 더 잘한 것**: t1 "1,300명" → 1위 (Qwen3는 4위). t7은 정답이 3위였다 (Qwen3는 7위로 corpus 거의 끝).
  - **trigger 질의 7개 전부를 top-3 안에 넣었다** (Recall@3 1.0).

## 9. 실패 사례

- **Qwen3 production — 숫자 임계값으로 기억하는 질의**
  - t1(1,300명)은 4위, t7(2천 명)은 7위였다.
  - corpus에 "가입자 수 N명 초과 → 다시 검토" 조건이 5개(1,000 · 1,000 · 1,300 · 2,000 · 5,000) 있다. 질의 속 숫자가 어느 결정인지 구분하지 못하고, 다른 user_count 결정이나 모니터링 결정을 위로 올렸다.
- **PwC — 1위 구분력**
  - t3에서 "느리면" 질의에 모니터링(장애 분석) 결정을 1위로 올렸다.
  - t4는 이미지 Worker 결정이 1위였다.
  - 점수 폭이 좁다 (예: t1 top-3가 0.687 / 0.666 / 0.663). 정답은 상위권에 있지만 1위 구분 여유가 작다.
- **둘 다 어려운 것**: t7 — 알림 발송(1,300명 → Worker)과 이미지 처리(2,000명 → Worker)처럼 조건 구조가 같은 결정의 구분. 숫자만 다르다.
- **참고 (A')**: Qwen3에 instruction을 붙이면 t1이 4위에서 1위가 됐다. 이 query set에서는 **모델 차이만큼 query 형식 차이도 컸다**.

## 10. 한계

- **규모가 매우 작다**: corpus 10개, query 27개. query 1개 차이가 Recall 0.037이다. 두 모델의 전체 수치 차이(R@1 0.926 vs 0.889, MRR 0.940 vs 0.932)는 **1–2개 query 차이**라 통계적으로 구분되지 않는다.
- **작성 편향**: query와 gold는 이 평가 수행자가 corpus를 보고 직접 썼다. 실제 사용자 로그가 아니다.
- **corpus가 쉽다**: 결정 10개 대부분은 주제가 서로 달라 keyword·paraphrase 질의는 두 모델 모두 만점이다. 차이는 비슷한 결정이 여러 개 있는 trigger 질의에서만 드러났다.
- **production 전체를 재현하지 않았다**:
  - gbrain production은 Decision 페이지(markdown) 전체를 chunk로 나눠 index하고, 검색 시 keyword 검색과 결합한다.
  - 이 실험은 짧은 결정 문서에 순수 벡터 검색만 비교했다. gbrain 실제 검색 품질과는 다르다.
- **형식 차이**: PwC는 권장 instruction을 쓰고 Qwen3 production은 쓰지 않는다. 참고 실행 A'가 보여주듯 이 차이만으로도 순위가 바뀐다.
- **1회 실행**: 두 모델 모두 결정적(deterministic) 임베딩이라 반복 분산은 없다고 보지만, 확인하지는 않았다.
- **속도·비용 미비교**: 실행 환경이 다르다 (llama-swap gguf f16 vs sentence-transformers mps). 이번 수치(임베딩 1회 2.7초 vs 2.6초)는 모델 로딩 등이 섞여 비교 근거가 되지 않는다.

## 결론 (이 query set 기준)

- 두 모델 모두 Decision 10개 규모에서 keyword · paraphrase · rationale 질의는 **완벽**하다.
- 차이는 **재검토 조건(숫자 임계값) 질의**에서만 나왔다.
  - Qwen3 production이 **1위 정확도**(R@1 0.926)는 조금 높다.
  - PwC는 **정답을 놓치지 않는 쪽**(R@3·R@5 1.0)이 낫다.
  - MRR은 거의 같다 (0.940 vs 0.932).
- 이 규모에서는 어느 모델이 우월하다고 결론 낼 수 없다. Qwen3에 query instruction을 붙이는 것만으로 PwC보다 나은 결과(R@1 0.963, MRR 0.969)가 나와, **현재 production의 개선 여지는 모델 교체보다 query 형식에 먼저 있다.**
  - 이 역시 27개 query 기준이며, gbrain 설정은 바꾸지 않았다.

## 변경 없음 확인

실행 전후 비교 결과 모두 동일하다:
- SQLite `decisions` 테이블 hash
- `~/.gbrain/config.json` · `~/llama-swap/config.yaml` · backend 서비스 코드 hash
- `~/.gbrain/brain.pglite` 디렉터리 파일 목록·수정 시각

PwC 모델은 별도 venv(scratchpad)와 Hugging Face 캐시(`~/.cache/huggingface`)에만 있다. gbrain index와 Dify Knowledge에는 연결하지 않았다.
