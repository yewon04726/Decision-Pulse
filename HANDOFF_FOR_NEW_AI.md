# Decision Pulse — 새 AI를 위한 프로젝트 인수인계

> 마지막 갱신: 2026-12-05.
> 이 문서는 이 프로젝트를 처음 보는 AI가 **이것 하나만 읽고** 현재 상태를 이해하고, 다음 작업 프롬프트를 쓸 수 있게 만든 입구 문서다.
> 세부 설계는 [README.md](README.md)와 [docs/CLAUDE_HANDOFF_DECISION_DEBT.md](docs/CLAUDE_HANDOFF_DECISION_DEBT.md), 평가 원본은 [docs/evals/](docs/evals/)에 있다.

## 0. 작업 방식

| 역할 | 하는 일 |
|---|---|
| **사용자** (프로젝트 오너, 한국어 사용) | 방향과 요구를 정한다 |
| **ChatGPT 같은 대화형 AI** (= 이 문서를 읽는 당신) | 사용자 요구를 Claude Code용 상세 작업 프롬프트로 만든다 |
| **Claude Code** (repo에서 실행되는 코딩 에이전트) | 프롬프트를 받아 코드 수정, 테스트, 평가 실행, 보고서 작성을 한다 |

프롬프트를 쓸 때 지켜온 형식은 다음과 같다:
- 섹션 번호를 붙인 상세 지시
- "절대 하지 말 것" 목록
- "최종 보고 항목 N개"

§9에 프롬프트 작성 요령을 정리했다.

---

## 1. 프로젝트 한 줄 요약

**Decision Debt Agent — 웹 이름 "Decision Pulse".**
- 과거 기술 결정과 그 **재검토 조건**(예: "가입자 1,000명 넘으면 PostgreSQL 전환 재검토")을 기억한다.
- 외부 지표가 조건을 넘으면 "다시 검토할 때"라고 알려준다.
- 결정이 언제, 왜 내려졌고 언제 다시 봐야 하는지를 잊는 "decision debt" 문제를 다룬다.

### 불변 원칙 (모든 작업에서 유지)

1. **결정은 사람이 승인한 것만 저장한다.** AI 추출 결과는 항상 **Candidate**이고, 사람이 Approve해야 Decision이 된다 (HITL). 자동 승인은 절대 금지다.
2. **재검토 판정은 LLM이 아니라 결정적 코드로 한다.**
3. **조건이 충족돼도 Decision은 자동으로 바뀌지 않는다.** REVIEW_DUE는 "사람이 다시 볼 때"라는 신호일 뿐이다.
4. **SQLite가 Decision의 유일한 원본이다** (source of truth). Dify Knowledge와 gbrain은 파생 사본이다.
5. **Critical Error = 0.** 자동 평가하면 안 되는 조건(주관적·미연결·사건형)을 자동 평가 지표(CONNECTED)로 연결하면 안 된다.
6. **evidence(근거 문장)는 원문 그대로만 저장한다.** 원문에 없는 근거는 버린다.

---

## 2. 시스템 구성

```
입력(텍스트 · .md/.txt · 오디오)
  → Source (오디오면 whisper.cpp 로컬 STT → timestamp 붙은 transcript)
  → Extraction (local Qwen2.5-7B, 구조화 실패 시에만 OpenRouter GLM-5.3로 재추출)
  → Candidate (사람이 Approve / Edit / Ignore)
  → Decision (SQLite) ──▶ 파생: Dify Knowledge, gbrain(Markdown + embedding)
  → Review Monitor (30초 주기, check_metric으로 현재 지표 조회 → 결정적 판정)
  → ACTIVE → REVIEW_DUE 전환 시 Review Event → 웹 알림 + Telegram(이벤트당 1회)
  → REVIEW_DUE 결정에 대해 사람이 요청하면:
       ├─ Review Memo  (Single-Agent: Hermes + read-only MCP)
       └─ Deep Review  (Multi-Agent: Paperclip → Researcher → Analyst → Critic)
          ※ Deep Review는 ACTIVE/NEEDS_MAPPING/MANUAL 결정에서도 수동 실행 가능 (review_reason=MANUAL)
```

| 구성 요소 | 위치 / 포트 | 역할 |
|---|---|---|
| web | `web/` · **:3000** | Next.js **16.4** (App Router) + React 19 + Tailwind v4. `/api/*`를 backend로 rewrite. **보통 알던 Next.js와 API가 다르다** (`web/AGENTS.md` 참고) |
| backend | `backend/` · **:8001** | FastAPI + SQLite (`backend/decision_debt.db`, **schema v8**). 판정, 모니터, 추출, 연동 전부 |
| check_metric | `~/decision-debt-tool` · **:8000** | 지표 resolver (`GET /metrics/{name}`). **손대지 않는 외부 도구** |
| llama-swap | **:8080** | 로컬 LLM: `qwen2.5-7b-instruct`(추출, ctx 8192), `qwen3-embedding`(0.6B, gbrain 임베딩). 5분 미사용 시 모델을 내린다 (TTL 300s) |
| Dify | :80 (Docker) | Ask Agent(Chatflow + Knowledge, Qwen2.5-7B RAG). **손대지 않음** |
| Hermes | `~/.hermes` (gateway) | Review Memo 작성, Telegram 발송. 모델 OpenRouter `z-ai/glm-5.3`. MCP `decision-debt`·`gbrain` 모두 read-only. **설정 수정 금지** |
| gbrain | `~/.gbrain`, `~/decision-debt-brain` | 승인된 Decision의 Markdown knowledge + semantic search (PGLite) |
| Paperclip | `paperclip/` · 127.0.0.1:**3110** | Deep Review 오케스트레이션 (agent 3개, ticket, agent당 동시 1건, budget hard stop) |
| whisper.cpp | `whisper-cli` + `ggml-large-v3-turbo-q5_0.bin` | 로컬 STT. 오디오는 외부로 보내지 않는다 |
| OpenRouter | 외부 API | 추출 fallback, Deep Review Analyst/Critic (`z-ai/glm-5.3`) |

**실행 / 종료**
- 실행: `./dev.sh` (이미 떠 있는 서비스는 건너뛴다), 종료: `./stop.sh`
- 로그: `logs/<service>.log`
- 구조도: [docs/architecture/](docs/architecture/), 특히 `03_decision_pulse_stack.html` (사용 도구·모델 전체 다이어그램, 미커밋)

**웹 화면** (`web/app`)
- `/overview`, `/decisions`, `/decisions/[id]`, `/review`(Candidates), `/sources`, `/agent`(Ask Agent)
- `/demo`(발표용 Demo Control Center: 지표 슬라이더 → Apply)

---

## 3. 핵심 개념 (용어집)

| 용어 | 뜻 |
|---|---|
| **Source** | 원문 (meeting/issue/adr/pr, 텍스트 또는 오디오 전사) |
| **Candidate** | AI 추출 결과. 사람 승인 대기. `status: pending/approved/ignored` |
| **Decision** | 승인된 결정. 필드: title, decision, rationale, assumptions, **review_trigger**, evidence 등 |
| **review_trigger 타입** | `metric`(지표 비교), `compound`(AND/OR), `event`(사건), `date`, `duration`, `manual`(주관적 조건) |
| **mapping_status** (조건의 자동화 가능 여부) | **CONNECTED**: 연결된 지표 3개(`user_count`, `search_api_p95_ms`, `server_count`)의 단순 비교 → 자동 평가 |
| | **NEEDS_MAPPING**: 측정 가능하지만 data source 없음 (`deployment_count`, `error_rate`, `monthly_revenue`, `failed_job_count`, `daily_log_volume_gb`, 미등록 지표) → 저장만, 자동 평가 없음 |
| | **MANUAL**: 주관·사건·날짜·기간·compound(연결 지표만으로 된 것 포함) → 사람이 확인 |
| **UNKNOWN** | CONNECTED인데 **실제로 값을 읽지 못한** 경우만 (check_metric 장애 등) |
| **review state** | ACTIVE / REVIEW_DUE / UNKNOWN. ACTIVE↔REVIEW_DUE 전환 시에만 Review Event 생성 |
| **Review Memo** | Single-Agent 검토 메모. REVIEW_DUE 결정에서만 실행 |
| **Deep Review** | Multi-Agent: Researcher(Hermes + read-only MCP) → Analyst(OpenRouter, 도구 없음) → Critic(PASS/REVISE, 수정 최대 1회, 두 번째 실패 → HUMAN_REVIEW_REQUIRED). 모든 참조는 contract로 검증 (없는 evidence ID / FACT 참조 거부) |
| **metric registry** | `backend/metric_registry.py`. canonical 지표, alias(완전 일치), 단위, resolver |

---

## 4. 추출 파이프라인 (현재 production, `backend/services/extraction.py`)

1. **Stage 1** (LLM): 원문에서 확정 결정, rationale, review_condition, evidence를 **원문 그대로 복사**한다.
   - 6,000자 넘는 원문은 회의 구조(제목 > 빈 줄 > 발언)대로 나눠 chunk마다 호출한다. 2발언 overlap, 결정적 중복 병합.
2. **결정적 후처리**
   - evidence를 원문 exact span으로 맞춘다. 원문에 없으면 버린다.
   - "결정 아님" 사후 검증 (`services/decision_signals.py`): 근거 문장이 **모두** 질문·과거 설명·미룸·후보 나열·"결정 없음" 선언이고 현재 합의 표현이 없을 때만 버린다.
   - 재검토 조건 문장을 결정에 연결한다.
   - rationale 보완: 결정 다음 문장의 이유, 또는 "그럼/그러면"으로 받는 앞 발언.
3. **Stage 2** (LLM): 재검토 조건 문장 하나를 구조화된 trigger로 바꾼다.
4. **검증** (결정적)
   - threshold가 원문 숫자와 일치해야 한다. 한국어 숫자는 `services/korean_numbers.py`로 해석한다 (3만→30000, 300만원→3000000, 천오백→1500. 수만·몇천은 해석 거부).
   - operator 교정, date/duration 확인, alias 매핑 (`metric_registry.canonicalize`: 완전 일치 + flow 지표만 "하루/주간" 접두어 제거).
   - 실패하면 재시도 후 **manual로 보존**한다.
5. **Escalation** (`EXTRACTION_MODE=auto`): local 결과에 구조화 실패가 있을 때만 같은 원문을 OpenRouter로 다시 추출한다.
6. 결과는 항상 **Candidate**로만 저장한다.

---

## 5. 코드 지도

| 경로 | 내용 |
|---|---|
| `backend/app.py` | FastAPI 엔드포인트 35개 (projects, metrics, decisions, sources, sources/audio, extract, candidates approve/ignore, review-events, review-memo, deep-review, agent/chat(Dify), demo/*) |
| `backend/db.py` | SQLite schema·migration (v1→v8, 매 migration 전 백업), CRUD |
| `backend/schemas.py` | Pydantic 모델 (Decision, Candidate, Source, trigger 타입, DeepReview …) |
| `backend/config.py`, `backend/.env` | 설정. `.env`에 API 키가 있으니 **내용 출력 금지** |
| `backend/metric_registry.py` | canonical 지표·alias·단위·주관 표현 판정·window 추론 |
| `backend/services/extraction.py` | 추출 파이프라인 전체 (§4) |
| `backend/services/decision_signals.py` | "결정 아님" 판별 규칙 |
| `backend/services/korean_numbers.py` | 한국어 숫자 해석 |
| `backend/services/trigger_status.py` | CONNECTED/NEEDS_MAPPING/MANUAL 분류 |
| `backend/services/review.py`, `review_monitor.py` | 재검토 판정, 30초 모니터, 이벤트, Telegram |
| `backend/services/stt.py`, `audio_ingest.py` | whisper.cpp 실행, 백그라운드 전사 |
| `backend/services/review_memo.py` | Hermes Review Memo |
| `backend/services/deep_review.py`, `deep_review_contract.py`, `backend/deep_review_worker.py`, `agents/deep-review/*.md` | Deep Review |
| `backend/services/dify.py`, `gbrain_sync.py`, `knowledge_sync.py` | 파생 저장소 동기화 |
| `backend/scripts/run_extraction_comparison.py` | 추출을 **DB 저장 없이** 실행해 `backend/results/extraction/<label>/`에 JSON 저장 (평가 실행의 표준 진입점) |
| `backend/evals/` | 평가 도구 모음 (§7) |
| `backend/tests/` | unittest. 실행: `cd backend && .venv/bin/python -m unittest discover -s tests` |
| `web/components/sources/add-source.tsx` | Add Source 모달 (텍스트·문서·오디오) |
| `web/components/demo/metric-control.tsx` | Demo 지표 슬라이더 |
| `web/next.config.ts` | `/api` rewrite, `proxyTimeout` 180s, `proxyClientMaxBodySize: "200mb"` (대용량 오디오 업로드용) |

---

## 6. 절대 규칙 (사용자가 반복해서 지시한 것)

- **Dify, llama-swap, check_metric(:8000)은 off-limits.** 설정·코드 수정 금지. 새 backend는 :8001.
- **`~/.hermes` 수정 금지.** gbrain 설정·index 수정 금지, 재인덱싱 금지.
- **`docker compose down -v` 절대 금지.**
- **commit / push는 사용자가 요청할 때만.** 요청이 없으면 하지 않는다.
- **API 키 노출 금지** (`.env` 내용 출력 금지).
- **Candidate 자동 승인 금지.** HITL 제거 금지.
- **Decision 데이터 날조 금지**: 화면과 평가는 실제 데이터만 쓴다. 측정하지 않은 수치는 만들지 않는다 ("미측정"으로 표기).
- **LLM이 들어가는 평가는 정해진 설정으로 1회만 실행한다.** 여러 번 돌려 좋은 결과를 고르는 것은 금지다. Qwen/llama-swap 테스트·빌드는 사용자가 요청할 때만, 1회.
- **frozen 평가셋(FINAL v1/v2) 문서·gold 수정 금지.** 판정 오류는 별도 `adjudications` 파일에 이유와 함께 기록한다.
- **평가 결과를 본 뒤 그 평가셋에 맞춰 튜닝하고 같은 셋 점수를 "최종"이라 부르지 않는다.** 새 blind holdout이 필요하다.
- **Next.js 보안 업그레이드(`next upgrade --agent=security`)는 요청 없이 실행하지 않는다.**
  - `npm run build` 첫 시도는 보통 `SecurityFatalError` 안내로 멈춘다. 같은 명령을 다시 실행하면 통과한다. 코드 오류가 아니다.
- 실패한 실험도 기록은 보존하되, 효과가 검증되지 않은 기능은 production에 남기지 않는다 (glossary 사례, §8).
- 사용자는 한국어로 소통하고, 보고서와 문서도 한국어로 쓴다.

---

## 7. 현재 상태 (2026-12-05)

### Git
- 브랜치 `main`, 마지막 커밋 `7dd2013` (Review Trigger mapping states + manual Deep Review entry). **그 이후 작업은 전부 미커밋이다.**
- 미커밋 수정 6개 파일:

  | 파일 | 변경 내용 |
  |---|---|
  | `backend/metric_registry.py` | alias 확장 + window 접두어 정규화 |
  | `backend/services/extraction.py` | 추출 개선: 결정 아님 필터, 한국어 숫자, chunking, rationale-before, prompt 4줄 |
  | `web/components/demo/metric-control.tsx` | Demo 슬라이더 |
  | `web/components/portfolio/project-carousel.tsx`, `project-portfolio.tsx` | 프로젝트 카드 1.5배 |
  | `web/next.config.ts` | 200MB 업로드 한도 |

- 미추적 새 파일:
  - `backend/services/decision_signals.py`, `korean_numbers.py`
  - `backend/tests/test_extraction_improvements.py`
  - `backend/evals/` 전체
  - `docs/evals/` 평가 자료 전체
  - `docs/architecture/03_decision_pulse_stack.html`

### 테스트 기준선
- backend **192 tests OK**
- frontend lint ✓ / typecheck ✓ / `npm test` 8/8 / build ✓ (2회째)

### DB
- 운영 DB `user_version = 8`. Decision 18개 (active, human_verified 10), Candidate 10개.

### 서비스 운용 메모
- 로컬 Qwen은 5분 미사용 시 내려간다 → 데모 직전에 Ask Agent에 짧은 질문을 한 번 해서 모델을 올려 둔다.
- Ask Agent 실패 사례: 모델 재로딩과 비정상적으로 긴 생성(5분)이 겹쳐 180초 timeout에 걸렸다. 근본 해결은 Dify LLM 노드에 max_tokens를 거는 것이다 (사용자가 직접).
- 오디오 업로드 500 에러는 Next proxy 10MB 한도가 원인이었고 해결됐다.

---

## 8. 평가 이력과 핵심 수치

모든 원본은 `docs/evals/`에 있다. 각 보고서는 "평가 기준 / 측정 방법 / 실제 결과 / 해석 / 한계" 구조다.

| 보고서 | 내용 | 핵심 결과 |
|---|---|---|
| [full_system_eval.md](docs/evals/full_system_eval.md) | 시스템 전체 평가 (STT, 추출 DEV셋, Trigger, Deep Review, Governance, 회귀) | 22분 48초 음성을 55초에 전사(RTF 0.04), 결정 없는 음성 FP 0 · Trigger 분류 10/10, 경계 12/12, UNKNOWN 4/4 · Deep Review evidence coverage 0.92→1.00, 근거 없는 주장 최종 0 · Paperclip 순서 14/14, 동시 실행 겹침 0 |
| [final_extraction_eval.md](docs/evals/final_extraction_eval.md) | FINAL v1 (40문서/90결정, blind 작성) — 개선 **전** | P 0.758 / R 0.800 / F1 0.778, Trigger 0.639, Mapping 0.736, Rationale 0.333, Critical 0 |
| [extraction_improvement_eval.md](docs/evals/extraction_improvement_eval.md) | 개선 후 FINAL v1 재실행 + **새 blind holdout FINAL v2 (20문서/42결정)** | v1 개선 후(진단셋이라 blind 아님): F1 0.814, R 0.922, very-long R 0.571→0.952, OpenRouter 비용 −70% · **v2 blind: P 0.766 / R 0.857 / F1 0.809, Trigger 0.611, Mapping 0.694, Rationale 0.333, Critical 0** |
| [embedding_comparison.md](docs/evals/embedding_comparison.md) | Qwen3-Embedding(production) vs 삼일PwC `PwC-Embedding_expr` (결정 10개/질의 27개) | Qwen3 R@1 0.926 / MRR 0.940, PwC R@1 0.889 / R@3 1.00 / MRR 0.932, Qwen3 + instruction MRR 0.969. 결론: 모델 교체보다 query 형식이 먼저. gbrain은 `embedding_query_prefix` 미설정 |
| [code_switch_glossary_evaluation.md](docs/evals/code_switch_glossary_evaluation.md) | meeting glossary 실험 (EMNLP 2026 Industry 논문 아이디어) — **production 적용 철회** | STT 변형 용어 복구 0/12 → 0/12, recall 1.00→0.857 (안전장치가 정상 결정 삭제). 안전 지표(hallucination, 잘못된 결정)는 0 |

**FINAL 데이터셋 위치**
- `docs/evals/datasets/final_extraction_v1/`, `final_extraction_v2/` (각각 `checksums.sha256`으로 freeze)
- DEV셋: `~/Documents/실전AI/decision_debt_robustness_testset` (10문서/12결정)

**평가 도구** (`backend/evals/`)

| 스크립트 | 용도 |
|---|---|
| `eval_extraction.py` | gold 대비 P/R/F1 + field 정확도 + 안전 오류 |
| `validate_final_dataset.py` | 데이터셋 무결성 |
| `report_final_extraction.py` | 유형·길이별 집계 |
| `eval_trigger_monitor.py` | 임시 DB 시나리오 |
| `run_review_batch.py`, `eval_review_quality.py`, `audit_paperclip_governance.py` | Deep Review 품질 |
| `eval_embedding_retrieval.py` | 별도 venv에서 실행 |
| `eval_code_switch_glossary.py` | C1은 내부 `_c1_patch`로만 재현 |

### 남은 주요 실패 (blind v2 기준, 미수정)
1. **"한 달에/하루에"의 '한'이 숫자 1로 읽혀** 지표 조건이 MANUAL로 떨어진다 (v2 NEEDS_MAPPING→MANUAL의 주원인).
2. **단위 환산 미지원**: 검색 p95 "1.2초"가 ms로 바뀌지 않고, TB→GB도 안 된다.
3. **alias 수식어 미스**: "전체 가입 사용자 수", "앱 가입자 수"가 지표에 연결되지 않는다.
4. **결정이 아닌 것을 추출**:
   - 담당자 배정, 확인 질문, 자기 정정
   - 짧은 문서(chunk 안 함)에서 같은 후보 중복 출력
   - 재검토 조건만 별도 후보로 분리
5. **현상 유지 결정 누락**: "그대로 갑니다", "도입하지 않고 유지".
6. **rationale이 결정 앞 발언에 있는 경우** 개선이 일반화되지 않았다 (v2 0.21).
7. **trigger가 결정에 연결되지 않음** (MANUAL→없음).

### 발표용 핵심 수치 (실측)
- **Critical Error 0**: 모든 추출 평가에서 유지 (자동 평가하면 안 되는 조건을 지표에 연결한 사례 0)
- **Blind F1 0.778 → 0.809** (v1 개선 전 → v2 holdout), Recall 0.800 → 0.857
- **Very-long Recall 0.571 → 0.952** (v1 기준)
- **OpenRouter 비용 −70%**, escalation 27.5% → 12.5% (v1 기준)
- Trigger 0.639 → 0.843(v1)이지만 **blind v2는 0.611**: 진단셋 과적합 한계도 함께 말할 것
- STT: 22분 48초 → 55초 전사, timestamp 끝까지 유지

---

## 9. 다음 AI가 Claude Code 프롬프트를 쓸 때의 요령

1. **먼저 확인을 시킨다**: "작업 전에 관련 파일을 읽고 현재 구조를 요약한 뒤 최소 변경으로 구현"하라고 쓴다. 실제 코드가 문서와 다르면 코드를 기준으로 한다.
2. **"하지 말 것" 목록을 명시한다**: §6 규칙과 그 작업에 특화된 금지 사항(예: production prompt 수정 금지, 모델 교체 금지)을 넣는다.
3. **평가 작업이면 다음을 요구한다**:
   - 새 결과 파일 경로 (기존 파일 덮어쓰기 금지)
   - 1회 실행
   - 미측정 표기
   - 실패도 숨기지 않기
   - 결과 숫자를 바꾸지 말 것
4. **개선 작업이면** "개선 → 기존 테스트 → 같은 셋 재평가(진단용으로 표기) → 새 blind 셋 → 1회 실행" 순서를 요구한다.
5. **최종 보고 항목을 번호로 지정한다.** 수정 파일 목록(이번 작업분 vs 기존 미커밋분 구분), 테스트 결과, DB/설정 불변 확인, `git status`, `git diff --stat`을 넣는다.
6. **commit/push 여부를 명시한다** (기본: 하지 않음).
7. 사용자는 발표 / 포트폴리오 / 면접용 요약(15초·30초 버전, 실측 수치만)을 자주 요청한다.

---

## 10. 빠른 명령 모음

```bash
cd ~/Projects/decision-debt
./dev.sh                                   # 전체 서비스 실행 (떠 있는 것은 건너뜀)
./stop.sh                                  # dev.sh가 띄운 것만 종료

# backend 테스트
cd backend && .venv/bin/python -m unittest discover -s tests

# frontend 검사
cd web && npm run lint && npx tsc --noEmit && npm test && npm run build   # build는 1회차 보안 안내 후 재실행

# 추출을 DB 저장 없이 실행 (평가용)
cd backend && .venv/bin/python scripts/run_extraction_comparison.py --provider auto --label <새라벨> --file <문서.md> ...

# 추출 채점 (FINAL 형식)
cd backend && .venv/bin/python evals/eval_extraction.py --results results/extraction/auto-<라벨>/local-first \
  --testset ../docs/evals/datasets/final_extraction_v2 --docs-dir ../docs/evals/datasets/final_extraction_v2/documents --out <새 파일>.json

# 운영 DB 상태 (읽기 전용)
sqlite3 -readonly backend/decision_debt.db "pragma user_version; select count(*) from decisions;"
```
