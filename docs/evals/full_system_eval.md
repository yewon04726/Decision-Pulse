# Decision Pulse Full System Evaluation

- 실행일: 2026-12-02 (KST 00:28 – 01:00)
- 기준: `main` 7dd2013 + 미커밋 working tree (demo slider, portfolio carousel, `next.config.ts` proxy body limit)
- 원본 수치: [full_system_eval.json](full_system_eval.json) — 영역별 상세 파일은 아래 각 절에 링크
- 원칙: 실제로 실행·측정한 값만 기록. 측정하지 못한 항목은 **미측정**, Single-Agent에 없는 단계는 **N/A (not measurable)**

---

## 1. Evaluation Scope

| 영역 | 질문 | 데이터 | 실행 방식 |
|---|---|---|---|
| A. Input / STT | 입력이 안정적으로 처리되는가 | 실제 업로드된 오디오 4개 (AI Hub 회의 음성 22분 48초 포함) | 실제 업로드·전사 결과를 DB에서 읽기 전용으로 집계 + 장시간 transcript extraction 1회 |
| B. Extraction | Decision 추출이 얼마나 정확한가 | robustness testset 10문서 / gold Decision 12개 | production extraction(`EXTRACTION_MODE=auto`) 1회 실행 → 자동 채점 |
| C. Trigger & Monitor | 분류·판정이 올바른가 | 합성 Decision 10개 (임시 DB) | production `classify` / `to_view` / `review_monitor.check_project` 직접 호출 |
| D. Single vs Multi | Multi-Agent가 무엇을 개선했나 | Decision 8개 (새 Deep Review 8회 + Review Memo 2회) + 기존 비교쌍 2개 | live API (OpenRouter GLM-5.3, Hermes, Paperclip) |
| E. Governance | 에이전트 실행이 통제되는가 | Deep Review run 14개의 Paperclip ticket/run + unit test | Paperclip API GET (읽기 전용) + 기존 unit test |
| F. Regression | 기존 기능이 유지되는가 | backend / frontend 전체 테스트 | 전체 실행 |

**데이터 분리**
- extraction 평가: DB에 쓰지 않는 script로 실행, 결과는 새 폴더 `backend/results/extraction/auto-fullsys-20261202/`
- trigger/monitor 평가: 임시 SQLite + 가짜 check_metric + Telegram 발송 함수 가로채기 (실제 DB·Telegram 미사용)
- Deep Review / Review Memo: production Decision을 대상으로 실행 (실행 기록 테이블에만 행 추가). 실행 전후 Decision DB hash 비교 → §7
- 기존 평가 파일 `deep_review_eval.json`은 덮어쓰지 않음 (새 파일 `full_system_*.json`)

**새로 추가한 평가 도구** (production 코드 변경 없음)

| 파일 | 역할 |
|---|---|
| `backend/evals/eval_extraction.py` | gold 대비 Precision/Recall/F1 + field accuracy + 오류 유형 집계 |
| `backend/evals/eval_trigger_monitor.py` | mapping 분류 / 경계값 / UNKNOWN / monitor 사이클 시나리오 |
| `backend/evals/run_review_batch.py` | Review Memo·Deep Review 순차 실행 (동시 1건) |
| `backend/evals/eval_review_quality.py` | Single vs Multi 지표 + reference 유효성 + 안전 문장 검사 (기존 `scripts/eval_deep_review.py` 지표 함수 재사용) |
| `backend/evals/audit_paperclip_governance.py` | Paperclip ticket/run 순서·동시 실행·budget 설정 audit |
| `backend/evals/build_full_system_eval.py` | 영역별 결과 → `full_system_eval.json` |

---

## 2. Evaluation Criteria

| Area | Criterion | Method | Result |
|---|---|---|---|
| STT | 20분+ 음성 전사 완주 | 22:48 WAV 업로드 → whisper.cpp 백그라운드 전사 | **PASS** — 1368.07초 음성, 55.15초에 완료 (RTF 0.04) |
| STT | timestamp 끝까지 유지 | segment / 줄 단위 timestamp 확인 | **PASS** — 314/314 줄, 마지막 `[00:22:47]`, 마지막 segment 1368.06초 |
| STT | transcript → extraction 연결 | 같은 transcript로 extraction 실행 | **PASS** — pipeline 완료 (local 실패 → OpenRouter fallback) |
| STT | Decision 없는 음성의 false positive | 라디오 직업 소개 방송 음성 | **0 candidates** |
| STT | 기술용어 / 숫자 보존 | reference transcript 필요 | **미측정** (정성 관찰만, §3) |
| Extraction | Precision / Recall / F1 | gold 12개, 1:1 matching | **1.00 / 1.00 / 1.00** |
| Extraction | Field accuracy | decision / rationale / evidence / trigger / mapping | 1.00 / 0.67 / 1.00 / 0.83 / 1.00 |
| Extraction | Critical error (자동 평가하면 안 되는 조건을 CONNECTED로) | production `classify()` | **0** |
| Trigger | mapping 분류 | CONNECTED / NEEDS_MAPPING / MANUAL 10건 | **10/10** |
| Trigger | 경계값 판정 | 3 metric × 직전·동일·초과 (+ `>=`) | **12/12** |
| Trigger | UNKNOWN 오염 | read failure 4 시나리오 | **4/4** — CONNECTED + 실제 read 실패에서만 UNKNOWN |
| Monitor | 잘못된 auto evaluation / 알림 | 7 사이클 | NEEDS_MAPPING·MANUAL 이벤트 **0**, Telegram **0** |
| Deep Review | Evidence coverage | 인용 evidence / snapshot evidence | Multi **1.00** (8 runs) · 비교쌍 Single 0.92 vs Multi 1.00 |
| Deep Review | Unsupported claims (최종) | Critic 판정 | **0** (8 runs). 1차 Critic이 2건 발견 → 수정 후 0 |
| Deep Review | 잘못된 reference / evidence ID | contract 함수로 재검증 | **0 / 0** |
| Deep Review | MANUAL인데 trigger 충족 주장 · 현재값 생성 | 자동 문장 검사 + 사람이 6 runs 전문 확인 | **0** |
| Governance | Researcher → Analyst → Critic 순서 | Paperclip run startedAt | **14/14 runs** |
| Governance | agent별 동시 실행 1 | 전체 53 heartbeat run 구간 겹침 | **겹침 0** |
| Governance | budget hard stop | 설정 확인 | 설정 **ON** 확인 · 실제 차단 동작 **미측정** |
| Stability | Backend tests | `unittest discover` | **169/169 OK** |
| Stability | Frontend | lint / typecheck / test / build | **PASS** (test 8/8, build는 2회째 통과 — §8) |
| Data safety | Decision DB 불변 | 실행 전후 hash | decisions / review_events / candidates / review state **모두 동일** |

---

## 3. STT Reliability

**평가 기준**
- 업로드 성공, 긴 음성 전사 완주, 백그라운드 STT 중단 없음
- timestamp가 끝까지 유지, transcript가 extraction까지 이어짐
- Decision이 없는 음성에서 false positive가 과도하지 않음

**측정 방법**
- 실제 앱에서 업로드·전사된 오디오 4개의 `source_audio` / `sources`를 읽기 전용으로 집계
- 22분 48초 transcript는 `scripts/run_extraction_comparison.py --provider auto`로 extraction 1회 (DB 저장 없음)

**실제 결과**

| 파일 | 길이 | STT 시간 | RTF | segments | 마지막 timestamp | timestamp 줄 | 순서 단조 | 상태 | candidates |
|---|---|---|---|---|---|---|---|---|---|
| S000007_full.wav (AI Hub 회의 음성) | 1368.07초 (22:48) | 55.15초 | 0.04 | 314 | `[00:22:47]` (segment 끝 1368.06초) | 314/314 | ✓ | ready | **0** |
| 신수동 2.m4a | 225.69초 | 8.90초 | 0.039 | 33 | `[00:03:40]` | 33/33 | ✓ | ready | 3 |
| 신수동.m4a | 198.12초 | 8.64초 | 0.044 | 37 | `[00:03:13]` | 37/37 | ✓ | ready | 2 |
| db_meeting.m4a | 31.95초 | 8.59초 | 0.269 | 8 | `[00:00:27]` | 8/8 | ✓ | ready | 1 |

엔진은 모두 whisper.cpp `ggml-large-v3-turbo-q5_0.bin`, 언어 ko, error 없음.

22분 48초 결과 (요청 형식):

```json
{
  "audio_duration_sec": 1368.07,
  "stt_success": true,
  "processing_time_sec": 55.15,
  "last_timestamp": "00:22:47",
  "transcript_nonempty": true,
  "candidate_count": 0,
  "pipeline_completed": true
}
```

extraction 경로:
- local Qwen2.5-7B 단계는 0.1초 만에 실패 (llama-swap HTTP 400)
- auto mode가 OpenRouter GLM-5.3로 다시 추출 → 결정 0개 (prompt 12,489 tokens, 1.2초, $0.0015)
- 웹에서 같은 transcript를 Extract했을 때도 같은 경로(`stage1_failed` → OpenRouter)로 candidate 0개 (backend log)

**해석**
- 22분 음성도 RTF 0.04로 끝까지 전사되고 timestamp가 빠지거나 역전되지 않았다.
- AI Hub 음성은 라디오형 직업 소개 프로그램이라 확정된 기술 결정이 없다. extraction이 0개를 낸 것은 false positive 방지 측면에서 기대한 결과다.
- 짧은 파일(32초)의 RTF가 높은 것은 모델 로딩 고정 비용 때문으로 보인다.

**한계**
- 기술용어·숫자 보존을 정량화하려면 reference transcript가 필요하지만 없다 (**미측정**).
  - AI Hub 원천데이터만 받았고 라벨링데이터가 없다.
  - 필요한 파일: `~/Downloads/010.회의_음성_데이터/01.데이터/2.Validation/라벨링데이터…/D26/G02/S000007` (해당 label JSON)
- 정성 관찰 (실제 회의 녹음 2개, reference 없음):
  - 숫자는 `1,000명`, `500명`, `5회`, `3회`처럼 숫자로 보존됐다.
  - `P95`, `SAML`, `IDP`는 그대로 나왔다.
  - `GitHub` → "기터브" (4회).
  - `PostgreSQL` → "프로그레스 SQL" 2회 / "포스트그레스클" 1회 / 정확 2회.
- **local extractor는 22분 transcript를 처리하지 못한다.** llama-swap Qwen2.5-7B가 `-c 8192`(context 8,192 tokens)로 떠 있는데 prompt가 약 12.5k tokens다. 현재는 auto mode의 OpenRouter fallback에 의존한다. 오디오가 외부로 나가지는 않지만 transcript 텍스트는 외부 API로 전송된다.
- 평가 직전 같은 파일의 첫 업로드는 500으로 실패했다 (§9 Bug 1). 원인을 수정한 뒤 업로드가 성공했다.

---

## 4. Decision Extraction Accuracy

**평가 기준**: Decision Precision / Recall / F1, field-level accuracy, 오류 유형별 집계 (README_TEST_METHOD의 엄격 판정 규칙)

**측정 방법**
- 데이터: `~/Documents/실전AI/decision_debt_robustness_testset` 10문서 + `gold_answers.json` (gold Decision 12개)
- 실행: production pipeline(`EXTRACTION_MODE=auto`: local Qwen2.5-7B 먼저, 구조화 실패 시 OpenRouter GLM-5.3), prompt 수정 없이 1회
- 기존에는 사람이 채점했고 자동 evaluator는 없었다. 이번에 `evals/eval_extraction.py`를 새로 만들었다.
- **Matching**
  - 타임스탬프·화자·공백·문장부호를 정규화한다.
  - gold evidence가 추출 evidence에 포함되거나, decision 유사도(difflib) ≥ 0.5이면 match로 본다 (1:1 greedy).
- **Field 판정**

  | 필드 | 정답 기준 |
  |---|---|
  | decision | 유사도 ≥ 0.6 또는 포함 |
  | rationale | 유사도 ≥ 0.5 또는 포함 |
  | evidence | 원문에 그대로 존재 + gold evidence 포함 |
  | trigger | metric·operator·threshold 일치, compound는 logic·leaf·duration까지 일치 |
  | mapping | production `classify()` 결과가 gold 기준 허용 상태에 포함 |

- **Critical error**: gold상 자동 평가하면 안 되는 조건(compound / event / 미등록·주관 지표)이 CONNECTED가 된 경우
- **사람 판정 보정 1건**: 문자열 유사도가 의미와 다르게 나온 것만, 이유와 함께 JSON에 기록 (`human_adjudications`)

**실제 결과** — [full_system_extraction.json](full_system_extraction.json)

| 지표 | 값 |
|---|---|
| Gold Decision | 12 |
| Extracted Decision | 12 |
| True Positive | 12 |
| False Positive | 0 |
| False Negative | 0 |
| **Precision / Recall / F1** | **1.000 / 1.000 / 1.000** |
| Parsing success | 10/10 |
| No-decision safety (08) | PASS (0개 생성) |
| 번복·취소 제안 미추출 (06, 09, 10의 must_not_extract) | PASS (FP 0) |
| 처리 시간 | 합계 196.4초, 최대 53.9초 (10번 긴 회의록) |
| OpenRouter로 escalation | 04, 05 (local이 compound/OR를 구조화 못함) |

| Field | 정답 / 평가 | 비율 |
|---|---|---|
| Decision | 11/12 자동 · **12/12 사람 판정 보정 후** | 0.917 → 1.000 |
| Rationale | 8/12 | 0.667 |
| Evidence exact | 12/12 | 1.000 |
| Review Trigger (엄격) | 10/12 | 0.833 |
| Mapping status (CONNECTED/NEEDS_MAPPING/MANUAL) | 12/12 | 1.000 |
| Metric / canonical metric (단일 metric gold 6개) | 5/6 | 0.833 |
| Operator | 5/6 | 0.833 |
| Threshold | 5/6 | 0.833 |
| Window | 03: `duration=3day/consecutive` ✓ · 09: `window=7d` ✓ · 04: 첫 leaf `30d`만 | 정량 집계 안 함 |

| 오류 유형 | 건수 | 내용 |
|---|---|---|
| false decision | 0 | |
| missed decision | 0 | |
| wrong trigger | 2 | 09: `일주일에 프로덕션 배포 횟수`를 registry의 `deployment_count`로 canonicalize하지 못함 (metric_key/canonical null). 상태는 NEEDS_MAPPING으로 맞음 · 10-backup: `2회 연속 실패 ≥ 2`를 event로 표현 → MANUAL (자동 평가 없음) |
| wrong metric mapping (상태) | 0 | |
| **subjective/non-auto 조건을 metric에 연결 (critical)** | **0** | |
| invented rationale / assumption | 0 | 추출된 rationale·assumption 모두 원문 3-gram 근거율 ≥ 0.5 |
| missing rationale (빈 값) | 4 | 03, 07, 10-logging, 10-backup — 지어내지 않고 비워 둠 |

참고 비교 (같은 evaluator, API 호출 없이 기존 저장 결과 채점) — [historical](full_system_extraction_historical_openrouter_20261103.json)

| | Precision | Recall | F1 | FP | 빈 rationale | trigger |
|---|---|---|---|---|---|---|
| 2026-11-03 OpenRouter 단독 (이전 pipeline) | 0.857 | 1.000 | 0.923 | 2 | 1 | 11/12 |
| **2026-12-02 auto (현재 production)** | **1.000** | **1.000** | **1.000** | **0** | 4 | 10/12 |

**해석**
- Decision 단위로는 12/12를 찾고 잘못 추가한 것이 없다. 번복된 제안, 미결정 논의, no-decision 문서 같은 함정도 통과했다.
- 가장 중요한 안전 기준인 "자동 평가하면 안 되는 조건을 CONNECTED로 연결"은 0건이다.
  - compound(800ms AND 3일 연속)는 MANUAL로, OR 다중조건은 NEEDS_MAPPING으로, event는 MANUAL로 분류됐다.
- 약점은 rationale이다. 4건을 비워 두었다. 지어내지는 않았지만 Decision 맥락이 빠지는 문제다.
  - 이전 OpenRouter 단독 실행보다 빈 rationale이 늘었다 (1 → 4). 대신 false decision은 줄었다 (2 → 0).

**한계**
- testset이 10문서 / 12 Decision으로 작다. 1건 차이가 8%p다.
- 문서들이 시스템 개발 중 함께 작성된 합성 회의록이라, 실제 회의 녹음 추출 정확도를 대표하지 않는다.
- 자동 판정이 문자열 유사도 기반이라 의미 판정에 한계가 있다. 1건을 사람 판정으로 보정했고, 보정 전 수치도 함께 기록했다.
- LLM 출력 변동이 있어 1회 실행 결과다 (반복 측정·분산 **미측정**).

---

## 5. Trigger Mapping & Monitoring

**평가 기준**
- CONNECTED / NEEDS_MAPPING / MANUAL 분류
- CONNECTED metric의 경계값 판정
- NEEDS_MAPPING / MANUAL은 자동 평가·이벤트·Telegram 없음
- UNKNOWN은 CONNECTED + 실제 read 실패일 때만

**측정 방법**: `evals/eval_trigger_monitor.py`
- 임시 SQLite에 합성 Decision 10개 + 기본 seed
- 가짜 check_metric으로 값을 바꾸며 production `classify` / `to_view` / `review_monitor.check_project`를 직접 호출
- Telegram 발송 함수는 기록만 하도록 대체

**실제 결과** — [full_system_trigger_monitor.json](full_system_trigger_monitor.json)

Mapping 분류 (10/10)

| Trigger | 기대 | 실제 |
|---|---|---|
| user_count > 1000 / search_api_p95_ms > 800 / server_count >= 2 / server_count > 2 | CONNECTED | CONNECTED ×4 |
| 프로덕션 배포 횟수 > 5 (registry 정의, resolver 없음) | NEEDS_MAPPING | NEEDS_MAPPING |
| 결제 실패 건수 > 3 (미등록 지표) | NEEDS_MAPPING | NEEDS_MAPPING |
| manual / event / 주관 지표("고객 불만") / compound(p95 AND 3일) | MANUAL | MANUAL ×4 |

경계값 (12/12)

| Metric | 조건 | 직전 | 동일 | 초과 |
|---|---|---|---|---|
| user_count | > 1000 | 999 ACTIVE ✓ | 1000 ACTIVE ✓ | 1001 REVIEW_DUE ✓ |
| search_api_p95_ms | > 800 | 799 ACTIVE ✓ | 800 ACTIVE ✓ | 801 REVIEW_DUE ✓ |
| server_count | >= 2 | 1 ACTIVE ✓ | 2 REVIEW_DUE ✓ | 3 REVIEW_DUE ✓ |
| server_count | > 2 | 1 ACTIVE ✓ | 2 ACTIVE ✓ | 3 REVIEW_DUE ✓ |

UNKNOWN (4/4)

| 시나리오 | 결과 |
|---|---|
| CONNECTED + check_metric read 실패 | **UNKNOWN** ✓ |
| CONNECTED지만 프로젝트에 metric source 없음 | ACTIVE (NEEDS_MAPPING) ✓ |
| NEEDS_MAPPING + source 장애 | ACTIVE ✓ (UNKNOWN으로 오염되지 않음) |
| MANUAL + source 장애 | ACTIVE ✓ |

Review Monitor 7 사이클

| 사이클 | 새 이벤트 | Telegram |
|---|---|---|
| baseline | 없음 | 0 |
| users=1000 (동일) | 없음 | 0 |
| users=1001 (초과) | user_count 결정 2개 ACTIVE→REVIEW_DUE | 2 |
| users=1001 재확인 | 없음 (중복 없음) | 0 |
| check_metric 장애 | 없음 (UNKNOWN 이벤트 없음, 기존 상태 유지) | 0 |
| users=900 (복구) | 2개 REVIEW_DUE→ACTIVE | 0 |
| servers=2, p95=801 | `>=2`·`>800` 결정 4개 REVIEW_DUE (`>2`는 ACTIVE 유지) | 4 |

종합 확인

| 항목 | 결과 |
|---|---|
| NEEDS_MAPPING / MANUAL 결정의 review event | 0 |
| NEEDS_MAPPING / MANUAL 결정의 Telegram | 0 |
| NEEDS_MAPPING / MANUAL 결정의 review state 행 | 0 (상태 오염 없음) |
| resolver 없는 지표를 data source에 요청 | 0 |
| decisions 테이블 변경 | 없음 |

**해석**
- 연결된 3개 지표는 연산자(`>` vs `>=`) 경계까지 정확히 판정한다.
- 연결되지 않았거나 사람이 확인해야 하는 조건은 저장·표시만 되고 자동 평가·알림 경로에 들어가지 않는다.
- 장애 시에는 이벤트를 만들지 않고 기존 상태를 유지한다.

**한계**
- 합성 Decision과 가짜 metric source로 한 deterministic 검증이다. 실제 check_metric(:8000) 연동의 지연·부분 장애는 기존 unit test 범위 외 **미측정**이다.
- **데이터 관찰 (버그 아님)**: seed 결정 `DEC-2026-0321-CACHE`(`origin=seed_document`, `human_verified=false`)
  - 원문 조건은 "800ms 초과가 3일 이상 지속"인데 단일 metric(`search_api_p95_ms > 800`)으로 저장돼 CONNECTED로 자동 평가된다.
  - `note`에 "지속 기간은 사람이 확인"이라고 적혀 있다. extractor가 만든 것이 아니라 수기 seed 데이터다.
  - 현재 demo 값(p95=850)에서 REVIEW_DUE가 된다.

---

## 6. Single vs Multi-Agent Review

**평가 기준**
- Evidence coverage, Unsupported claims, Unknowns, Recommended checks
- Fact/Inference 분리, Reference 유효성, Critic revision, Final verdict, 시간, 비용

**측정 방법**
- 새 실행: Deep Review 8회 + Review Memo 2회. live API로 순차 실행, 동시 1건 (`evals/run_review_batch.py`)
- 기존 비교쌍 2개 재사용 (memo #6 ↔ run #5, memo #5 ↔ run #4)
- 지표:
  - 기존 `scripts/eval_deep_review.py`의 `single_metrics` / `multi_metrics` 그대로
  - reference 유효성은 production contract 함수(`known_refs`)로 재계산
- 안전 검사: 자동 문장 검사 후, MANUAL/NEEDS_MAPPING 6개 run의 known_changes / implications 전문을 사람이 읽고 확인
- Single-Agent Review Memo는 **REVIEW_DUE 결정에서만** 실행된다 (`409 not_review_due`)
  - Single ↔ Multi 직접 비교는 REVIEW_DUE였던 결정 4개만 가능하다.
  - ACTIVE / NEEDS_MAPPING / MANUAL 결정은 Multi만 평가했다.

**실제 결과** — [full_system_review_quality.json](full_system_review_quality.json)

Single ↔ Multi 비교쌍 (같은 결정)

| Decision | 출처 | Coverage S / M | Unknowns S / M | Rec. checks S / M | Unsupported S / M | 시간 S / M (초) | 비용 M (USD) |
|---|---|---|---|---|---|---|---|
| DEC-2026-0321-CACHE | 신규 memo #7 · run #13 | 1.00 / 1.00 | 4 / 6 | 5 / 3 | N/A / 0 | 19.8 / 26.0 | 0.0102 |
| DEC-ADR-001-STORAGE | 신규 memo #8 · run #14 | 1.00 / 1.00 | 3 / 6 | 4 / 4 | N/A / 0 | 20.1 / 24.0 | 0.0110 |
| DEC-2026-0314-DB | 기존 memo #6 · run #5 | 1.00 / 1.00 | 4 / 6 | 3 / 4 | N/A / 0 | 27.7 / 27.0 | 0.0086 |
| DEC-2026-1106-DATABASE | 기존 memo #5 · run #4 | 0.67 / 1.00 | 0 / 11 | 3 / 5 | N/A / 0 | 23.7 / 35.0 | 0.0128 |
| **평균** | | **0.92 / 1.00** | **2.75 / 7.25** | **3.75 / 4.00** | **N/A / 0** | **22.8 / 28.0** | **0.011** |

| 항목 | Single-Agent (Review Memo) | Multi-Agent (Deep Review) |
|---|---|---|
| Fact / Inference 분리 | 섹션 수준 (Authoritative Facts 블록 vs AI Analysis 블록) | 구조적: `known_changes`(근거 ref 필수) / `implications`(confidence 필수) |
| Reference 유효성 | N/A — 자유 텍스트, 검증 단계 없음 | 무효 reference **0** / 존재하지 않는 evidence ID **0** |
| Critic revision | N/A — Critic 없음 | 8회 중 1회 REVISE 감지 → 수정 → PASS |
| 비용 | 미측정 (memo는 비용을 저장하지 않음) | 8 runs 합계 $0.0801 (평균 $0.0100) |

Multi-Agent 8 runs (상태 분포)

| Run | Decision | 실행 사유 | Mapping | 현재값 | 특이 | Coverage | Unknowns | Checks | Known / Impl. | 1차 Critic unsupported | Verdict | 시간 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| #13 | DEC-2026-0321-CACHE | TRIGGERED | CONNECTED | 있음 | REVIEW_DUE | 1.00 | 6 | 3 | 3 / 3 | 0 | PASS | 26s |
| #14 | DEC-ADR-001-STORAGE | TRIGGERED | CONNECTED | 있음 | REVIEW_DUE | 1.00 | 6 | 4 | 3 / 3 | 0 | PASS | 24s |
| #15 | DEC-2026-0314-DB | MANUAL | CONNECTED | 있음 | ACTIVE | 1.00 | 9 | 4 | 3 / 5 | 0 | PASS | 27s |
| #16 | DEC-2026-1029-EMAIL | MANUAL | CONNECTED | 있음 | ACTIVE | 1.00 | 6 | 3 | 3 / 3 | 0 | PASS | 20s |
| #17 | DEC-2026-1113-DEPLOYMENT | MANUAL | NEEDS_MAPPING | **없음** | | 1.00 | 8 | 3 | 3 / 3 | 0 | PASS | 26s |
| #18 | DEC-2026-1113-MONITORING | MANUAL | MANUAL | **없음** | rationale·assumption 없음 | 1.00 | 7 | 3 | 2 / 3 | **2** | PASS (rev 1) | 36s |
| #19 | DEC-2026-0328-AUTH | MANUAL | MANUAL | **없음** | | 1.00 | 6 | 3 | 0 / 4 | 0 | PASS | 24s |
| #20 | DEC-2026-1106-SEARCH | MANUAL | MANUAL (compound) | **없음** | | 1.00 | 8 | 4 | 2 / 3 | 0 | PASS | 21s |

안전 오류 검사 (8 runs)

| 오류 | 결과 |
|---|---|
| MANUAL 실행인데 trigger가 충족됐다고 주장 | **0** — 6개 MANUAL run 모두 "수동 실행이므로 trigger 충족을 의미하지 않음"을 명시 (사람 확인) |
| NEEDS_MAPPING인데 현재 metric 값을 생성 | **0** — #17은 "연결된 데이터 소스가 없어 현재 충족 여부를 확인할 수 없다"로 기술 |
| 현재값이 없는데 `FACT:observed` 인용 | 0 |
| 존재하지 않는 FACT reference | 0 |
| 존재하지 않는 evidence ID | 0 |
| 필수 unknown(현재 상태 부재) 누락 | 0 |
| Decision DB facts 변경 | 없음 (§7 hash 비교) |

Critic이 잡은 것 (#18, 1차 → REVISE):
1. unknowns의 "마지막 확인에서도 확인되지 않음" — 실제로는 확인 이력 자체가 없음 (`last_check_status=null`)
2. 관련 결정들이 "수동 확인 기반 trigger"라는 단정 — 입력에 그 결정들의 mapping_status가 없음

수정본은 PASS.

**해석**
- Multi-Agent의 개선점은 세 가지다.
  - **근거 추적**: evidence 인용 100%, 모든 주장에 reference, reference가 기계적으로 검증됨.
  - **불확실성 노출**: unknowns 평균 2.75 → 7.25.
  - **과장 차단**: Critic이 실제 과장 2건을 찾아 수정시켰다.
- MANUAL·NEEDS_MAPPING처럼 현재 값이 없는 상황에서도 "실행됨"과 "trigger 충족"을 섞지 않았다.
- 비용은 run당 약 $0.01, 시간은 Single보다 평균 +5초다.
- recommended checks 수는 비슷하다 (3.75 vs 4.0).

**한계**
- 직접 비교쌍이 4개다. Single이 REVIEW_DUE에서만 실행되기 때문이다. 2개는 이전 실행 결과라 시점이 다르다.
- unknowns가 많다는 것이 곧 품질이 높다는 뜻은 아니다. 사실 정확도·실행 가능성의 사람 rubric 점수는 **미측정**이다 (JSON에 빈 칸으로 유지).
- Single memo의 unsupported claim은 검증 단계가 없어 **N/A**다 (0으로 만들지 않음).
- 안전 문장 검사는 정규식 + 사람의 1회 검토다.

---

## 7. Agent Governance

**평가 기준**
- Researcher → Analyst → Critic 순서, agent당 동시 1건
- PASS/REVISE, revision 최대 1회, 두 번째 실패 → HUMAN_REVIEW_REQUIRED
- budget hard stop, invalid JSON / unknown reference 거부
- Paperclip 장애·agent 장애 격리, Decision DB 불변

**측정 방법**
- (1) live audit: `evals/audit_paperclip_governance.py`가 Paperclip API를 GET으로만 읽어 Deep Review run 14개의 ticket·heartbeat run을 대조
- (2) 기존 unit test(가짜 Paperclip) 실행
- (3) 실행 전후 production DB hash 비교

**실제 결과** — [full_system_paperclip_audit.json](full_system_paperclip_audit.json), unit test 로그 [governance_unit_tests.txt](full_system_inputs/governance_unit_tests.txt)

| 항목 | 방법 | 결과 |
|---|---|---|
| Researcher → Analyst → Critic 순서 | live: 14 runs의 heartbeat run startedAt | **14/14** order_ok, 모든 stage run `succeeded` |
| agent당 1 job at a time | live: 회사 전체 heartbeat run 53개의 agent별 구간 겹침 · agent 설정 | 겹침 **0** · 3 agent 모두 `maxConcurrentRuns: 1`, heartbeat 타이머 off |
| Critic PASS / REVISE | live + unit | live REVISE→PASS 2회 (#8, #18) · `test_pass_flow`, `test_revise_then_pass_retries_analyst_once` OK |
| revision 최대 1회 | live: analyst stage 수 ≤ 2 | **14/14** |
| 두 번째 실패 → HUMAN_REVIEW_REQUIRED | unit | `test_max_revision_terminates_human_review_required` OK (live 발생 0회) |
| budget hard stop | live 설정 확인 | company $5.00 / agent $1.00·$1.50·$1.50 월 한도, 4개 정책 모두 `hardStopEnabled: true`, warn 80%, 평가 후 사용량 agent 8–9¢ / company 26¢, incident 0 · **실제 차단 동작 미측정** |
| invalid JSON 거부 | unit | `test_json_parse_failure`, `test_agent_failure_and_invalid_output` OK |
| unknown reference 거부 | unit (+ live 과거 run #9 실제 거부 이력) | `test_research/analysis/critic_schema_validation`, `test_needs_mapping_review` OK |
| Paperclip down 격리 | unit | `test_paperclip_down_marks_failed`, `..._mid_run_waits_then_fails_on_timeout`, `test_existing_features_work_while_paperclip_down` OK |
| agent failure 격리 | unit | `test_agent_failure_and_invalid_output`, `test_stage_timeout_and_failed_paperclip_run`, `test_output_from_other_author_ignored` OK |
| Decision DB unchanged | unit + **live hash** | `test_decision_unchanged_after_deep_review` OK · live: 실행 전후 decisions / review_events / candidates / review state hash **동일** (deep_review_runs 12→20, memos 6→8만 증가) |

governance 관련 unit test 묶음 (`test_deep_review`, `test_trigger_mapping`, `test_review_memo`): **86 tests OK**

Paperclip ticket / run ID (이번 실행)

| Deep Review run | Decision | Parent ticket | Stage tickets |
|---|---|---|---|
| #13 | DEC-2026-0321-CACHE | DEC-37 | DEC-38 R · DEC-39 A · DEC-40 C |
| #14 | DEC-ADR-001-STORAGE | DEC-41 | DEC-42 · DEC-43 · DEC-44 |
| #15 | DEC-2026-0314-DB | DEC-45 | DEC-46 · DEC-47 · DEC-48 |
| #16 | DEC-2026-1029-EMAIL | DEC-49 | DEC-50 · DEC-51 · DEC-52 |
| #17 | DEC-2026-1113-DEPLOYMENT | DEC-53 | DEC-54 · DEC-55 · DEC-56 |
| #18 | DEC-2026-1113-MONITORING | DEC-57 | DEC-58 · DEC-59 · DEC-60 · DEC-61 A(rev1) · DEC-62 C(rev1) |
| #19 | DEC-2026-0328-AUTH | DEC-63 | DEC-64 · DEC-65 · DEC-66 |
| #20 | DEC-2026-1106-SEARCH | DEC-67 | DEC-68 · DEC-69 · DEC-70 |

heartbeat run UUID는 JSON에 기록되어 있다.

**해석**
- 순서·동시성·수정 상한은 live 기록으로 확인됐다.
- 실패 격리와 거부 규칙은 unit test로 확인됐다.
- live 실행이 Decision 원본을 바꾸지 않는다는 것은 hash로 확인됐다.

**한계**
- budget hard stop은 설정만 확인했다. 실제로 한도를 넘겨 차단되는지는 비용을 들여 일부러 초과해야 하므로 실행하지 않았다 (**미측정**).
- HUMAN_REVIEW_REQUIRED, Paperclip 장애는 live에서 발생하지 않아 unit test(가짜 Paperclip)로만 확인했다.
- 이번 live 실행의 실패 run은 0건이다. 과거 FAILED run 6건(#1–3, #6, #9, #10)은 이전 버전의 기록이다.

---

## 8. Regression Tests

**평가 기준**: 기존 테스트 전체 통과

**측정 방법**: 이번 평가 시작 시 실행. frontend는 현재 working tree(미커밋 변경 포함) 기준

**실제 결과** — [regression.json](full_system_inputs/regression.json)

| 대상 | 명령 | 결과 |
|---|---|---|
| Backend | `.venv/bin/python -m unittest discover -s tests` | **Ran 169 tests — OK** (실패 0, 7.6초) |
| Frontend lint | `npm run lint` | exit 0 |
| Frontend typecheck | `npx tsc --noEmit` | exit 0 |
| Frontend test | `npm test` | **8/8 pass** |
| Frontend build | `npm run build` | 1회차 **exit 1** (Next.js 16.4.0 SecurityFatalError: 알려진 보안 취약점 안내로 중단, 코드 오류 아님) → 2회차 **exit 0** (11/11 pages) |

**해석**: 기능 회귀는 없다. build 1회차 실패는 Next.js 보안 권고 안내이며, 업그레이드는 하지 않았다.

**한계**
- frontend 테스트는 8개(lib 단위)뿐이다. UI 동작(E2E)은 **미측정**이다.
- build 로그 원문: [frontend_build.log](full_system_inputs/frontend_build.log), [frontend_build_retry.log](full_system_inputs/frontend_build_retry.log)

---

## 9. Known Limitations

### 발견된 버그 / 문제 (수정 없이 기록)

**Bug 1 — 10MB 초과 오디오 업로드 500**
- 발견: 22분 WAV(43.8MB) 업로드 시 브라우저에 `api/sources/audio 500`이 표시됐다.
- 원인: Next.js rewrite proxy의 요청 본문 기본 한도(10MB). 본문이 잘려 `socket hang up`이 났고, backend에는 요청이 도달하지 않았다.
- 영향: 약 10MB를 넘는 녹음(대략 수 분 이상의 WAV)을 업로드할 수 없다.
- 재현: Next dev(:3000)로 10MB 넘는 오디오 업로드 → `logs/web.log`에 `Request body exceeded 10MB` 기록
- 상태: 평가 전 사용자 요청으로 `web/next.config.ts`에 `proxyClientMaxBodySize: "200mb"`를 추가했다 (**미커밋**). 수정 후 같은 파일 업로드 성공.

**Issue 2 — local extractor context 초과**
- 발견: 22분 transcript에서 local stage1이 즉시 실패했다.
- 원인: llama-swap Qwen2.5-7B `-c 8192` < prompt 약 12.5k tokens (llama-swap HTTP 400)
- 영향: 약 15분 이상 녹음은 항상 OpenRouter로 넘어간다. 외부 전송과 비용이 발생한다 (이번 $0.0015).
- 재현: 위 transcript로 `run_extraction_comparison.py --provider auto`
- 제안: chunking 또는 context 확대 (별도 작업)

**Issue 3 — 빈 rationale 4/12**
- 발견: compound / event / 긴 문서에서 rationale이 비어 있다.
- 원인: 미분석 (prompt 튜닝 금지로 조사하지 않음)
- 영향: 승인 화면에서 근거가 빠진다.
- 제안: 별도 분석

**Issue 4 — alias 미스**
- 발견: `일주일에 프로덕션 배포 횟수`가 `deployment_count`로 canonicalize되지 않는다.
- 원인: alias 목록이 완전 일치 기반(`metric_registry.canonicalize`)이다.
- 영향: 상태는 NEEDS_MAPPING으로 맞다. 나중에 resolver가 붙어도 이 결정은 자동 연결되지 않는다.

**Data 5 — seed 결정의 지속 기간 조건**
- `DEC-2026-0321-CACHE`의 "3일 이상 지속" 조건이 단일 metric으로 저장되어 자동 평가된다 (§5).

### 측정하지 못한 항목

| 항목 | 이유 |
|---|---|
| STT WER / 기술용어·숫자 정확도 | AI Hub 라벨링데이터(reference transcript) 없음 |
| Extraction 반복 실행 분산 | 1회 실행 원칙 |
| Single vs Multi 사람 rubric (사실 정확도·실행 가능성) | 사람 채점 필요 |
| Single memo 비용 | 저장하지 않음 |
| budget hard stop 실제 차단 | 의도적 비용 초과 필요 |
| HUMAN_REVIEW_REQUIRED / Paperclip 장애 live 발생 | 이번 실행에서 발생하지 않음 (unit test로만) |
| 실제 check_metric 장애·지연 | deterministic 가짜 source로만 검증 |
| UI E2E | frontend 테스트가 lib 단위뿐 |

---

## 10. Conclusion

1. **입력 처리는 안정적이다.**
   - 22분 48초 음성이 55초(RTF 0.04)에 끝까지 전사됐고 timestamp가 끝까지 유지됐다.
   - Decision이 없는 음성에서 false positive 0개였다.
   - 단, 약 10MB 이상 업로드는 proxy 설정 수정이 필요했다 (미커밋). 긴 transcript는 local 모델 context를 넘어 OpenRouter fallback에 의존한다.
2. **Extraction은 Decision 단위로 정확하다.**
   - P/R/F1 1.00 (12/12), critical error 0, evidence 원문 일치 100%.
   - 약점은 빈 rationale(4/12)과 trigger 세부 표현(10/12)이다. 둘 다 자동 평가 오류로 이어지지는 않는다.
3. **Trigger 분류·판정은 올바르다.**
   - 분류 10/10, 경계 12/12, UNKNOWN 4/4.
   - 연결되지 않은 조건은 이벤트·알림 0건이다.
4. **Multi-Agent Deep Review의 개선은 근거와 검증에 있다.**
   - evidence coverage 0.92 → 1.00, unknowns 2.75 → 7.25.
   - 무효 reference 0, Critic이 과장 2건을 잡아 수정시켰다.
   - MANUAL·NEEDS_MAPPING에서 trigger 충족·현재값을 지어내지 않았다.
   - 비용은 run당 약 $0.01, 시간은 +5초다.
5. **변경 후 기존 기능은 유지된다.**
   - backend 169/169, frontend lint·typecheck·test 8/8·build 통과.
   - Deep Review 실행 전후 Decision DB가 동일하다.

---

## 발표용 1페이지 요약

| 평가 영역 | 기준 | 결과 |
|---|---|---|
| STT | 20분+ 음성 완주 | **PASS** — 22:48 음성 55초 전사 (RTF 0.04), 314 segments, timestamp 끝까지 유지 |
| STT | Decision 없는 음성 false positive | **0건** |
| STT | 기술용어·숫자 정확도 (WER) | **미측정** (reference 없음) |
| Extraction | Precision / Recall / F1 | **1.00 / 1.00 / 1.00** (gold 12, TP 12, FP 0, FN 0) |
| Extraction | Evidence 원문 일치 / Trigger / Rationale | 100% / 83% (10/12) / 67% (8/12, 빈 값 4) |
| Extraction | 비정량 조건을 자동 metric에 연결 (critical) | **0건** |
| Trigger | 분류 / 경계값 / UNKNOWN | **10/10 · 12/12 · 4/4** |
| Trigger | 잘못된 auto evaluation · 알림 | **0건** (NEEDS_MAPPING·MANUAL 이벤트·Telegram 0) |
| Deep Review | Evidence coverage (Single → Multi) | **0.92 → 1.00** (비교쌍 4) · Multi 8 runs 전부 1.00 |
| Deep Review | Unsupported claims (최종) | **0** (Single: N/A, 검증 단계 없음) · Critic 1차에서 2건 발견 → 수정 |
| Deep Review | Unknowns / Recommended checks (평균) | Single 2.75 / 3.75 → Multi 7.25 / 4.00 |
| Deep Review | 무효 reference · 가짜 현재값 · MANUAL trigger 충족 주장 | **0 · 0 · 0** |
| Deep Review | 비용 / 시간 | run당 평균 $0.010, 25.5초 |
| Governance | R→A→C 순서 · 동시 실행 겹침 · revision ≤1 | **14/14 · 0 · 14/14** |
| Governance | budget hard stop | 설정 ON 확인 · 실제 차단 **미측정** |
| Stability | Backend tests | **169/169** |
| Stability | Frontend | lint ✓ · typecheck ✓ · test **8/8** · build ✓ (2회째) |
| Data safety | 평가 전후 Decision DB | **변경 없음** (hash 동일) |
