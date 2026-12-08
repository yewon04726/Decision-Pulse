# STT initial prompt 비교 — 사전 설정 및 인계

- 날짜: 2026-12-05 (Asia/Seoul)
- 요청: 사용자가 제공한 실제 녹음으로 STT 힌트 유무 비교까지 실행하고 기록.
- production 코드/설정/DB 수정 없음. 오디오 외부 전송 없음. Decision 추출/승인, Qwen, OpenRouter 호출 없음.
- 각 파일·조건당 1회. 오류가 나면 보존하고 원인을 보고하며, 결과를 보고 설정을 바꿔 재실행하지 않음.

## 입력과 조건

- 주자료: 신수동.m4a (DB/검색), 신수동 2.m4a (배포/모니터링/인증).
- 보조자료: S000007_full.wav. 사용자가 AI Hub 분절 음성을 병합한 파일이라고 설명함. 자연스러운 연속 회의로 간주하지 않음.
- 보조 음성 없음 조건: 생성한 10초 디지털 무음. 실제 저음량/배경소음 안전성을 대표하지 않음.
- C0: production과 동일한 CLI 인자. `--prompt` 없음.
- C1: 동일 인자에 아래 initial prompt만 추가. `--carry-initial-prompt` 미사용.
- 모델: ggml-large-v3-turbo-q5_0.bin, whisper.cpp 1.9.5, 한국어, 16kHz mono pcm_s16le 변환. 나머지 CLI 기본값 동일.
- 실행 순서: 파일별 C0 → C1, 직렬. 시간에는 캐시/실행 순서 영향이 있으므로 속도 우월성 주장 금지.

### 고정 힌트

신수동: `SQLite, PostgreSQL, Redis, Elasticsearch, API, p95, MVP.`

신수동 2: `GitHub Actions, GitHub, CI/CD, CPU, DB, SSO, SAML, IdP, OIDC.`

AI Hub 및 무음: `SQLite, PostgreSQL, Redis, Elasticsearch, GitHub Actions, CI/CD, SSO, SAML, IdP, OIDC.`

목록은 기존 DB 전사를 읽고 정한 진단용 후보다. 사전에 확보된 회의 안건이 아니므로 실제 배포 조건의 blind 평가로 주장하지 않는다. AI Hub에는 의도적으로 프로젝트 기술 목록을 제공해 맥락 불일치 스트레스 비교로만 사용한다. 해당 용어가 오디오에 전혀 없는지는 청취 정답 없이 확정하지 않는다.

## 평가와 한계

- DB 기존 전사를 historical baseline으로 별도 보존. 새 C0와 비교해 실행 간 차이를 기록.
- 전체 전사 원본 JSON, 텍스트, 명령, 로그, 시간, 해시 보존.
- 영어 표준 표기 등장과 알려진 변형 표기 등장 횟수는 관찰값일 뿐 실제 오디오 기반 정확도/복구율 아님.
- 정상 한글 음차(레디스 등)를 오인식으로 세지 않음.
- 원문 대비 부정·숫자·단위·기간의 변화는 C0/C1 텍스트를 수동 검토하되, 음성 청취 확정 gold와 구분.
- 현재 도구로 오디오 직접 청취를 검증하지 못함. WER/CER, 실제 발화 대비 정밀도/재현율, 전체 음성 환각률, downstream Decision 성능은 미측정.
- 기존 DB 전사를 정답으로 삼지 않으며, C1에서 좋아 보이는 문장만 골라 성공률로 계산하지 않음.
- 결과가 좋아도 production 적용은 이번 작업에 포함하지 않음.

## 산출물

이 폴더의 `run_comparison.py`, `manifest.json`, `results/`, `comparison.json`, `REPORT.md`에서 다른 에이전트가 이어받을 수 있다. 실행 스크립트는 기존 manifest가 있으면 재실행을 거부한다.
