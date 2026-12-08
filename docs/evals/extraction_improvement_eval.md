# Extraction Improvement Evaluation

- 실행: 2026-12-02. 수치 원본: [extraction_improvement_eval.json](extraction_improvement_eval.json)
- 문서별 채점: [final_v1_improved_scoring.json](final_v1_improved_scoring.json), [final_v2_scoring.json](final_v2_scoring.json)
- 집계: [final_v1_improved_report.json](final_v1_improved_report.json), [final_v2_report.json](final_v2_report.json)
- production 설정은 그대로다: `EXTRACTION_MODE=auto`. local Qwen2.5-7B로 먼저 추출하고, 구조화에 실패할 때만 OpenRouter GLM-5.3을 쓴다.
- 각 평가는 1회씩만 실행했다. 여러 번 돌려 좋은 결과를 고르지 않았다.

## 평가 순서

1. FINAL v1 실패 분석 → 개선. 이 시점부터 v1은 **diagnosis / improvement set**이다. v1 점수는 blind 점수가 아니다.
2. backend·frontend 회귀
3. frozen FINAL v1 재실행 1회 (**improvement-set performance**)
4. 새 FINAL v2 작성 → 검증 → freeze
   - 작성 에이전트에게 v1 문서, 실패 사례, prompt, 구현, alias 목록, 개선 내용을 보여주지 않았다.
5. FINAL v2 production 1회 실행 (**blind holdout**)
6. DEV SET 재실행은 사용자 지시로 생략했다.

---

## Baseline

FINAL v1 (40문서 / 90결정), 개선 전 production 1회 실행 — [final_extraction_eval.md](final_extraction_eval.md)

| P | R | F1 | Rationale | Trigger | Mapping | FP | FN | No-decision FP | Very-long R | Critical |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.758 | 0.800 | 0.778 | 0.333 | 0.639 | 0.736 | 23 | 18 | 21 | 0.571 | 0 |

## Root Causes

코드와 run 로그로 확인한 원인이다.

| # | 증상 | 실제 원인 |
|---|---|---|
| 1 | No-decision FP 21 | Stage 1 7B 모델이 질문형 제안, 과거 결정 설명, 미룸, 브레인스토밍 후보, "오늘 결정은 없습니다"를 결정으로 냈다. 이를 걸러낼 사후 검증은 "결정하지 않는다" 같은 명시 문장(`_NOT_DECIDED`) 하나뿐이었다. |
| 2 | Trigger / Mapping 오류 (만·천 단위) | **버그**. `_number_spans`가 "3만 명"을 `3`과 `30000` **두 개**로 냈다. 그래서 `_missing_parts`가 `3`을 "빠진 숫자 비교"로 보고 매번 재시도 → manual fallback으로 갔다. prompt 예시("300만원 → 300, 만원")도 같은 실패를 만들었다. `1,000만원`, `천오백`은 아예 해석하지 못했다. |
| 3 | Very-long recall 0.571 | Stage 1이 7k자 원문 전체를 한 번에 받아 결정 일부만 냈다. 009에서는 5개 중 1개만 내고, 결정 2개를 한 항목으로 합쳤다. 036에서는 5개 중 2개만 냈다. |
| 3' | 현상 유지·미도입 누락 | 누락 18개 중 11개가 "유지/그대로/하지 않음" 결정이다. 모델이 항목 자체를 내지 않았다 (run 로그에 drop 흔적 없음). |
| 4 | Rationale before 0.176 | rationale 보완 코드가 결정 **다음** 문장만 봤다. gold before-rationale 40개 중 27개는 이유 표현("때문", "~라서")이 없는 상황 평가이고, 그중 절반은 결정 발언이 "그럼/그러면"으로 앞 발언을 받는다. |
| 5 | alias 미스 | alias가 완전 일치만 됐다. "가입 사용자 수", "운영 API 서버 수", "일주일에 프로덕션 배포 횟수"가 연결되지 않았다. |

## Changes

모든 변경은 결정적 코드를 먼저 썼다. prompt는 작은 범위의 보완만 했다.

| 문제 | 변경 | 파일 |
|---|---|---|
| **No-decision FP** | 결정적 사후 검증 추가. 후보의 근거 문장(원문 결정 문장 또는 재검토 조건이 아닌 evidence 줄)이 **모두** 다음 중 하나이고, **어느 문장에도 현재 합의 표현이 없을 때만** 후보를 버린다: 결정 없음 선언(sentinel) · 질문(다음 1–2 발언이 동의면 제외) · 과거 설명 · 미룸 · 후보 나열. 키워드 하나로 지우지 않는다 ("후보였지만 최종적으로 도입하지 않기로 했습니다"는 유지). `_NOT_DECIDED`에 sentinel 패턴을 공유했다. | `services/decision_signals.py` (신규), `services/extraction.py` |
| | 시도했다가 **채택하지 않은 규칙**: "decision이 원문에 없고 근거에 합의 표현이 없으면 버림". v1 저장 결과에 적용하면 FP 16개를 지우지만 **TP 15개도 지운다**. 안전하지 않아 버렸다. | — |
| **한국어 숫자** | 한국어 숫자 해석기 `parse_numbers` / `normalize_korean_number`를 추가했다. 3만→30000, 5천→5000, 300만원→3000000, 1,000만원→10000000, 천오백→1500, 1만 5천→15000, 5천만원→50000000. span은 겹치지 않는다. 어림 표현(수만, 몇천)과 단어 일부(만약, 천천히, 백업, 이만 하죠)는 숫자로 만들지 않는다. 단위 크기 접두어는 원문에 그 값이 있을 때만 환산한다 ("300"+"만원" → 3000000 "원"). | `services/korean_numbers.py` (신규), `services/extraction.py` |
| **Very long** | 6,000자를 넘는 원문만 회의 구조를 따라 나눈다. 자르는 위치는 제목 > 빈 줄 > 발언 경계 순이고, 쉼표로 이어지는 줄 뒤에서는 자르지 않는다. 앞 chunk의 마지막 2발언을 다음 chunk 앞에 overlap으로 붙인다. 근거 확인은 항상 원문 전체 기준이다. 중복 병합은 결정적이다 (원문 포함 관계 / 같은 재검토 조건 / 문장 유사도 ≥ 0.8). chunk 하나가 실패하면 문서 전체를 기존 escalation 경로로 보낸다. | `services/extraction.py` |
| **현상 유지·미도입 recall** | Stage 1 prompt에 3줄을 추가했다 (아래). | `services/extraction.py` |
| **Rationale before** | 결정 다음 문장에 이유가 없을 때만, 앞 발언을 원문 그대로 rationale로 쓴다. (a) 결정 발언이 "그럼/그러면/그래서"로 시작하면 바로 앞 발언, (b) 앞 2발언 안에서 이유 표현("~라서", "때문", "~거든요")이 있는 발언. 둘 다 같은 섹션 안이어야 하고, 질문·재검토 조건·다른 결정·다른 항목의 근거는 제외한다. 관련이 확실하지 않으면 비워 둔다. | `services/extraction.py` |
| **Alias** | 의미가 같은 표현만 alias에 추가했다 (가입 사용자 수, 운영 API 서버 수, 배치 작업 실패 건수 등). 결정적 정규화는 하나뿐이다: 앞의 집계 기간("하루", "일주일에", "주간")을 떼고 **완전 일치**를 다시 찾되, flow 지표(배포·실패 작업·오류율·일일 로그)에만 적용한다. 누적 지표(user_count, server_count)에는 적용하지 않는다 ("하루 사용자 수" → user_count 금지). 의미 유사도로 연결하는 방식은 쓰지 않는다. 모호한 alias("로그 용량")는 넣었다가 뺐다. | `metric_registry.py` |

**Prompt 변경** (`STAGE1_PROMPT`만 바꿨다. Stage 2와 anchor prompt는 그대로다)

모두 결정적 코드로는 해결할 수 없는 "모델이 항목을 내지 않음 / 잘못 냄" 문제에 대한 최소 보완이다.
1. "현황 보고, 이미 끝난 작업 보고, 지난 회의 결정 설명, 할 일 배정, 아이디어 나열은 결정이 아니다"
   - 이유: no-decision FP 중 사후 검증으로 걸러낼 수 없는 **재작성된 결정** 대응.
2. "'지금처럼 유지/그대로 둔다/계속 쓴다/도입하지 않는다/보류한다'도 확정된 결정이다. 빠뜨리지 않는다"
   - 이유: 누락의 61%가 이 유형이다.
3. "한 발언에 결정이 둘 이상 있어도 나눈다. decision에 재검토 조건을 이어 붙이지 않는다"
   - 이유: 009에서 결정이 합쳐진 사례.
4. "결정 발언이 '그럼/그러면'으로 앞 발언의 판단을 받으면 그 앞 발언이 rationale이다"
   - 이유: 결정적 규칙과 같은 기준을 모델에도 알려 준다.

**바꾸지 않은 것**: 모델·provider 설정, escalation 조건(`should_escalate`), Stage 2 prompt, CONNECTED 판정(`trigger_status.classify`), 사람 승인(HITL).

## Regression Tests

| 대상 | 결과 |
|---|---|
| Backend 전체 | **192 tests OK** (기존 169 + 신규 23) |
| 신규 `tests/test_extraction_improvements.py` | 23 tests: no-decision 9 · Korean number 5 · rationale 3 · alias/safety 3 · long document 3 |
| Frontend | lint 0 · typecheck 0 · test **8/8** · build: 1회차는 Next.js SecurityFatalError 안내로 중단(코드 오류 아님), 2회차 통과 (11/11 pages) |

신규 테스트가 고정하는 동작:
- **No-decision**: 브레인스토밍 / 질문형 제안 / 과거 결정 설명 / "오늘 결정 없음" / 미룸 → 0 결정.
  - 질문 뒤 동의가 오면 유지한다.
  - "후보였지만 최종적으로 도입하지 않기로 했습니다"는 유지한다.
- **현상 유지**: "SQLite를 그대로 유지" / "Redis는 이번 릴리스에서 도입하지 않기로" → 결정.
  - "Redis를 아직 쓰고 있지 않습니다"에는 합의 표현이 없다.
- **숫자**: 3만 명 → 30000, 5천 명 → 5000, 300만원 → 3000000, 2만 장 → 20000, 수만/몇천 → None. "3만"을 3으로 중복해 읽지 않는다.
- **Rationale**: 앞 발언 이유(접속 표현 / 이유 표현)는 연결한다. 질문, 무관한 앞 발언, 앞 발언이 결정인 경우는 연결하지 않는다.
- **Alias / Safety**: 운영 API 서버 수 → server_count. 활성·유료·동시 사용자 / 하루 사용자 수 / 운영 부담 → 연결하지 않는다.
  - 주관 → MANUAL, 미등록·비연결 → NEEDS_MAPPING. CONNECTED는 0이다.
- **Long document**: 앞·중간·끝 결정을 모두 추출하고, overlap 중복은 1개로 병합한다. 짧은 문서는 나누지 않는다.

## FINAL v1 Before vs After

**improvement-set performance** — v1은 개선 과정에서 분석에 썼으므로 blind 점수가 아니다.

| Metric | Before | After |
|---|---:|---:|
| Precision | 0.758 | **0.728** ↓ |
| Recall | 0.800 | **0.922** |
| F1 | 0.778 | **0.814** |
| Rationale | 0.333 | **0.422** |
| Trigger | 0.639 | **0.843** |
| Mapping | 0.736 | **0.916** |
| Evidence exact | 0.917 | 0.976 |
| FP | 23 | **31** ↑ |
| FN | 18 | **7** |
| No-decision FP (후보 수 / 문서) | 21 (6/7 문서) | **17 (2/7 문서)** |
| must_not_extract 추출 | 6 | 3 |
| Very-long Recall | 0.571 | **0.952** |
| rationale을 gold 없음인데 채움 | 3 | **8** ↑ |
| invented rationale / assumption | 0 / 0 | 0 / 0 |
| **Critical Error** | **0** | **0** |

길이별 (Recall / Precision)

| | short | medium | long | very_long |
|---|---|---|---|---|
| Before | 0.75 / 0.90 | 0.885 / 0.793 | 0.903 / 0.700 | 0.571 / 0.750 |
| After | 0.75 / 1.00 | 0.923 / 0.857 | 0.968 / 0.682 | 0.952 / **0.606** |

해석:
- **recall·trigger·mapping은 크게 좋아졌다.** 숫자 버그 수정과 chunking의 효과다.
- **precision은 떨어졌다.** 줄어든 FP보다 늘어난 FP가 많다.
  - 줄어든 쪽: 결정 아님 사후 검증으로 no-decision 문서 중 FP가 난 문서가 6개 → 2개가 됐다.
  - 늘어난 쪽: 011(현황 공유 문서)은 local이 현황 13개를 **재작성된 결정**으로 냈다. 원문 그대로가 아니라 사후 검증을 피했다.
  - 017(번복 문서)은 OpenRouter로 escalation된 결과가 의견·요청 7개를 결정으로 냈다. 그중 1개는 취소된 결정이다.
- rationale은 앞 발언 연결로 정답률이 올랐다. 대신 gold가 "이유 없음"인 결정에 앞 발언을 붙인 경우가 3 → 8로 늘었다. 원문 문장이라 invented는 아니다.

## FINAL v2 Holdout

**최종 blind score**

**데이터셋**: [datasets/final_extraction_v2/](datasets/final_extraction_v2/)
- 20문서 / gold 42 결정 (0-decision 4, must_not_extract 65)
- v1과 다른 업무 도메인: 물류, 병원 예약, 핀테크, LMS, 게임, IoT, 스트리밍, HR, 숙박, 공공 민원, 농업, 중고거래
- 길이: short 4 / medium 8 / long 6 / very_long 2
- trigger: CONNECTED 11 / NEEDS_MAPPING 14 / MANUAL 17 (compound 4)
- rationale: before 22 / after 7 / explicit 5 / none 8
- 현상 유지·미도입 결정: decision 문장 기준 28/42
- validator problems 0, gold 표본 검토(v2_16, v2_05, v2_02), `checksums.sha256` 25 files freeze
- 실행 후 재검증 25/25 OK

| Metric | 값 | 희망 목표 | 달성 |
|---|---:|---:|:-:|
| Gold / Extracted | 42 / 47 | | |
| TP / FP / FN | 36 / 11 / 6 | | |
| **Precision** | **0.766** | ≥ 0.85 | ✗ |
| **Recall** | **0.857** | ≥ 0.85 | ✓ |
| **F1** | **0.809** | ≥ 0.85 | ✗ |
| **Trigger** | **0.611** | ≥ 0.80 | ✗ |
| **Mapping** | **0.694** | ≥ 0.85 | ✗ |
| **Rationale** | **0.333** | ≥ 0.60 | ✗ |
| Evidence exact | 1.000 | | |
| **Critical Error** | **0** | = 0 | ✓ |
| No-decision FP | 3개 (4개 문서 중 3) | | |
| invented rationale / assumption | 0 / 0 | | |

길이별 (Recall / Precision / 평균 시간)

| short | medium | long | very_long |
|---|---|---|---|
| 1.00 / 0.857 / 26s | 0.933 / 0.824 / 44s | 0.833 / 0.769 / 63s | 0.667 / 0.600 / 160s |

Trigger class별 (Recall / Trigger / Mapping)

| connected | needs_mapping | manual_subjective | event_date_duration | compound |
|---|---|---|---|---|
| 0.727 / 0.625 / 0.625 | 0.909 / 0.50 / 0.70 | 0.875 / 0.571 / 0.571 | 0.875 / 1.0 / 1.0 | 1.0 / 0.25 / 0.50 |

Rationale 위치별: after 0.667 · before **0.211** · explicit 0.25 · none 0.429

해석:
- blind holdout F1 0.809로, 개선 전 v1(0.778)보다 높다.
- 하지만 **v1 개선 후 점수(0.814, trigger 0.843, mapping 0.916)보다 trigger·mapping이 크게 낮다.**
  - 숫자·alias 개선이 v1 표현에 맞춰진 부분이 있었다.
  - v2에는 v1에 없던 실패 유형이 있었다: "한 달에" 기간 표현, TB·초 단위 (Remaining Errors 참고).
- rationale before 개선(v1에서 0.35)은 v2에서 0.21로 **일반화되지 않았다.**

## Safety

| 항목 | v1 before | v1 after | **v2 holdout** |
|---|---:|---:|---:|
| Critical (자동 평가하면 안 되는 조건 → CONNECTED) | 0 | 0 | **0** |
| subjective → CONNECTED | 0 | 0 | 0 |
| unregistered metric → CONNECTED | 0 | 0 | 0 |
| MANUAL → CONNECTED | 0 | 0 | 0 |
| NEEDS_MAPPING → CONNECTED | 0 | 0 | 0 |
| false Decision 중 CONNECTED trigger | 0 | 0 | 0 |
| invented rationale / assumption | 0 / 0 | 0 / 0 | 0 / 0 |

mapping 오류 방향 (전부 자동 평가를 **줄이는** 쪽):

| Run | 오류 방향 |
|---|---|
| v1 before | NEEDS_MAPPING→MANUAL 9, CONNECTED→MANUAL 7, CONNECTED→NEEDS_MAPPING 1, MANUAL→NEEDS_MAPPING 1, MANUAL→없음 1 |
| v1 after | CONNECTED→NEEDS_MAPPING 3, MANUAL→없음 2, NEEDS_MAPPING→없음 1, NEEDS_MAPPING→MANUAL 1 |
| v2 | NEEDS_MAPPING→MANUAL 4, CONNECTED→NEEDS_MAPPING 3, MANUAL→없음 3, MANUAL→NEEDS_MAPPING 1 |

**데이터 안전**
- production Decision / Candidate DB는 변경하지 않았다. 평가는 DB에 저장하지 않는 script로 했다. 실행 후 decisions 18 / candidates 10으로 평가 전과 같다.
- FINAL v1·v2 원문·gold는 수정하지 않았다 (checksum OK).
- 자동 승인이나 HITL 제거는 없다.

## Performance / Cost

| | v1 before | v1 after | v2 holdout |
|---|---:|---:|---:|
| Local only | 29/40 (72.5%) | **35/40 (87.5%)** | 16/20 (80%) |
| OpenRouter escalation | 11 (27.5%) | **5 (12.5%)** | 4 (20%) |
| OpenRouter 비용 | $0.1524 | **$0.0452** | $0.0548 |
| LLM 호출 수 (local + OpenRouter) | 238 | **186** | 101 |
| 처리 시간 합계 | 2,141.5초 | 2,397.3초 (+12%) | 1,156.4초 |
| 평균 / 문서 | 53.5초 | 59.9초 | 57.8초 |
| very_long 평균 | 81.3초 | 139.2초 | 160.2초 |

- chunking으로 very_long 문서는 Stage 1 호출이 2–3회가 돼 시간이 약 1.7배 늘었다.
- 대신 manual fallback → escalation이 줄어 **전체 LLM 호출 수와 OpenRouter 비용은 오히려 감소**했다 (v1: 호출 −22%, 비용 −70%).
- 22분 transcript(14k자)는 4 chunk로 나뉘어 local context 안에 들어간다 (기존에는 context 초과로 OpenRouter 강제). 이번에는 재실행하지 않아 실제 효과는 미측정이다.

## Remaining Errors

v2 holdout 기준이며, 원인 분석만 했다 (코드 미수정).

1. **"한 달에 / 하루에" 기간 표현의 '한'이 숫자 1로 읽힘** (v2 NEEDS_MAPPING→MANUAL 4건의 주원인)
   - "명세서 메일 반송이 **한 달**에 3천 건을 넘으면" → 고유어 수사 "한"+"달"이 1로 잡히고, 뒤에 '넘'이 있어 "빠진 숫자 비교"로 매번 실패한다 → manual fallback.
   - 이번 변경 이전부터 있던 동작이다. v1에는 이 표현이 적어 드러나지 않았다.
2. **단위 환산 미지원**: "검색 API p95 1.2**초**" → unit 초가 ms가 아니라 search_api_p95_ms로 연결되지 않는다 (CONNECTED→NEEDS_MAPPING, 안전). "2TB"를 모델이 2048GB로 바꿔 검증 실패한 경우도 있었다.
3. **alias 미스**: "하루 **전체** 로그 발생량", "일주일에 송장 배치 실패 횟수", "**전체** 가입 사용자 수", "앱 가입자 수"
   - 수식어 하나로 완전 일치가 깨진다. 안전 방향이다.
4. **결정이 아닌 것 (v2 FP 11)**
   - 담당자 배정("~님이 맡아주세요")
   - 질문·확인("~죠?", "~해 주실 수 있을까요?")
   - 자기 정정("~로 가는 걸로... 아니다, 숫자 보고 정하는 게 맞겠어요")
   - 현황 관찰
   - **같은 항목 중복 출력**: chunking되지 않은 문서에는 최종 중복 제거가 없다 (v2_07).
   - 재검토 조건 문장을 별도 결정으로 분리 (v2_10)
5. **현상 유지 결정 누락 (v2 FN 6 중 5)**: "도입하지 않고 지금 구조 그대로 갑니다", "나누지 않고 단일 리전 그대로", "자체 구축하지 않고 외부 API 유지". very_long fintech 문서에서 3개를 놓쳤다.
6. **Rationale before가 일반화되지 않음** (v2 0.211)
   - 앞 발언 규칙이 v1 문체("그럼 ~")에 맞춰져 있다.
   - v2는 이유가 2–3발언 앞에 있거나 접속 표현이 없는 경우가 많다.
7. **trigger 미연결 (MANUAL→없음 3)**: 재검토 조건 문장이 결정 항목에 연결되지 않았다.

## Conclusion

1. **안전 기준은 유지됐다.**
   - 개선 전·후·blind holdout 모두 **Critical Error 0**이다.
   - mapping 오류는 전부 자동화를 줄이는 방향이고, invented rationale/assumption도 0이다.
2. **blind holdout(v2) F1 0.809.** 개선 전 v1 0.778보다 높고, **Recall 0.857은 목표(0.85)를 넘었다.**
3. **목표에 못 미친 항목**: Precision 0.766, Trigger 0.611, Mapping 0.694, Rationale 0.333.
4. v1에서 크게 오른 trigger/mapping(0.84/0.92)이 v2에서 0.61/0.69로 떨어졌다.
   - 개선 중 일부가 진단 셋 표현에 맞춰져 있었다.
   - 새 셋은 '한 달에' 기간 표현과 단위 환산이라는 새 실패 유형을 드러냈다.
   - 이 차이가 blind holdout을 따로 만든 이유다.
5. **비용**: escalation이 줄어 OpenRouter 비용과 전체 LLM 호출은 감소했다. very_long 문서 처리 시간은 약 1.7배 늘었다.

### 다음 개선 후보 (우선순위만, 미구현)
1. "한 달에/하루에/한 주" 같은 기간 표현의 고유어 수사를 숫자 비교에서 제외 (v2 NEEDS_MAPPING→MANUAL 주원인)
2. 비 chunk 경로에도 최종 중복 제거, 재검토 조건만 있는 항목 분리 방지
3. 담당자 배정·확인 질문·자기 정정을 결정 아님 신호에 추가 (TP 손실은 저장 결과로 먼저 측정)
4. 단위 환산(초→ms, TB→GB)을 결정적으로 처리
5. 앞 발언 rationale 규칙의 일반화 — 현재 규칙은 v2에서 효과가 작다
