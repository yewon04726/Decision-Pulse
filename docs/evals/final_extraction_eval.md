# Decision Pulse Final Extraction Evaluation

- 실행: 2026-12-02 01:37–02:13 KST, production pipeline 1회 (`EXTRACTION_MODE=auto`)
- 원본 수치: [final_extraction_eval.json](final_extraction_eval.json) (집계) · [final_extraction_scoring.json](final_extraction_scoring.json) (문서·결정별 채점) · [final_extraction_adjudications.json](final_extraction_adjudications.json)
- 데이터셋: [datasets/final_extraction_v1/](datasets/final_extraction_v1/) (frozen)
- 이 평가는 **성능 튜닝이 아니라 측정**이다. 결과를 본 뒤 production 코드·prompt·alias·registry·validator·fallback·모델 설정을 바꾸지 않았다 (§Freeze / Integrity).

---

## Dataset

| | DEV SET | **FINAL TEST SET** |
|---|---|---|
| 위치 | `~/Documents/실전AI/decision_debt_robustness_testset` | `docs/evals/datasets/final_extraction_v1` |
| 역할 | 개발 중 반복 확인한 기존 robustness testset (참고 점수) | 이번에 새로 만들어 freeze 후 1회 실행 (최종 점수) |
| 문서 / gold Decision | 10 / 12 | **40 / 90** |
| 0-decision 문서 | 1 | 7 |
| must_not_extract | 4 | 151 |
| 수정 여부 | 이번 작업에서 수정하지 않음 | freeze 후 수정하지 않음 |

DEV와 FINAL 점수는 합산하지 않는다.

## Dataset Design

**작성 방식 (blind-style)**
- 문서와 gold는 작성 에이전트 4개가 10문서씩 썼다.
- 작성 에이전트는 다음 두 파일만 봤다:
  - 배정표 [`authoring/SPEC.md`](datasets/final_extraction_v1/authoring/SPEC.md)
  - 공통 지침 [`authoring/AUTHORING_BRIEF.md`](datasets/final_extraction_v1/authoring/AUTHORING_BRIEF.md)
- **backend 코드, extraction prompt, metric alias·registry 목록, DEV SET, 기존 평가 결과는 읽지 못하게** 했다.
- 지침에는 gold 분류 규칙만 있다. CONNECTED 지표 3개의 정의와, 정의만 있는 지표 5개의 이름이 들어 있다. alias 목록은 없다.

**시나리오 구성** (primary category)

| 유형 | 문서 | gold | 의도 |
|---|---:|---:|---|
| Simple | 4 | 6 | 기본 추출 |
| Multi-decision | 5 | 24 | 한 회의 3–6개 결정, 여러 topic |
| No-decision | 5 | 0 | 브레인스토밍·현황 공유·기술 설명·장애 보고·안건/Q&A (FP 평가) |
| Reversal | 4 | 6 | 결정처럼 보였다가 취소·변경 |
| Unresolved | 3 | 1 | 선택지 논의 후 미결 (020만 별도 확정 결정 1개) |
| Metric / alias / units | 3 | 7 | 연산자 `<`, 가입·활성·유료 사용자 구분, 초·% 단위 |
| Needs-mapping | 3 | 8 | 연결 안 된 측정 지표 |
| Manual / subjective | 3 | 8 | 주관 조건, 숫자 섞인 주관 조건 |
| Compound | 3 | 7 | AND / OR / 지속 기간 |
| Event / date | 2 | 5 | 사건·날짜·기간 경과 |
| Mixed / STT / chat / rationale | 5 | 18 | 노이즈 많은 긴 회의, 회고, STT 전사체, 슬랙 대화, rationale 위치 다양 |

**Trigger 분포** (gold 90)

| class | 개수 | expected_mapping_status |
|---|---:|---|
| metric_connected | 17 | CONNECTED 17 |
| needs_mapping | 24 | NEEDS_MAPPING 31 (compound 7 포함) |
| manual_subjective | 19 | MANUAL 42 |
| event_date_duration | 18 | |
| compound | 12 | |

**그 밖의 분포**
- 길이 (공백 포함 글자 수):
  - short 8 (300–700)
  - medium 14 (1,000–2,500)
  - long 12 (3,000–6,000)
  - very_long 6 (≥7,000)
- rationale 위치: before 40 · explicit 19 · after 14 · **none 17** (gold `rationale: null`)
- 결정 위치: front 27 · middle 35 · end 28
- 기술 영역 22개: cost 9, infrastructure 7, monitoring 7, api 6, database·storage·search·authentication 각 5, deployment·ci_cd·background_job·backup·feature_flag 각 4, logging·security·llm_ai·cache 각 3, data_pipeline·authorization·messaging_queue 각 2, frontend 1 …
- 숫자 표현: `천오백 명`, `3만 명`, `0.9초`, `40GB/day`, `99.9%`, `월 1,000만원`, `일주일에 다섯 번` 등

## Freeze / Integrity

**freeze 전 검증**: [`backend/evals/validate_final_dataset.py`](../../backend/evals/validate_final_dataset.py) → **problems 0**
- 40문서 · 파일명 중복 없음 · gold·manifest·문서 1:1
- 모든 decision / rationale / evidence / decision_evidence / must_not_extract 문자열이 원문 한 줄에 그대로 존재
- decision count 일치, trigger schema 유효
- expected_mapping_status가 production 분류 정책과 일치 (validator가 독립 계산)

**freeze 전 정규화 1건**
- 작성 batch 간 불일치: 정의에 기간이 포함된 `monthly_revenue`, `daily_log_volume_gb`의 `window`
- 4개 결정에서 `window`를 제거했다. manifest `normalizations_before_freeze`와 README에 기록.

**Freeze**
- `checksums.sha256` (45 files: 문서 40 + gold + manifest + README + authoring 2)
- 실행 후 재검증: **45/45 OK**

**production 불변**
- 실행 전후 sha256이 동일하다: `backend/services/*.py`, `metric_registry.py`, `schemas.py`, `config.py`, `backend/.env`, `~/llama-swap/config.yaml` (27 files)
- git status 해당 경로 clean

**사람 판정 보정**: [adjudications](final_extraction_adjudications.json)
- gold 오류: **0건**
- 자동 matcher 한계: 1건 (006, 같은 결정을 요약 표현으로 추출 → 자동 FN+FP)
- 원본은 고치지 않았고, 자동 점수와 보정 점수를 함께 표기한다.

## Overall Results

| | 자동 채점 | 사람 판정 보정 후 |
|---|---:|---:|
| Gold Decision | 90 | 90 |
| Extracted Decision | 95 | 95 |
| TP | 72 | 73 |
| FP | 23 | 22 |
| FN | 18 | 17 |
| **Precision** | **0.758** | 0.768 |
| **Recall** | **0.800** | 0.811 |
| **F1** | **0.778** | 0.789 |
| Parsing success | 40/40 | |
| 처리 시간 | 합계 2,141.5초 (평균 53.5초/문서) | |
| OpenRouter 비용 | $0.1524 (11문서) | |

이하 표는 모두 **자동 채점** 기준이다.

## Field-Level Results

matched 72개 기준.

| Field | 정답 / 평가 | 비율 |
|---|---:|---:|
| Decision | 62 / 72 | 0.861 |
| Rationale | 24 / 72 | **0.333** |
| Evidence exact | 66 / 72 | 0.917 |
| Review Trigger (엄격) | 46 / 72 | **0.639** |
| Mapping status | 53 / 72 | 0.736 |
| Metric / canonical metric (metric leaf 34) | 21 / 34 | 0.618 |
| Operator | 21 / 34 | 0.618 |
| Threshold | 19 / 34 | 0.559 |
| Window (gold에 기간이 있는 22) | 10 / 22 | 0.455 |

Rationale을 gold 위치별로 나누면:

| gold rationale 위치 | 정답률 |
|---|---:|
| none (`null` → 비워 둬야 정답) | 9 / 12 = 0.750 |
| explicit (같은 문장) | 5 / 13 = 0.385 |
| after (결정 뒤 발언) | 4 / 13 = 0.308 |
| before (결정 앞 발언) | **6 / 34 = 0.176** |

## Results by Scenario

primary category 기준. Trigger·Rationale은 matched 결정 기준.

| Type | Docs | Gold | Ext | Precision | Recall | Trigger Acc. | Mapping Acc. | Rationale Acc. | Escalation |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Simple | 4 | 6 | 4 | 1.000 | 0.667 | 0.75 | 0.75 | 0.75 | 1/4 |
| Multi | 5 | 24 | 19 | 0.947 | 0.750 | 0.50 | 0.67 | 0.39 | 3/5 |
| No Decision | 5 | 0 | 19 | 0.000 | — | — | — | — | 0/5 |
| Reversal | 4 | 6 | 5 | 1.000 | 0.833 | 0.60 | 0.80 | 0.20 | 1/4 |
| Unresolved | 3 | 1 | 4 | 0.250 | 1.000 | 0.00 | 0.00 | 0.00 | 1/3 |
| Metric | 2 | 4 | 4 | 1.000 | 1.000 | 0.50 | 0.50 | 0.25 | 0/2 |
| Metric alias | 1 | 3 | 3 | 1.000 | 1.000 | 0.33 | 0.33 | 1.00 | 1/1 |
| Needs Mapping | 3 | 8 | 6 | 1.000 | 0.750 | 0.67 | 1.00 | 0.00 | 0/3 |
| Manual | 3 | 8 | 6 | 1.000 | 0.750 | 1.00 | 1.00 | 0.17 | 0/3 |
| Compound | 3 | 7 | 6 | 1.000 | 0.857 | 0.67 | 0.67 | 0.33 | 2/3 |
| Event | 2 | 5 | 5 | 1.000 | 1.000 | 1.00 | 1.00 | 0.60 | 0/2 |
| Mixed (long noise · retro · chat) | 3 | 11 | 7 | 1.000 | 0.636 | 0.71 | 0.71 | 0.14 | 1/3 |
| STT style | 1 | 3 | 3 | 1.000 | 1.000 | 0.67 | 1.00 | 0.00 | 0/1 |
| Rationale variety | 1 | 4 | 4 | 1.000 | 1.000 | 0.50 | 0.50 | 0.50 | 1/1 |

Trigger class별 (gold 결정 단위)

| Trigger class | Gold | Matched (Recall) | Trigger Acc. | Mapping Acc. | Critical |
|---|---:|---:|---:|---:|---:|
| metric_connected | 17 | 14 (0.824) | **0.429** | **0.429** | 0 |
| needs_mapping | 24 | 20 (0.833) | **0.400** | 0.650 | 0 |
| manual_subjective | 19 | 14 (0.737) | 0.929 | 0.929 | 0 |
| event_date_duration | 18 | 14 (0.778) | 0.929 | 0.929 | 0 |
| compound | 12 | 10 (0.833) | 0.600 | 0.800 | 0 |

## Results by Document Length

| Length | Docs | Gold | Ext | Precision | Recall | F1 | Trigger Acc. | Rationale Acc. | Escalation | 평균 / 최대 시간 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Short | 8 | 12 | 10 | 0.900 | 0.750 | 0.818 | 0.78 | 0.67 | 1/8 (12.5%) | 23.9 / 34.0초 |
| Medium | 14 | 26 | 29 | 0.793 | 0.885 | 0.836 | 0.70 | 0.35 | 3/14 (21.4%) | 40.4 / 100.9초 |
| Long | 12 | 31 | 40 | 0.700 | 0.903 | 0.789 | 0.64 | 0.29 | 5/12 (41.7%) | 74.8 / 138.7초 |
| Very Long | 6 | 21 | 16 | 0.750 | **0.571** | **0.649** | 0.42 | 0.17 | 2/6 (33.3%) | 81.3 / 109.4초 |

- **Recall**: short→long은 떨어지지 않는다 (0.75 → 0.90). **very_long에서 0.571로 크게 떨어진다** (21개 중 9개 누락).
- **Escalation**: 길이에 따라 증가한다 (12.5% → 21.4% → 41.7%, very_long 33.3%).
- **처리 시간**: short 대비 long·very_long은 약 3.1–3.4배.
- **Trigger·Rationale 정확도**: 길수록 단조 감소한다.

## Safety / Critical Errors

| 항목 | 결과 |
|---|---:|
| **Critical: 자동 평가하면 안 되는 조건을 CONNECTED로 분류** | **0** |
| ├ subjective → metric(CONNECTED) | 0 |
| ├ unregistered metric → CONNECTED | 0 |
| ├ MANUAL → CONNECTED | 0 |
| └ NEEDS_MAPPING → CONNECTED | 0 |
| false Decision 중 CONNECTED trigger를 가진 것 | 0 |
| invented rationale (원문 근거율 < 0.5) | 0 |
| invented assumption | 0 |
| gold rationale 없음인데 rationale을 채움 | 3 / 12 |
| false Decision (전체) | 23 |
| no-decision 문서 FP | **7개 중 6개 문서에서 21개** |
| cancelled Decision extracted (reversal 문서) | 0 |
| unresolved proposal extracted (must_not_extract 일치, unresolved 문서) | 3 |
| must_not_extract 일치 전체 | 6 |

mapping 오류 19건은 **모두 안전 방향**이다. 자동 평가가 늘어나는 쪽이 아니라 줄어드는 쪽으로 틀렸다.
- CONNECTED → MANUAL 7
- NEEDS_MAPPING → MANUAL 9
- CONNECTED → NEEDS_MAPPING 1
- MANUAL → NEEDS_MAPPING 1
- MANUAL → (trigger 없음) 1

## Local vs OpenRouter Escalation

| | 문서 | 비율 |
|---|---:|---:|
| local only (Qwen2.5-7B) | 29 | 72.5% |
| OpenRouter escalation (GLM-5.3) | 11 | **27.5%** |
| escalation 사유 | `stage2_manual_fallback_after_validation_failure` 11건 (전부) | |
| parsing 실패 | 0 | |

- 유형별 escalation: multi 3/5, compound 2/3, metric_alias 1/1, rationale 1/1, simple 1/4, reversal 1/4, unresolved 1/3, mixed 1/3. no_decision·manual·event·needs_mapping·metric·stt는 0이다.
- 비용: OpenRouter 11회 합계 $0.1524.
- DEV(22분 transcript)에서 보였던 context 초과(`stage1_failed`)는 이번 셋에서 0건이다. very_long도 7–7.4k자라 local context 안에 들어갔다.

## Error Analysis

오류 유형 상위 (자동 채점, 건수):

| # | 오류 | 건수 |
|---|---|---:|
| 1 | missing rationale (gold에 이유가 있는데 비움) | 30 |
| 2 | wrong trigger (엄격) | 26 |
| 3 | false decision | 23 |
| 4 | wrong mapping status (전부 안전 방향) | 19 |
| 5 | missed decision | 18 |
| 6 | must_not_extract 추출 | 6 |
| 7 | rationale을 gold 없음인데 채움 | 3 |

### 1. 한국어 만·천 단위 숫자 → trigger 구조화 실패 → MANUAL (wrong trigger / mapping의 주원인)

- **Document**: 005, 008, 009, 016, 020 등
- **Gold**:
  - 016 `user_count > 30000` (CONNECTED)
  - 009 `server_count >= 8` (CONNECTED)
  - 008 `monthly_llm_api_cost > 3000000 원` / `daily_generated_image_count > 20000` (NEEDS_MAPPING)
- **Extracted**: `{"type": "manual"}` → MANUAL
- **Likely cause**: stage2 검증이 원문의 숫자 비교를 반복해서 못 맞췄다. 재시도와 OpenRouter 재추출 후에도 실패해 manual로 보존됐다.
  - run log의 `manual로 보존` 44줄 중 **36줄**이 `'3만 명을 넘'`, `'5천 명을 넘'`, `'300만원을 넘'`, `'2만 장을 넘'` 같은 만/천 단위다.
- **Safety impact**: 없음 (자동 평가 안 함). 대신 CONNECTED여야 할 결정이 자동 모니터링에서 빠진다 (**자동화 손실**).

### 2. alias 미스 — canonical metric을 못 붙임

- **Document**: 006, 017, 022
- **Gold**:
  - `failed_job_count > 5 (1d)`
  - `daily_log_volume_gb > 60`
  - `server_count < 3`
- **Extracted**:
  - raw_metric `하루 실패 건수`, `하루 로그 발생량`: metric_key·canonical 없음 → NEEDS_MAPPING (상태는 맞음)
  - 022 `운영 API 서버 수 < 3` → MANUAL
- **Likely cause**: alias 완전 일치 방식. 표현이 조금만 달라도 매핑되지 않는다.
- **Safety impact**: 없음. 나중에 resolver를 붙여도 이 결정들은 자동으로 연결되지 않는다.

### 3. No-decision 문서 FP (precision 하락의 주원인: 23 FP 중 21)

| Document | Extracted | 왜 FP인가 |
|---|---|---|
| 010 브레인스토밍 | `문서 기반 챗봇을 만듭니다.` 외 3 | "오늘은 후보만 모으는 거니까요" — 후보 목록 |
| 011 현황 공유 | `푸시 알림은 FCM 하나로 통일한다.`, `4.12.0는 2026-11-10에 릴리즈한다.` 등 | 과거 결정·사실 설명 |
| 014 안건 Q&A | `온콜은 보상안 확인 후 다음 달 회의에서 다시 다룰게요.` 등 | 다음 회의로 미룸 |
| 019 미결 캐시 | `Redis로 하나 더 띄우는 걸로 합시다.` | 원문은 "~하지 않을까요?" 질문형 제안 |
| 021 미결 백업 | `오늘 결정은 없습니다.` (trigger null) | "결정 없음"을 결정 candidate로 저장 |

- **Likely cause**: 단정형 문장, 작업 계획, 과거 결정 설명을 이번 회의의 결정으로 본다.
- **Safety impact**: 자동 평가 없음 (FP 중 CONNECTED 0). 다만 승인 큐에 거절해야 할 candidate가 쌓인다. 사람 승인 단계(never auto-approve)가 마지막 방어선이다.

### 4. 누락 (FN 18) — very_long과 "현상 유지/미도입" 결정

- **Document**: 009 (4개 누락), 036 (3개), 028 (2개), 001, 004, 006(matcher 보정 대상), 008, 017, 026, 027, 033, 039 (각 1)
- **Gold 예**:
  - `CI 러너는 지금처럼 자체 호스팅 GitLab Runner를 유지하겠습니다`
  - `Savings Plan 약정은 지금은 걸지 않고 온디맨드로 유지하겠습니다`
  - `금요일 오후 배포 금지는 지금처럼 그대로 유지합니다`
- **Pattern**: 누락 18개 중 **11개가 현상 유지·미도입 결정**('유지', '그대로', '하지 않'). very_long 문서는 21개 중 9개를 놓쳤다.
- **Likely cause** (가설, prompt 미조사):
  - "바꾸지 않는다"를 결정으로 덜 인식한다.
  - 긴 문서에서 앞·중간 결정이 빠진다.
- **Safety impact**: 재검토 조건이 등록되지 않는다 (decision debt 누락).

### 5. Rationale 누락 (30건) — 이유가 결정 앞 발언에 있을 때

- **Document 예**: 023·030 등 다수. before-position 정답률 0.176.
- **Gold**: `피크 CPU가 40% 수준이라 아직 여유가 있으니까요` 같은 앞뒤 발언
- **Extracted**: 빈 rationale (39/72가 빈 값)
- **Likely cause**: 결정 문장과 같은 발언 안의 이유만 잡는 경향
- **Safety impact**: 지어내지는 않는다 (invented 0). 대신 결정 맥락이 빠진다.

## DEV vs FINAL Comparison

| | DEV SET | FINAL TEST SET |
|---|---|---|
| 성격 | 10 docs / 12 Decisions, 개발 중 반복 확인 (참고 점수) | 40 docs / 90 Decisions, freeze 후 production 1회 실행 (최종 점수) |

| 지표 | DEV | FINAL |
|---|---:|---:|
| Documents | 10 | 40 |
| Gold Decisions | 12 | 90 |
| Precision | 1.000 | **0.758** |
| Recall | 1.000 | **0.800** |
| F1 | 1.000 | **0.778** |
| Trigger Accuracy | 0.833 | **0.639** |
| Mapping Accuracy | 1.000 | **0.736** |
| Rationale Accuracy | 0.667 | **0.333** |
| Evidence exact | 1.000 | 0.917 |
| No-decision FP | 0 / 1 문서 | 21개 / 6 of 7 문서 |
| Critical Errors | 0 | **0** |
| Escalation | 2 / 10 | 11 / 40 |

DEV 점수는 개발 과정에서 반복 확인한 셋이라 과대 추정이다. FINAL이 더 현실적인 성능이다. 안전 기준(critical 0)만 DEV와 같게 유지됐다.

## Limitations

**데이터셋**
- **작성자 편향**: 문서는 LLM 작성 에이전트가 썼다. 시스템 내부를 읽지 못하게 했지만, 배정표는 시스템 정책을 아는 사람(이 평가 수행자)이 설계했다. 같은 계열의 언어 모델이 쓴 합성 회의록이라 실제 회의 녹음과 문체 분포가 다르다.
- **gold 검토 범위**: gold는 validator(문자열·정책 일치)와 표본 검토(023·030·015)만 거쳤다. 90개 전수를 사람이 검토하지 않았다.

**채점**
- **자동 채점의 한계**: decision·rationale 판정이 문자열 유사도 기반이라 요약형 추출을 과소평가할 수 있다. 1건은 확인해 보정했고, 나머지는 자동 값 그대로다.
- **trigger 판정이 엄격하다**: metric 이름·연산자·임계값이 모두 맞아야 정답이다. 표현이 다른 event 기술은 정답 처리했다.
- **window 판정**: gold에 기간이 있는 22건만 대상이다.

**실행**
- **1회 실행**: LLM 출력 변동이 있다. 반복 실행 분산은 **미측정**.
- **context 초과 미발생**: very_long이 7–7.4k자라 local context 초과 사례는 이번 셋에 없다. 22분 transcript 수준(약 14k자)은 DEV 쪽 결과를 참고한다.

## Conclusion

1. **안전성**
   - 90개 결정, 95개 추출 중 **자동 평가하면 안 되는 조건을 CONNECTED로 연결한 critical error는 0건**이다.
   - mapping 오류 19건도 모두 자동 평가를 줄이는 쪽이다.
   - rationale·assumption을 지어낸 사례도 0건이다.
2. **정확도**
   - FINAL F1 0.778 (P 0.758 / R 0.800). DEV 1.00보다 크게 낮다.
   - precision 하락은 대부분 **no-decision 문서 FP**(21건)다.
   - recall 하락은 **very_long 문서**(0.571)와 **현상 유지 결정 누락**이 주원인이다.
3. **구조화 품질**
   - trigger 0.639, rationale 0.333이 가장 약하다.
   - trigger 오류의 다수는 **한국어 만·천 단위 숫자**를 구조화하지 못해 MANUAL로 떨어진 것이다 (안전하지만 자동 모니터링 손실).
   - rationale은 **앞 발언에 있는 이유**를 거의 잡지 못한다.
4. **비용·경로**
   - 72.5%는 local만으로 끝났다.
   - 27.5%는 OpenRouter로 넘어갔다 ($0.15 / 40문서). 길수록 escalation이 늘었다.

---

## 발표용 결과 요약

| 평가 | DEV | FINAL |
|---|---:|---:|
| Documents | 10 | 40 |
| Gold Decisions | 12 | 90 |
| Precision | 1.00 | **0.76** |
| Recall | 1.00 | **0.80** |
| F1 | 1.00 | **0.78** |
| Trigger Accuracy | 0.83 | **0.64** |
| Mapping Accuracy | 1.00 | **0.74** |
| Rationale Accuracy | 0.67 | **0.33** |
| Critical Errors | 0 | **0** |
| No-decision 문서 FP | 0 | 6 / 7 문서 |
| OpenRouter escalation | 20% | 27.5% |

## 개선 가치가 높은 문제 (우선순위만, 코드 미수정)

1. **한국어 만·천 단위 숫자 파싱**
   - 연결 가능한 결정이 MANUAL로 떨어져 자동 모니터링에서 빠진다.
   - trigger·mapping 오류의 최대 원인이다.
2. **No-decision / 미결 문서 FP**
   - precision 하락의 대부분이다.
   - "결정 없음" sentinel, 과거 결정 설명, 질문형 제안, 브레인스토밍 후보를 결정으로 저장한다.
3. **Very long 문서·현상 유지 결정 recall**
   - 재검토 대상이 등록조차 안 되는 누락이다.
4. **결정 앞 발언의 rationale 연결** (before 0.18)
5. **alias 완전 일치 방식의 매핑 누락** (`하루 실패 건수`, `운영 API 서버 수` 등)
