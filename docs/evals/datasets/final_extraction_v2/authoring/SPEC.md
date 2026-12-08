# FINAL v2 — 20문서 배정표 (trigger 코드: M=연결 지표 CONNECTED, N=NEEDS_MAPPING 측정 지표, S=주관 MANUAL, E=event/date/duration MANUAL, C=compound)

공통 요구:
- 숫자 표현을 다양하게: "3만 명", "5천 건", "300만원", "1,200만원", "천오백 명", "0.7초", "일주일에 네 번" 등 한국어 만/천 단위를 섞는다.
- "지금처럼 유지", "그대로 둔다", "계속 쓴다", "도입하지 않는다", "보류" 같은 **현상 유지/미도입 결정**을 전체 결정의 1/3 이상 포함한다.
- rationale 위치를 섞는다 (before를 가장 많이, none은 약 20%).
- 결정이 아닌 문장(질문형 제안, 과거 결정 설명, 현황 보고, 할 일 배정, 다음 회의로 미룸, 아이디어 나열)을 노이즈로 충분히 넣는다.

## Batch A (v2_01–v2_10)
| file | category | length | gold | triggers / 요구 |
|---|---|---|---|---|
| v2_01_nodec_standup.md | no_decision | short | 0 | 스탠드업: 진행 상황 + 할 일 배정 + "~해볼까요?" 질문, 합의 없음 |
| v2_02_nodec_status_review.md | no_decision | medium | 0 | 월간 현황 리뷰. 지난 분기에 정한 결정들을 '설명'만 함 + 지표 공유 |
| v2_03_nodec_idea_workshop.md | no_decision | long | 0 | 아이디어 워크숍 + Q&A, 후보 나열과 "다음 회의에서 정하자"로 끝남 |
| v2_04_reversal_payment_retry.md | reversal | medium | 1 | 결정처럼 말했다가 취소 → 최종 결정 1개, M |
| v2_05_reversal_firmware_rollout.md | reversal | long | 2 | 두 번 번복. N(한국어 만/천 단위), S |
| v2_06_unresolved_video_codec.md | unresolved | medium | 0 | 선택지 3개 논의, 결론 없음 |
| v2_07_unresolved_with_one_decision.md | unresolved | long | 1 | 큰 주제는 미결, 별도로 확정된 결정 1개 E |
| v2_08_metric_operators.md | metric | short | 2 | M(`>=`), M(`<` 축소 결정) |
| v2_09_metric_korean_units.md | metric | medium | 2 | M(user_count "3만 명" 같은 만 단위), N(금액 "800만원") |
| v2_10_needs_mapping_logistics.md | needs_mapping | medium | 3 | N 세 개 (window 섞기, 만/천 단위 하나 이상) |

## Batch B (v2_11–v2_20)
| file | category | length | gold | triggers / 요구 |
|---|---|---|---|---|
| v2_11_manual_clinic.md | manual | medium | 3 | S, S(숫자 섞인 주관 조건 함정), E |
| v2_12_compound_scaling.md | compound | long | 2 | C(연결 지표만 → MANUAL), C(비연결 측정 지표 포함 → NEEDS_MAPPING) |
| v2_13_event_date.md | event | short | 2 | E(date), E(event) |
| v2_14_status_quo_hr.md | status_quo | medium | 3 | 전부 현상 유지/미도입 결정. M, S, N |
| v2_15_status_quo_travel.md | status_quo | long | 3 | 전부 현상 유지/미도입 결정. E, N, M |
| v2_16_rationale_before.md | rationale | medium | 3 | 세 결정 모두 이유가 결정 '앞' 발언에 있음(하나는 rationale none). M, N, S |
| v2_17_long_multi_game.md | multi | long | 4 | M, N, S, C |
| v2_18_very_long_multi_fintech.md | multi | very_long | 5 | M, N, S, E, C. 결정이 앞/중간/끝에 분산 |
| v2_19_very_long_stt_iot.md | stt_style | very_long | 4 | `[00:12:31] 화자:` STT 스타일, 필러/정정. N, M, S, E |
| v2_20_short_chat_market.md | chat | short | 2 | 슬랙 대화 스타일. M, E |
