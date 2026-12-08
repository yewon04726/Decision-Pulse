# final_extraction_v2 — FINAL TEST SET v2 (unseen holdout)

| | |
|---|---|
| 역할 | 추출 개선 작업 **이후** 새로 만든 blind holdout. FINAL v1은 개선 과정에서 실패 분석에 썼으므로 diagnosis/improvement set으로 강등됨 |
| 규모 | 20 Markdown 문서 / gold Decision 42개 (0-decision 문서 4개, must_not_extract 65개) |
| 작성 | 2026-12-02. 작성 에이전트 2개가 `authoring/SPEC.md` + `authoring/AUTHORING_BRIEF.md`(평가 규칙·gold schema)만 보고 작성. **FINAL v1 문서·실패 사례·production prompt·extraction 구현·alias 목록·개선 내용은 보지 못함** |
| 도메인 | 물류, 병원 예약, 핀테크 송금, LMS, 모바일 게임, IoT, 스트리밍, HR/급여, 숙박 예약, 공공 민원, 농업 데이터, 중고거래 (v1과 다른 업무 영역) |
| Freeze | `checksums.sha256` 이후 수정 금지. 실행은 production 설정으로 1회 |

## 구성 (stats는 dataset_manifest.json)
- 길이: short 4 / medium 8 / long 6 / very_long 2
- trigger: CONNECTED 11 / NEEDS_MAPPING 14 / MANUAL 17 (compound 4)
- rationale 위치: before 22 / after 7 / explicit 5 / none 8
- 현상 유지·미도입 결정 다수 (decision 문장 기준 28/42에 '유지·그대로·않·보류·계속' 표현)

## Freeze 전 정규화 (v1과 같은 규칙)
- 정의에 기간이 포함된 registry 지표(`monthly_revenue`, `daily_log_volume_gb`)에는 `window`를 붙이지 않는다: v2_10#1, v2_17#1

## 검증
`backend/.venv/bin/python backend/evals/validate_final_dataset.py docs/evals/datasets/final_extraction_v2 20` → problems 0
