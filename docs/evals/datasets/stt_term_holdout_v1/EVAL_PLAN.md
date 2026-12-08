# holdout v1 평가 계획 (실행 전 고정, 2026-12-06)

녹음 5개(`recordings/#0N_*.m4a`, 총 11분 35초)를 받은 뒤, **실행 전에** 이 문서와 `recordings/checksums_recordings.sha256`을 고정한다.
결과를 보고 방법·설정·alias를 바꿔 다시 돌리지 않는다. 바꾸면 "진단용"으로 따로 표기한다.
- `notes.md`는 비어 있다 → 읽는 법은 가이드대로라고 가정한다 (청취로 확인한 것은 아님).
- Codex resolver(`../../stt_recovery_methods_20261205/resolver_experiment.py`)는 수정하지 않고 import만 한다. alias 추가 없음.

## STT
production과 같은 설정: whisper.cpp `ggml-large-v3-turbo-q5_0.bin`, `-l ko`, 힌트 없음. token 확률을 얻으려고 `-ojf`를 추가한다 (DEV에서 `-ojf` 출력이 운영 전사와 같음을 확인). 녹음당 1회.

## 정답과 전사의 대응 (자동)
- 대본(평문)과 STT 전사를 글자 단위로 정렬한다 (difflib matching blocks).
- 각 용어 출현의 대본 위치 → 정렬된 전사 구간(= 그 용어가 전사된 자리, "window")을 얻는다.
- window는 결과 파일에 남겨 사람이 확인할 수 있게 한다. 정렬 실패(빈 window)는 따로 센다.

## 비교 방법

| id | 방법 | 설명 |
|---|---|---|
| M0 | raw | STT window 안에 정식 표기가 이미 있다 (대소문자·공백·기호 무시) |
| M1 | T3 (Codex 그대로) | `annotate(전사, scope=등록된 전체 ALIASES)`가 낸 후보. 등록 용어(DEV 용어)만 다룬다 |
| M2-dev | E2 + DEV 용어집 | 확신도 낮은 한글 단어를 잘라 `-l en`으로 재인식한 뒤, 출력에 DEV 용어집(Codex ALIASES의 정식 표기) 단어가 나오면 후보 |
| M2-meeting | E2 + 회의 용어집 | 위와 같되, 용어집 = **이 회의 대본에 나오는 정식 표기 목록** (사용자가 회의별 용어를 입력한다고 가정한 oracle 용어집. 논문의 meeting-scoped glossary와 같은 상한) |
| M3 | M1 ∪ M2-meeting | 조합 |

**E2 crop 대상 (고정)**
- 한글 2음절 이상을 포함하고 영문자가 없는 단어 중, 단어의 최소 token 확률이 그 녹음 전체 token 확률의 하위 10% 이하인 것
- 구간: 단어 시작 −0.4초 ~ 끝 +0.4초
- `-l en`, 힌트 없음, crop당 1회
- 전체 상한 150회. 넘으면 확률 낮은 순으로 자른다

## 지표
- **용어 출현별 재현율** (116회): 각 방법에서 정답 정식 표기를 가진 후보(또는 raw 표기)가 그 출현 window와 겹치는가
  - 나눠 보기: 영어 발화 / 한국식 발화, anchor 있음 / 없음, DEV에서 본 용어 / 새 용어, 분류(product·acronym·concept)
- **후보 정밀도**: 후보의 정식 표기가 겹치는 정답 출현의 정식 표기와 다르면 오답
  - 함정(Redshift, 닥터, 레디)에 붙은 후보는 따로 센다
- 보류(unresolved) 수, crop 실행 수와 시간

## 하지 않는 것
- production 코드·설정·DB 변경
- 외부 API, 오디오 외부 전송
- commit/push
- alias 추가, 방법 재조정 후 재실행
