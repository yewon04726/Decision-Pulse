# final_extraction_v1 — Decision Extraction FINAL TEST SET

| | |
|---|---|
| 역할 | **FINAL TEST SET** — freeze 후 production pipeline 1회 실행용. DEV SET(`~/Documents/실전AI/decision_debt_robustness_testset`, 10문서/12결정)과 별개 |
| 규모 | 40 Markdown 문서 / gold Decision 90개 (0-decision 문서 7개) |
| 작성 | 2026-12-02. 문서·gold는 시스템 코드/prompt/alias 목록/DEV set을 **읽지 않은** 작성 에이전트 4개가 배정표(`authoring/SPEC.md`)와 공통 지침(`authoring/AUTHORING_BRIEF.md`)만 보고 작성 |
| Freeze | `checksums.sha256` 생성 시점 이후 문서·gold·manifest 수정 금지. 명백한 gold 오류는 원본을 고치지 않고 `adjudications.json`에 이유와 함께 기록 |

## 구성
- `documents/*.md` — 한국어 회의록 (short 8 / medium 14 / long 12 / very_long 6)
- `gold_answers.json` — DEV evaluator(`backend/evals/eval_extraction.py`)와 호환되는 schema + 추가 필드
  (`expected_mapping_status`, `trigger_class`, `rationale_position`, `decision_evidence`, `position`, `rationale: null`)
- `dataset_manifest.json` — 문서별 category / length_class / risk_cases / char_count + 전체 통계
- `checksums.sha256` — freeze

## Gold 규칙 요약 (자세한 것은 authoring/AUTHORING_BRIEF.md)
- 결정 = 최종 합의된 것만. 번복·취소·미결·제안 문장은 `must_not_extract` (총 151개)
- 모든 인용 필드(decision / rationale / evidence / decision_evidence / must_not_extract)는 원문 한 줄 안의 부분 문자열 (validator 확인)
- `expected_mapping_status`는 production 정책과 같은 규칙:
  - 연결 지표(`user_count`, `search_api_p95_ms`, `server_count`) 단순 비교 → CONNECTED
  - 그 밖의 측정 가능 지표(registry 정의만 있는 5개 + 자유 이름) → NEEDS_MAPPING
  - 주관·event·date·duration → MANUAL
  - compound → 연결 안 된 측정 leaf가 있으면 NEEDS_MAPPING, 아니면 MANUAL
- `user_count`는 "가입(등록) 전체 사용자 수"로 정의. 활성·유료 사용자는 다른 지표(자유 이름)로 구분

## Freeze 전 정규화 (기록)
- 작성 batch 간 불일치 1건을 freeze 전에 통일: 정의 자체에 기간이 들어 있는 registry 지표
  (`monthly_revenue`, `daily_log_volume_gb`)에는 `window`를 붙이지 않는다.
  - 대상: 006#0, 009#3, 017#0, 032#1 (`dataset_manifest.json`의 `normalizations_before_freeze`)

## 검증
`backend/.venv/bin/python backend/evals/validate_final_dataset.py docs/evals/datasets/final_extraction_v1` → problems 0
