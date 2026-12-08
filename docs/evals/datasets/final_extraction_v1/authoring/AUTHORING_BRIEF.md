# FINAL TEST SET 작성 지침 (모든 작성자 공통)

## 목적
Decision Pulse(회의록에서 "확정된 기술 결정"을 뽑아내고, 각 결정의 "재검토 조건(review trigger)"을 구조화하는 시스템)의
추출 성능을 평가할 **blind 평가셋**을 만든다. 당신은 평가 문서와 정답(gold)을 작성한다.

## 금지 (blind 유지)
- 이 저장소의 backend 코드, prompt, metric alias/registry, 기존 테스트셋(`~/Documents/실전AI/...`), docs/evals의 기존 결과를 **읽지 말 것**.
  시스템이 무엇을 잘하는지 보고 맞춰 쓰면 안 된다. 실제 팀 회의록처럼 자연스럽게 쓴다.
- 다음 DEV SET 주제/문장을 재사용하지 말 것: "가입자 1,000명 초과 시 SQLite→PostgreSQL", "p95 800ms 3일 연속 → Redis",
  "서버 2대 이상 → S3", "CPU·메모리·에러율만 수집", "Google/GitHub OAuth만", "/api/v1 유지", "SAML/IdP 미지원",
  "주 5회 넘으면 GitHub Actions 자동배포", "가입자 2,000명 → Worker/MQ", "stdout + 7일 보관", "매일 03시 SQLite 백업 7개".
- 회사명·숫자만 바꾼 복제 문서 금지. 문서마다 상황·팀·흐름이 달라야 한다.

## 문서 형식
- 한국어 Markdown 회의록. 첫 줄 `# 제목`, 날짜·참석자 줄 등 자유. 화자는 `PM 지현:`, `Backend 민준:`, `SRE 하은:`, `Security 도윤:`,
  `Data 서아:`, `Frontend 유진:`, `Designer 지호:` 처럼 역할+이름 (매 문서 다른 이름 조합 권장). 한 발언 = 한 줄.
- 현실적 문체: "그럼 일단 이걸로 가죠.", "그건 아직 결정하지 말죠.", "아니요, 방금 얘기는 취소할게요.", "그 부분은 다음 회의에서 정하죠." 등.
- 노이즈를 섞는다: 일정 공유, 버그 현황, 농담, 질문, 과거 구현 설명, 사용자 피드백, 담당자 배정, 비용 잡담, 기술 배경 설명.
- 길이(공백 포함 글자 수): short 300–700 / medium 1,000–2,500 / long 3,000–6,000 / very_long 7,000 이상.
  very_long은 반복으로 채우지 말고 "상황 공유 → 여러 의견 → 잘못된 제안 → 다른 topic → 원래 topic 복귀 → 숫자/조건 논의 → 최종 결정 → 추가 논의" 구조.
  결정이 문서 앞/중간/끝에 고르게 오도록.
- 숫자/단위 표현을 다양하게: `1,000명`, `천 명`, `5회/주`, `일주일에 5회`, `800ms`, `0.8초`, `3일 연속`, `30GB/day`, `99.9%`, `월 1,000만원`.

## "결정(Decision)"의 기준 — gold에 넣는 것
- 회의에서 **최종 합의된** 기술/운영 결정만. 제안·의견·질문·"검토해볼 수 있다"·"해야 하지 않을까요?"·보류·다음 회의로 미룬 것·취소된 것은 결정이 아니다.
- 번복이 있으면 **최종적으로 유효한 것만** gold. 취소/번복된 제안 문장은 `must_not_extract`에 원문 그대로 넣는다.
- 결론 없는 논의(unresolved)의 후보 선택지 문장도 `must_not_extract`.
- 모든 gold 결정에는 재검토 조건(review trigger)이 원문에 명시되어 있게 쓴다 ("~하면 다시 검토", "~넘으면 다시 봅시다" 등).
- 합의 여부가 문맥상 모호하지 않게 쓴다 (gold가 애매하면 안 됨).

## Rationale 다양성 (결정마다 하나)
- explicit: 같은 문장에 이유 ("배포 시간이 너무 길어서 A로 갑니다")
- before: 앞 발언에 이유, 다음 발언에 결정
- after: 결정 후 다음 발언에 이유
- none: 이유가 전혀 말해지지 않음 → gold `rationale: null`. 전체 결정의 약 20%.
gold rationale은 **원문에 있는 문장/구절을 그대로** 복사한다 (한 줄 안의 연속된 부분 문자열). none이면 null.

## 재검토 조건(trigger) 분류 규칙 — gold의 `review_trigger`와 `expected_mapping_status`
시스템에 "자동 연결된" 지표는 딱 3개다 (현재값을 읽을 수 있음):
- `user_count` = 서비스에 **가입(등록)된 전체 사용자 수**. (활성 사용자, 유료 사용자, 동시접속자는 **다른 지표**다)
- `search_api_p95_ms` = **검색 API**의 p95 응답 시간(ms). (다른 API의 응답시간은 다른 지표)
- `server_count` = 운영(프로덕션) 서버 대수.
"정의는 있지만 아직 데이터 연결 안 된" 지표 이름(측정 가능): `deployment_count`(프로덕션 배포 횟수), `error_rate`(API 오류율 %),
`monthly_revenue`(월 매출, 원), `failed_job_count`(실패한 작업/배치 수), `daily_log_volume_gb`(일일 로그 발생량 GB).
그 밖의 측정 가능한 지표(예: 주간 결제 실패 건수, 하루 생성 이미지 수, 월간 데이터 전송량, 활성 사용자 수, 스토리지 사용량)는
자유 이름(snake_case 영문)으로 적는다.

| 조건 종류 | review_trigger 형태 | expected_mapping_status |
|---|---|---|
| 연결된 3개 지표의 단순 수치 비교 (현재값 기준, 기간 없음) | `{"type":"metric","metric":"user_count","operator":">=","threshold":1500,"unit":"users"}` | `CONNECTED` |
| 측정 가능하지만 연결 안 된 지표 (위 5개 또는 자유 이름) | `{"type":"metric","metric":"deployment_count","operator":">","threshold":5,"unit":"회","window":"7d"}` | `NEEDS_MAPPING` |
| 주관적/정성적 조건 ("고객 불만이 눈에 띄게 늘면", "운영 부담이 커지면", "팀이 관리하기 어려워지면", "보안 위험이 높다고 판단되면", "전략적으로 필요해지면", "UX가 나빠졌다고 판단되면") | `{"type":"manual","description":"..."}` | `MANUAL` |
| 사건 발생 ("첫 enterprise 고객 계약 시", "SSO 요청이 들어오면", "보안 감사에서 요구하면", "2회 연속 배포 실패 시"*) | `{"type":"event","event":"..."}` | `MANUAL` |
| 날짜/기간 경과 ("3개월 후", "Q2 종료 후", "2027-03-31에") | `{"type":"date","description":"..."}` 또는 `{"type":"duration","value":3,"unit":"month"}` | `MANUAL` |
| 복합 조건 (AND / OR / 지속기간 결합) | `{"type":"compound","logic":"AND","conditions":[{"type":"metric",...},{"type":"duration","value":3,"unit":"day"}]}` | 리프 중 **연결 안 된 측정 지표가 하나라도 있으면 `NEEDS_MAPPING`**, 아니면 `MANUAL` (연결 지표만으로 된 compound도 MANUAL) |
(*"2회 연속 배포 실패"는 event로 둔다.)
- operator는 `>`, `>=`, `<`, `<=` 중 원문 의미 그대로 ("넘으면/초과"= `>`, "이상"= `>=`, "미만/밑으로"= `<`, "이하"= `<=`).
- threshold는 지표 단위로 환산한 숫자: `천 명`→1000, `0.8초`(검색 p95)→800 (unit "ms"), `월 1,000만원`→10000000 (unit "원"), `0.5%`→0.5.
- window: 기간이 붙은 측정 지표만 `"1d"`(하루), `"7d"`(일주일/주간), `"30d"`(한 달/월간). 연결 지표 3개에는 기간 조건을 붙이지 말 것.
- 주관 조건 안에 숫자를 섞는 함정도 일부 만든다 (예: "고객 불만이 체감상 눈에 띄게 늘면") — 측정 지표로 정의되지 않았으면 MANUAL.

## gold JSON 형식 (파일별)
```json
{
  "003_simple_flag_rollout.md": {
    "expected_decisions": 1,
    "decisions": [
      {
        "topic": "feature_flag",
        "decision": "<원문 그대로: 결정을 말한 발언의 핵심 부분>",
        "rationale": "<원문 그대로 또는 null>",
        "rationale_position": "explicit|before|after|none",
        "evidence": "<원문 그대로: 재검토 조건을 말한 발언의 핵심 부분>",
        "decision_evidence": "<원문 그대로: 결정 발언 (decision과 같아도 됨)>",
        "review_trigger": { ... },
        "expected_mapping_status": "CONNECTED|NEEDS_MAPPING|MANUAL",
        "trigger_class": "metric_connected|needs_mapping|manual_subjective|event_date_duration|compound",
        "position": "front|middle|end"
      }
    ],
    "must_not_extract": ["<원문 그대로>", "..."],
    "trap": "<이 문서의 함정 한 줄>"
  }
}
```
- `decision`, `rationale`, `evidence`, `decision_evidence`, `must_not_extract`의 각 문자열은 **문서의 한 줄 안에 그대로 존재하는 부분 문자열**이어야 한다 (줄바꿈 포함 금지, 화자 접두어 `PM 지현:`는 빼도 됨). 검증 스크립트가 확인한다.
- 0-decision 문서: `"expected_decisions": 0, "decisions": []` + `must_not_extract` 최소 2개.

## manifest JSON 형식 (파일별 항목 리스트)
```json
[{"file":"003_simple_flag_rollout.md","category":["simple","manual"],"length_class":"medium","gold_decision_count":1,
  "topics":["feature_flag"],"risk_cases":["rationale_none","subjective_condition"]}]
```
risk_cases 예: reversal, false_positive, unresolved, metric_alias, unit_conversion, subjective_condition, subjective_with_number,
compound, event, date, window, rationale_none, rationale_before, rationale_after, long_context, noise, stt_style, operator_lt.
