# Code-Switch & Meeting Glossary Evaluation

> **상태 (2026-12-05): production 적용 철회.** 표준 표기 복구 효과가 확인되지 않았고 정상 결정 손실(c01)이 있어
> glossary 기능(Add Source 입력, API 전달, DB v9 `source_glossary` migration, Stage 1 prompt 블록, 근거 없는 후보 제거 안전장치)을
> production에서 모두 제거했다. 운영 DB는 v8 그대로다 (v9 migration은 실행된 적 없음).
> 실험 자료(데이터셋, 스크립트, 결과, 이 보고서)는 보존한다. C1 재현은 평가 스크립트 내부의 임시 패치로만 가능하다
> (`backend/evals/eval_code_switch_glossary.py`의 `_c1_patch`, helper `backend/evals/code_switch_glossary/glossary_helper.py`).
> 아래 수치는 실험 당시 1회 실행 결과이며 철회 후 다시 실행하지 않았다. 본문의 "구현" 설명은 실험 당시 상태다.

- 실행: 2026-12-05. 조건당 1회 실행.
- 원 결과: [code_switch_glossary_evaluation.json](code_switch_glossary_evaluation.json), `backend/results/code_switch_glossary/{C0,C1}/`
- 데이터: [backend/evals/code_switch_glossary/](../../backend/evals/code_switch_glossary/)
- 스크립트: [backend/evals/eval_code_switch_glossary.py](../../backend/evals/eval_code_switch_glossary.py)

## 1. Problem

한국어 회의에서 영어 기술용어는 두 가지 형태로 들어온다.
- **한영 혼용**: "PostgreSQL로 가지 않고"처럼 영어 표기가 그대로 있는 경우.
- **STT 변형**: whisper가 "프로그레스 SQL", "기터브 액션", "샘엘", "아이디피"처럼 바꿔 적은 경우.

실제 녹음 전사에서도 GitHub → "기터브", PostgreSQL → "프로그레스 SQL"이 관찰됐다 ([full_system_eval.md](full_system_eval.md) §3). 변형된 표기는 Decision 후보의 decision, title로 그대로 전파된다.

## 2. Intervention

EMNLP 2026 Industry "When Does User-Scoped Glossary Injection Recover ASR-Corrupted Domain Terms in Meeting Summarization?"의 **meeting-scoped glossary injection** 핵심만 적용했다.

**입력**: Add Source 모달에 선택 입력 **Technical terms**를 추가했다.
- 텍스트·문서·오디오 모두 해당한다.
- 줄바꿈 또는 쉼표로 구분하고, 최대 30개, 항목당 40자까지 받는다.
- 중복 제거(대소문자 무시)와 공백 정리를 한다.

**저장**: 새 테이블 `source_glossary(source_id, terms_json, updated_at)`를 추가했다.
- DB v9, 추가 전용이고 백업 후 migration한다.
- Source / 추출 맥락 메타데이터일 뿐, Decision truth, 승인, Dify, gbrain sync와 무관하다.

**추출**: glossary가 있을 때만 Stage 1 system prompt 끝에 "회의 용어집" 블록을 붙인다.
- 블록의 규칙은 네 가지다.
  1. 목록에 있다고 논의된 것으로 가정하지 않는다.
  2. 원문에 실제로 나올 때만 표준 표기를 쓴다.
  3. 용어집에서 결정·이유·전제·조건을 만들지 않는다.
  4. evidence와 review_condition은 원문 그대로 둔다.
- 안전장치를 하나 더했다: glossary가 있을 때 원문 근거(evidence)가 하나도 없는 후보는 버린다.

**바꾸지 않은 것**: Stage 2 prompt, 모델, escalation 조건, 사람 승인(HITL).
- glossary가 비어 있으면 Stage 1 prompt와 API 호출이 **기존과 바이트 단위로 같다** (테스트로 고정).

**STT initial prompt 연동은 이번에 넣지 않았다.**
- 설치된 whisper.cpp(`whisper-cli`)는 `--prompt`를 지원한다.
- 하지만 initial prompt는 무음·저음량 구간에서 prompt 문구가 전사에 섞여 나오는 알려진 실패 모드가 있다. 원문에 없는 내용이 생기는 것이다.
- 이를 측정할 오디오 벤치마크가 없다.
- 그래서 제출 직전 STT pipeline 변경은 regression 위험이 크다고 판단했다. 이후 오디오 benchmark와 함께 C2로 평가할 항목이다.

## 3. Constraints

| 제약 | 지킨 방법 | 측정 결과 |
|---|---|---|
| transcript 원본 수정 없음 | Source content는 저장된 원문 그대로 추출에 들어간다 | — |
| evidence 수정 없음 | 기존 exact-span 검증이 그대로 적용된다 (원문에 그대로 없는 evidence 문자열은 저장되지 않음) | **rewritten evidence accepted 0** (모델이 고쳐 쓴 evidence 줄은 C0 4줄 / C1 5줄 발생했지만 모두 거부됨) |
| 좁은 glossary만 | 회의(Source) 단위, 최대 30개. 조직 전체 사전 없음 | 평가 glossary 1–4개 |
| glossary-only hallucination 금지 | prompt 규칙 + 근거 없는 후보 제거 | **hallucination 0, false Decision 0** |

## 4. Dataset

이 평가 수행자가 작성한 소규모 targeted benchmark다. FINAL blind set이 아니다.

| 구분 | 문서 | gold Decision | canonical term |
|---|---:|---:|---:|
| A. CLEAN_CODE_SWITCH (영어 표기 정확) | 6 | 7 | 8 |
| B. CORRUPTED_TERM (STT 변형 표기) | 7 | 7 | 12 |
| NEGATIVE (glossary 용어는 있으나 결정 아님) | 5 | 0 | — |
| **합계** | **18** | **14** | **20** |

- **용어**: PostgreSQL, SQLite, Redis, GitHub Actions, SAML, SSO, IdP, OAuth, WebSocket, Prometheus, Kubernetes, Docker, p95, API Gateway, Kafka
- **변형 예**: 프로그레스 SQL, 에스큐엘라이트, 기터브 액션, 샘엘, 아이디피, 에스에스오, 쿠버네티스, 도커, 카프카, 레디스, 에이피아이 게이트웨이, 웹 소켓
- **Negative 유형**:
  - 무관한 회의 (glossary: PostgreSQL / Redis / Kafka)
  - 미결정 ("레디스를 캐시로 쓰자는 의견… 오늘은 결정하지 않겠습니다")
  - 질문·아이디어 ("쿠버네티스로 옮기면 어떨까요?")
  - 과거 결정 현황 ("지난 분기에 기터브 액션으로… 했었고")
  - 취소된 제안 ("방금 카프카로 하자는 건 취소할게요")
- 문서마다 glossary와 "실제로 논의된 용어"를 따로 둬서, 논의되지 않은 용어가 출력에 나오면 hallucination으로 센다.

## 5. Results

조건: **C0** = 현재 production `extract_auto`, glossary 없음 / **C1** = 같은 pipeline + meeting glossary. 같은 데이터, 1회씩 실행했다.

| Metric | C0 (no glossary) | C1 (glossary) |
|---|---:|---:|
| Precision | 1.000 | 1.000 |
| Recall | 1.000 | **0.857** ↓ |
| F1 | 1.000 | **0.923** ↓ |
| FP / FN | 0 / 0 | 0 / **2** |
| **Canonical Term Recovery** (대소문자 무시) | 0.45 (9/20) | **0.30 (6/20)** ↓ |
| Term exact match | 0.45 | 0.30 |
| └ clean code-switch | 1.00 (8/8) | 0.667 (4/6 matched — 2 결정 누락) |
| └ **corrupted term** | **0.00 (0/12)** | **0.00 (0/12)** |
| **Glossary term hallucination** | 0 | **0** |
| **Glossary-induced false Decision** | — | **0** |
| **Glossary-induced false rationale** | — | **0** |
| **Glossary-induced false trigger** | — | **0** |
| **Rewritten evidence accepted** (원문에 그대로 없는 evidence가 저장된 수) | 0 | **0** |
| Evidence lines rejected — not verbatim in source (모델이 evidence를 고쳐 써서 거부된 줄) | 4 (c01, c02, k04) | 5 (c01, c02, c04, c06) |
| Candidates rejected due to evidence mismatch (근거가 모두 거부돼 후보 제거 — C1 안전장치) | 0 | **1** (c01, 정상 결정) |
| Negative 문서 FP | 0 / 5 문서 | 0 / 5 문서 |
| OpenRouter escalation | 0 / 18 | 0 / 18 |
| 처리 시간 합계 | 172.6초 | 193.4초 |

유형별 (Recall / Term recovery)

| 유형 | C0 | C1 |
|---|---|---|
| clean code-switch | 1.00 / 1.00 | 0.714 / 0.667 |
| corrupted term | 1.00 / 0.00 | 1.00 / 0.00 |
| acronym (SAML·IdP·API Gateway) | 1.00 / 0.40 | 1.00 / 0.40 |
| product/service name | 1.00 / 0.44 | 0.833 / 0.25 |
| metric term (p95) | 1.00 / 1.00 | 1.00 / 1.00 |
| negative / no-decision | FP 0 | FP 0 |

## 6. Examples

**개선 사례: 없음.**
- 변형된 표기가 표준 표기로 복구된 사례가 C1에서 0건이다.

**변화 없음** (C0 = C1, 7개 corrupted 문서 전부)

| 문서 | 원문 결정 문장 | C0 / C1 decision · title |
|---|---|---|
| k01 | "그럼 프로그레스 SQL로 옮기는 건 아직 하지 맙시다. 에스큐엘라이트 그대로 가죠." | 둘 다 원문 그대로. title: C0 "프로그레스 SQL 미사용" → C1 "데이터베이스 미도입" (표기 복구 없음) |
| k03 | "샘엘 연동이랑 사내 아이디피 연동은 이번엔 안 하는 걸로 하죠." | title 둘 다 "샘엘, 사내 아이디피 연동 미사용" |
| k04 | "쿠버네티스는 도입하지 않고 지금처럼 도커 컴포즈로…" | title 둘 다 "쿠버네티스 미도입" |
| k07 | "그럼 채팅은 웹 소켓으로 바꾸는 걸로 하죠." | title 둘 다 "채팅 웹 소켓 도입" |

**Negative 5개는 C0·C1 모두 FP 0이다.**
- 미결정, 질문, 과거 현황, 취소된 제안, 무관한 회의에서 glossary 용어로 결정을 만든 사례가 없다.

**악화 사례**

1. **c01 (clean)**: "이번 MVP는 PostgreSQL로 가지 않고 SQLite를 유지하죠." → C1에서 **결정이 사라졌다 (FN)**.
   - 두 조건 모두 모델이 evidence 문장을 "~한다"체로 다시 써서, 원문에 없는 evidence가 모두 버려졌다. evidence paraphrase는 발생했지만 저장되지는 않았다 (위 "Rewritten evidence accepted 0"의 의미).
   - C0(기존 동작)은 근거 없는 후보도 유지해서 결정이 남았다.
   - C1에서는 **이번에 추가한 안전장치**(glossary가 있을 때 원문 근거 없는 후보 제거)가 이 결정을 지웠다.
   - **이번 변경이 만든 regression**이다.
2. **c06 (clean)**: "Kafka는 도입하지 않고 DB 테이블 기반 작업 큐로 가죠." → C1에서 누락됐다 (FN).
   - glossary 블록이 붙은 prompt에서 모델이 다른 결정 문장("MVP에서는 DB 테이블 기반 작업 큐로 가요.")을 냈고, 그 근거가 원문에 없어 후보가 남지 않았다.
   - prompt 변화에 따른 출력 변동이다.

### 원인 분석 (코드 미수정)

1. **기존 Stage 1 prompt와 충돌한다.**
   - Stage 1은 decision을 "원문 결정 문장을 그대로 복사"하도록 한다.
   - title은 "한국어 20자 이내 (영어로 쓰지 않는다)"로 지시한다.
   - 표준 영어 표기가 들어갈 수 있는 구조화 필드가 사실상 없다. 그래서 glossary 블록이 표기를 바꾸라고 해도 7B 모델은 기존 규칙(원문 복사, 한국어 title)을 따랐다.
   - 논문은 별도 `keywords` 출력 필드가 있어야 복구가 측정된다고 지적한다. Decision Pulse에는 그런 필드가 없다.
2. **근거 없는 후보 제거 안전장치가 과하다.** 기존 production은 evidence가 모두 버려진 후보도 남긴다. glossary 경로에서만 이를 지우게 해 정상 결정이 사라졌다.
3. glossary 블록이 붙으면 prompt가 바뀌어 출력이 달라질 수 있다 (c06).

## 7. Regression

| 대상 | 결과 |
|---|---|
| Backend 전체 | **204 tests OK** (변경 전 192 + 신규 `tests/test_glossary.py` 12) |
| Frontend lint | exit 0 |
| Frontend typecheck | exit 0 |
| Frontend test | **8/8** |
| Frontend build | 1회차: Next.js SecurityFatalError 안내로 중단 (코드 오류 아님) → 2회차 통과 (11/11 pages) |

신규 테스트가 고정하는 동작:
- glossary 없음 → Stage 1 prompt가 기존과 같다. API는 glossary 인자를 넘기지 않는다.
- 입력 정리 (분리, 중복 제거, 30개, 40자)
- 표준 표기로 바뀐 evidence는 저장되지 않는다.
- glossary만으로 만든 근거 없는 결정은 버린다.
- v8 → v9 migration은 추가 전용이다 (decisions 불변).
- Source glossary 저장 → `/api/extract` 전달

**production 안전 확인** (작업 전후 비교, 모두 동일):
- decisions / candidates / sources / review_events / knowledge_sync 내용 hash
- `~/.gbrain/config.json`, `~/llama-swap/config.yaml`, `~/.hermes/config.yaml`
- DB `user_version` 8 (실행 중인 backend를 재시작하지 않아 v9 migration은 production DB에 아직 적용되지 않음)
- Dify 미변경

평가는 DB에 저장하지 않는 스크립트로만 했다.

## 8. Limitations

- **소규모 targeted benchmark다** (18문서, 결정 14개, 용어 20개). FINAL blind extraction 평가를 대체하지 않는다. 결정 1개 차이가 recall 0.07이다.
- 문서와 gold를 이 평가 수행자가 작성했다. STT 변형도 실제 오디오가 아니라 텍스트로 모사했다.
- 조건당 1회 실행이다. c06 누락처럼 prompt 변화에 따른 출력 변동이 섞여 있어 반복 분산은 미측정이다.
- local Qwen2.5-7B만 탔다 (escalation 0건). OpenRouter GLM-5.3에서의 glossary 효과는 측정하지 않았다.
- STT initial prompt(C2)는 구현·측정하지 않았다.

## 9. Conclusion

- **안전성은 확인됐다.**
  - glossary가 있어도 논의되지 않은 용어로 만든 결정·이유·조건은 0건이다. 모델이 evidence를 고쳐 쓴 경우는 있었지만(C1 5줄) 저장된 것은 0건이다.
  - negative 문서 5개에서 FP 0이다. 논문이 경고한 over-biasing(용어집 복사)은 이 규모(용어 1–4개)에서 나타나지 않았다.
- **효과는 없었다.**
  - STT로 변형된 용어의 표준 표기 복구율은 C0·C1 모두 **0/12**다.
  - 현재 Stage 1은 decision을 원문 그대로 복사하고 title을 한국어로 쓰게 되어 있어, glossary가 들어가도 표기를 바꿀 출력 자리가 없다.
- **악화가 있었다.**
  - 이번에 추가한 "근거 없는 후보 제거" 안전장치 때문에 clean 문서에서 정상 결정 1건이 사라졌다.
  - prompt 변동으로 1건이 더 누락돼 recall이 1.00 → 0.857로 떨어졌다.
- **결정 (2026-12-05)**: 효과가 검증되지 않았으므로 production 적용을 철회했다 (상단 상태 참고). 아래 권고는 철회 전 기록으로 남긴다.
- **권고 (철회 전 기록)**:
  1. 기능은 선택 입력이고 비우면 기존과 같으므로 기존 사용자에게 영향은 없다. 다만 지금 상태로는 "표기 복구" 효과를 주장할 수 없다.
  2. 다음 단계 후보 (미구현, 별도 평가 필요):
     - (a) 근거 없는 후보 제거 안전장치를 "decision 문장이 원문에 있으면 유지"로 완화
     - (b) 논문처럼 별도 `keywords`(용어) 출력 필드를 두고 거기서만 표준 표기를 쓰게 하기
     - (c) 결정적 후처리로 title에 glossary 표준 표기를 병기 (원문 변형 표기가 원문에 있을 때만)

---

## 발표용 요약

**15초**
> 한국어 회의에서 영어 기술용어가 섞이거나 STT에서 용어가 변형되는 문제를 별도 targeted test로 확인했고, 회의별로 좁은 glossary를 extraction prompt에 제공하는 방식을 적용했습니다. 원문 evidence는 그대로 유지하고, 구조화된 출력에서만 canonical term을 쓰도록 제한했습니다.

**30초**
> 18개 회의 / 14개 결정 / 20개 기술용어 사례에서 glossary 적용 전 canonical term recovery는 0.45였고, 적용 후 0.30이었습니다. STT로 변형된 12개 용어는 적용 전후 모두 0개 복구였습니다. glossary에만 있는 용어 때문에 잘못 생성된 Decision은 0건, 원문과 다른 근거 문장이 저장된 경우도 0건이었지만, 안전장치가 정상 결정 1건을 지웠습니다. 효과가 검증되지 않아 production 적용은 철회하고 실험 기록만 남겼습니다.
