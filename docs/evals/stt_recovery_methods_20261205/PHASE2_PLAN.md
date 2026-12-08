# 추가 진단 — 음향/디코딩/문맥

앞선 22회 결과에서 PostgreSQL 변형이 지속되어, 프롬프트 외 접근을 비교한다. 이미 관찰한 DEV 자료이며 독립 검증 아님. 이 파일 및 스크립트 고정 후 아래 7회만 실행. 추가 모델 설치/다운로드 없음(로컬에서 확인된 Whisper 모델은 turbo q5 하나).

- F: 신수동 처음 0–94초를 힌트 없이 전사(정상 PostgreSQL 언급을 포함하는 넓은 문맥). 1회.
- G: 기존 pg/gha1 clip에 beam-size=8, best-of=8, no-fallback, temperature=0, 힌트 없음. 각 1회.
- H: 기존 pg/gha1 clip에 ffmpeg loudnorm(I=-16, TP=-1.5, LRA=11) 후 기본 STT, 힌트 없음. 각 1회.
- I: 기존 pg/gha1 clip을 atempo=0.9로 감속 후 기본 STT, 힌트 없음. 각 1회. timestamp는 변환된 음성 기준이며 원본에 직접 적용하지 않는다.

F/G/H/I는 원본/이전 clip 출력과 비교한다. 실제 발화 정답 없이 변형 감소와 표준 표기 등장만 보고한다. 결과를 보고 추가 조정하지 않는다. 모든 원본 및 실패 보존. 기존 실험 결과나 운영 전사를 덮어쓰지 않는다.
