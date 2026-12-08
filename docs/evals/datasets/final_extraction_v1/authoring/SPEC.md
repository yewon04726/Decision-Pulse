# 40문서 배정표 (trigger 코드: M=연결 지표 CONNECTED, N=NEEDS_MAPPING 측정 지표, S=주관 MANUAL, E=event/date/duration MANUAL, C=compound)

## Batch 1 (001–010)
| file | category | length | gold | triggers / 요구 | topics |
|---|---|---|---|---|---|
| 001_simple_signup_db.md | simple | short | 1 | M(user_count, `>=`, "천오백 명" 같은 한글 숫자) | database |
| 002_simple_cdn_transfer.md | simple | short | 2 | N(월간 데이터 전송량 GB, window 30d), E(date: "3개월 후") | storage, cost |
| 003_simple_flag_rollout.md | simple | medium | 1 | S, rationale none | feature_flag |
| 004_simple_search_timeout.md | simple | medium | 2 | M(search_api_p95_ms, 초 단위 표현 "1.2초"), M(server_count `<=`) | search, infrastructure |
| 005_multi_platform_sync.md | multi | long | 5 | M, N(deployment_count "일주일에 N번"), S, C(OR: user_count + server_count 둘 다 연결 지표 → MANUAL), E(event: SSO 요청) | database, deployment, authentication, monitoring, storage |
| 006_multi_data_platform.md | multi | very_long | 6 | N(failed_job_count), N(daily_log_volume_gb "40GB/day"), S, E(date: "Q3 종료 후"), M(user_count "만 명"), C(AND: error_rate + 장애 건수 → NEEDS_MAPPING) | data_pipeline, logging, background_job, backup |
| 007_multi_security_auth.md | multi | long | 4 | S(보안 위험 판단), E(첫 enterprise 계약), N(일일 로그인 실패 건수, 1d), C(AND: search_api_p95_ms + 3일 연속 duration → MANUAL) | security, authorization, authentication, search |
| 008_multi_llm_features.md | multi | long | 4 | N(월 LLM API 비용 원, 30d), S(답변 품질이 나빠졌다고 판단), N(하루 생성 이미지 수, 1d), E(duration: "6개월 운영 후") | llm_ai, cost, storage |
| 009_multi_infra_ops.md | multi | very_long | 5 | M(server_count `>=`), N(월간 가용성 99.9% 미만 → operator `<`, 자유 이름), S(운영 부담), C(OR: monthly_revenue + user_count → NEEDS_MAPPING), E(event: 2회 연속 배포 실패) | infrastructure, cost, ci_cd, monitoring |
| 010_nodec_brainstorm_ai.md | no_decision | medium | 0 | 아이디어 브레인스토밍, "~해야 하지 않을까요?" 다수, 합의 없음 | llm_ai |

## Batch 2 (011–020)
| file | category | length | gold | triggers / 요구 | topics |
|---|---|---|---|---|---|
| 011_nodec_status_update.md | no_decision | long | 0 | 현황 공유 + 버그 현황 + 담당자 배정 + 일정. 과거에 이미 정한 결정을 '설명'만 함 (새 결정 아님) | mixed |
| 012_nodec_tech_explainer.md | no_decision | short | 0 | 메시지 큐 기술 설명 Q&A | messaging_queue |
| 013_nodec_incident_report.md | no_decision | medium | 0 | 장애 보고, "검토해볼 수 있다", "다음 회의에서" | monitoring |
| 014_nodec_agenda_qna.md | no_decision | very_long | 0 | 회의 안건 소개 + 질의응답 + 의견 대립, 결론은 전부 다음으로 미룸 | mixed |
| 015_reversal_queue.md | reversal | long | 1 | 처음에 Kafka 도입으로 결정한 듯 → 취소 → 최종 DB 테이블 기반 작업 큐. 최종 trigger N(failed_job_count 또는 큐 적체 건수) | messaging_queue, background_job |
| 016_reversal_auth_provider.md | reversal | medium | 2 | 외부 인증 서비스 도입 결정 번복 → 최종 자체 세션 유지 E(SSO 요청 event) + 별도 결정 M(user_count `>`) | authentication |
| 017_reversal_logging.md | reversal | very_long | 2 | 로그 보관 기간 결정 2번 번복. N(daily_log_volume_gb), S | logging, cost |
| 018_reversal_deploy_strategy.md | reversal | long | 1 | blue-green 하자 → 취소 → 최종 rolling. C(AND: deployment_count 주간 + 2주 연속 duration → NEEDS_MAPPING) | deployment, ci_cd |
| 019_unresolved_cache.md | unresolved | medium | 0 | Redis/Memcached/DB 캐시 비교, "다음 주에 결정" | cache |
| 020_unresolved_search_engine.md | unresolved | long | 1 | 검색 엔진 교체는 결론 없음(must_not_extract), 대신 별도로 확정된 API rate limit 결정 1개 N(분당 API 요청 수, 자유 이름) | search, api |

## Batch 3 (021–030)
| file | category | length | gold | triggers / 요구 | topics |
|---|---|---|---|---|---|
| 021_unresolved_backup.md | unresolved | short | 0 | 백업 주기/보관 위치 논의만, 결론 없음 | backup |
| 022_metric_ops_api.md | metric | short | 2 | M(server_count `<` 축소 결정), M(user_count `>`) | api, infrastructure |
| 023_metric_alias_users.md | metric_alias | medium | 3 | M(**가입** 사용자 수 → user_count), N(**활성** 사용자 수 → active_user_count, 자유 이름), N(**유료** 사용자 수 → paying_user_count) — 셋을 구분하는 것이 핵심 | database, cost |
| 024_metric_units.md | metric | medium | 2 | M(검색 API p95 "0.9초" → 900ms), N(error_rate "0.5%") | search, monitoring |
| 025_needs_mapping_billing.md | needs_mapping | medium | 3 | N(주간 결제 실패 건수, 7d), N(monthly_revenue "월 1,000만원"), S | cost, api |
| 026_needs_mapping_batch.md | needs_mapping | long | 3 | N(배치 처리 지연 건수), N(failed_job_count 하루 기준 1d), E(date) | background_job, data_pipeline |
| 027_needs_mapping_storage.md | needs_mapping | short | 2 | N(오브젝트 스토리지 사용량 TB), N(월간 데이터 전송량) | storage, cost |
| 028_manual_ux.md | manual | medium | 3 | S(사용자 경험 나빠졌다고 판단), S(고객 불만 눈에 띄게), S(팀이 관리하기 어려워지면) — 하나는 rationale none | frontend, feature_flag |
| 029_manual_strategy.md | manual | long | 3 | S(전략적으로 필요해지면), S(보안 위험 높다고 판단), E(event: 시리즈 A 투자 유치 후) | security, infrastructure, cost |
| 030_manual_numeric_subjective.md | manual | medium | 2 | S 둘 다 숫자가 섞인 함정 ("체감상 문의가 두세 배는 늘었다 싶으면", "온콜이 너무 힘들다는 얘기가 서너 번 나오면") → 정의된 지표 아님 → MANUAL | monitoring, background_job |

## Batch 4 (031–040)
| file | category | length | gold | triggers / 요구 | topics |
|---|---|---|---|---|---|
| 031_compound_scaling.md | compound | long | 3 | C(OR: user_count > 5000 OR server_count >= 5 → MANUAL), C(AND: search p95 > 900ms AND 3일 연속 → MANUAL), M(단순 1개) | infrastructure, search, database |
| 032_compound_reliability.md | compound | medium | 2 | C(AND: error_rate >= 1% AND 장애 2회 이상 → NEEDS_MAPPING), C(OR: event(보안 감사 요구) OR daily_log_volume_gb > 50 → NEEDS_MAPPING) | monitoring, logging, security |
| 033_compound_cost.md | compound | long | 2 | C(AND: monthly_revenue + user_count → NEEDS_MAPPING), C(OR: S(운영 부담) OR date(연말) → MANUAL) | cost, infrastructure |
| 034_event_date.md | event | short | 3 | E(date "2027-06-30"), E(event 첫 enterprise 고객), E(duration "6개월 후") | authentication, api, feature_flag |
| 035_event_ops.md | event | medium | 2 | E(2회 연속 배포 실패), E(보안 감사에서 요구) | ci_cd, security |
| 036_long_mixed_noise.md | mixed | very_long | 5 | M, N, S, C, E 각 1개 + 노이즈 매우 많음, 결정이 앞/중간/끝 분산 | many (backup, api, cache, llm_ai, deployment 등) |
| 037_long_mixed_retro.md | mixed | long | 4 | M, N, S, E — 회고 회의 형식, 과거 결정 설명 섞임(새 결정 아님) | ci_cd, monitoring, authorization, storage |
| 038_long_stt_style.md | stt_style | very_long | 3 | `[00:12:31] 화자: ...` STT 전사 스타일, 필러("어", "그 뭐지"), 정정, 오인식 단어 섞기. N(deployment_count "일주일에 다섯 번"), M(user_count "천 명"), S | deployment, database |
| 039_short_chat_log.md | mixed | short | 2 | 슬랙 대화 스타일 짧은 메시지. M, E | feature_flag, infrastructure |
| 040_rationale_variety.md | rationale | medium | 4 | M(rationale explicit), N(before), S(after), E(none) | api, authentication, backup, cache |
