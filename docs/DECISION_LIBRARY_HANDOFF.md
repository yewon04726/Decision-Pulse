# 결정 보관함 · 회의별 검토 · 변경 승인 인계

최종 작업일: 2026-12-06. 구현/테스트 완료. commit/push 없음.

## 사용자 요청과 적용한 동작

### 결정 보관함 `/library`

- 프로젝트별 폴더를 자유롭게 생성·이름 변경·삭제한다. 중첩 폴더 없이 결정당 폴더 하나.
- 위쪽에 폴더, 아래에 현재 유효한 결정 목록. 전체/미분류, 제목·결정 내용 검색.
- 폴더가 6개를 넘으면 펼쳐서 모두 보기.
- 한 개/여러 개의 결정을 폴더로 드래그하거나 이동 메뉴로 옮긴다. 미분류도 drop target.
- 직전 이동을 실행 취소할 수 있다. 이후 다른 폴더로 이동된 결정이 있으면 일괄 되돌림을 거부한다.
- 폴더 삭제는 배치 관계만 삭제한다. 결정과 원문은 미분류에 남는다.
- 폴더의 현재 결정과 연결된 과거 버전을 Markdown으로 내보낼 수 있다. 파일을 편집해 DB로 가져오는 기능은 없다.
- 기존 seed 문서도 현재 유효하면 표시하며, 내보낸 문서에 human_verified 값을 유지한다. 미승인 문서를 승인된 것으로 간주하지 않는다.

### 후보 검토 `/review`

- 원문 회의(source_id)별로 후보를 묶었다. 제목·재검토 조건 중심의 간결한 목록이며 한 번에 후보 하나를 펼쳐 상세 검토한다.
- 기본 선택은 비어 있다. 사용자가 고른 신규 후보만 일괄 승인한다. DB 저장은 전체 성공/전체 롤백이다.
- 승인 버튼 근처에서 폴더 선택 및 새 폴더 생성. 선택하지 않으면 미분류.
- 기존 결정을 변경하는 후보는 상세에서 대체 대상을 직접 선택한다. 자동 관련 결정 매칭은 이번에 구현하지 않았다.
- 이전 결정·새 후보의 본문과 조건을 나란히 비교하고, 대체 관계 확인 체크 후 변경 승인한다. 변경 선택 후보는 신규 일괄 승인에서 제외한다.
- 변경 승인 시 기본 저장 위치는 이전 결정의 폴더이며, 명시적으로 미분류나 다른 폴더를 선택할 수도 있다.
- Claude Code가 추가한 기술용어 사전/TermText/원문 근거 표시·수정 기능을 그대로 유지했다. 처리 기록은 접어서 보여준다.

### 변경 이력과 모니터

- 새 승인 Decision 생성, 기존 Decision `superseded` 처리, `superseded_by` 링크, 후보 승인 상태를 한 SQLite 트랜잭션으로 처리한다.
- 이전 근거와 조건은 변경하지 않는다. 새 버전은 새 회의 근거를 가진다.
- 결정 상세에서 이전/다음 버전으로 이동할 수 있다. 새 `supersedes` 필드는 기존 링크를 역조회한 값이다.
- 같은 기존 결정을 동시에 변경 승인하면 한 요청만 성공한다. 이미 대체된 결정으로 다시 변경 승인하면 409.
- 이전 버전의 열린 알림은 확인/해소 처리. 이미 실행 중이던 모니터가 이전 버전에 뒤늦게 이벤트를 쓰는 것을 차단한다.
- 변경으로 만들어진 새 버전은 ACTIVE 기준 상태를 두고 다음 실제 지표 조회에서 평가한다. 1,200명 → 1,000명으로 변경하고 현재 1,100명이면 새 버전에 REVIEW_DUE 이벤트가 한 번 발생한다. 값은 날조하지 않는다.

### 파생 검색 자료

- Dify의 이전 결정 문서는 update-by-text로 대체 상태와 새 결정 ID를 반영한다. 실패해도 SQLite 승인은 유지되고 응답에 실패를 표시한다.
- gbrain은 기존 background sync 경로로 이전/새 결정 모두 동기화 예약한다. 문서에 대체 상태를 명시한다. gbrain 설정이나 인덱스를 수동 변경하지 않았다.
- Dify 검색이 과거 문서 ID를 반환하면 SQLite의 최신 대체 관계를 확인하고, 생성된 옛 기준 답변 대신 현재 결정/조건을 표시한다. 새 문서가 `Replaces`로 옛 ID를 언급하는 것만으로는 차단하지 않는다.
- 이 보호 처리는 식별 가능한 과거 문서/Decision ID에 적용한다. ID 없는 임의 문서까지 모든 모순을 의미적으로 판별하는 기능은 아니다.
- 실제 Dify/gbrain 변경 동기화는 테스트에서 mock으로 검증했다. 이번 검증을 위해 실제 결정을 승인하거나 외부 모델을 실행하지 않았다.

## 데이터와 API

- schema v9: `decision_folders`, `decision_folder_members` 두 테이블. 기존 Decision 내용은 유지.
- v8 → v9 전 SQLite backup API로 WAL 내용까지 포함한 백업을 만들고 migration한다. 이번 재개 시점에는 앞서 추가한 v9가 이미 적용된 상태였다.
- 폴더 및 결정 이동/승인 모두 프로젝트 경계를 검증한다.
- `GET/POST /api/folders`
- `PATCH/DELETE /api/folders/{id}?project_id=...`
- `POST /api/decision-folders/move`, `/undo`
- `GET /api/decision-folders/export?project_id=...&folder_id=...` 또는 `unfiled=true`
- 기존 `POST /api/candidates/{id}/approve`에 선택 body `{folder_id?, supersedes?}` 추가. 기존 body 없는 요청과 호환.
- `POST /api/candidates/approve-selected`: `{project_id, ids, folder_id}`. 변경 승인 payload는 허용하지 않는다.

## 검증 결과

- backend 전체 **223 tests OK** (이번 기능 테스트 16개 포함).
- frontend **8/8 tests**, TypeScript 검사, ESLint, `git diff --check` 통과.
- 원 작업 폴더의 Turbopack 빌드는 반복적으로 내부 포트 바인딩 EPERM으로 실패했다. 소스와 설치된 의존성을 별도 임시 폴더에 복사한 clean build는 **12개 페이지 생성 및 build 성공**. 첫 clean build의 보안 안내 중단 후 같은 명령을 재실행했으며 보안 업그레이드는 실행하지 않았다.
- 동일 소스 clean build 경로: `/private/tmp/decision-library-build.ql1s4j` (임시 자료).
- 실행 중 backend는 자동 재로딩 없는 uvicorn이었다. 진행 중 STT/Review Memo/Deep Review가 없음을 확인하고 PID·시작 시각·명령을 검증한 뒤 **backend만** 재시작했다. `.run/backend.pid`도 갱신했다.
- 재시작 후 실제 `/api/folders`, `/api/candidates`, `/api/decision-folders/export`, `/library`, `/review` HTTP 200.
- 현재 project 1의 pending 후보는 0. 후보가 있는 화면의 브라우저 조작/드래그·터치 시각 테스트는 수행하지 못했다. 폴더/승인 동작은 임시 DB API 테스트, 렌더링은 컴파일/SSR로 검증했다.
- 운영 DB를 검증용으로 승인/이동/수정하지 않았다. 재개 전후 테이블 hash 비교에서 `decision_review_state`만 변동(기존 주기 모니터), 나머지 기존 테이블 동일, schema 9 유지.
- 기록: [decision_library_verification_20261206.json](decision_library_verification_20261206.json).

## 이번 작업 파일

새 파일:
- `backend/services/decision_library.py`
- `backend/tests/test_decision_library.py`
- `web/app/(workspace)/library/page.tsx`
- `web/components/decision/decision-library.tsx`
- `web/components/decision/folder-select.tsx`
- 본 인계 문서 및 verification JSON.

수정 파일:
- `backend/db.py`, `schemas.py`, `app.py`
- `backend/services/knowledge_sync.py`, `gbrain_sync.py`, `review_monitor.py`
- `web/lib/types.ts`, `api.ts`, `client-api.ts`
- `web/components/review/review-workspace.tsx`, `web/app/(workspace)/review/page.tsx`
- `web/components/layout/workspace-header.tsx`, `web/components/agent/agent-chat.tsx`
- `web/app/(workspace)/decisions/[id]/page.tsx`, `README.md`

기존 미커밋 추출 개선/평가, 데모, 포트폴리오, 업로드 설정, Claude의 용어 사전 기능은 보존했다. 재개 직전 diff는 `/tmp/decision-library-resume-baseline.patch`에 보관했다. `git diff --stat`에는 기존 작업과 이번 작업이 함께 나오므로 이번 작업 전체로 해석하지 말 것.

## 다음 확인

사용자가 새 회의를 추가한 뒤: 후보 펼침 → 용어 표시/수정 → 폴더 생성 → 신규 선택 승인 → 보관함 드래그/실행 취소 → 다음 회의에서 기존 결정 선택/변경 승인 흐름을 직접 확인하면 된다. 테스트 목적의 가짜 결정을 운영 DB에 넣지 않았다.
