"""STT 기술용어 holdout v1 — 대본 원본(마크업) → 대본 / 읽기 가이드 / gold 생성.

마크업: [[정식표기|읽는 법]]
  - 읽는 법이 "EN"이면 영어 원어 발음대로 읽는다 (= 정상 영문 발화, anchor가 될 수 있음)
  - 한글이면 그 한글 발음대로 읽는다 (한국식 음차 / 줄임말 / 변형 발화)
줄 앞의 "@역할 "은 화자 (대본 txt에는 넣지 않고, 읽기 가이드에만 표시).

  python3 build.py     # script_*.txt, reading_guide_*.md, gold.json 생성 (녹음 전 1회. 녹음 후에는 수정 금지)
"""

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = re.compile(r"\[\[([^|\]]+)\|([^\]]+)\]\]")

# DEV 녹음(신수동, 신수동 2)·이전 실험에 나왔던 용어 — 일반화 분석용 표시
SEEN_IN_DEV = {"PostgreSQL", "GitHub Actions", "Redis", "SAML", "SSO", "Elasticsearch", "SQLite", "MySQL"}

CATEGORY = {  # product = 제품/서비스명, acronym = 약어, concept = 일반 기술 개념
    "Docker Compose": "product", "Nginx": "product", "Kubernetes": "product", "Jenkins": "product", "GitHub Actions": "product",
    "Argo CD": "product", "Terraform": "product", "S3": "acronym", "CloudFront": "product", "RabbitMQ": "product",
    "Celery": "product", "Kafka": "product", "PostgreSQL": "product", "ClickHouse": "product", "BigQuery": "product",
    "MySQL": "product", "OpenSearch": "product", "pgvector": "product", "Redshift": "product", "Redis": "product",
    "JWT": "acronym", "Keycloak": "product", "Auth0": "product", "SSO": "acronym", "Okta": "product", "SAML": "acronym",
    "gRPC": "acronym", "GraphQL": "product", "WebSocket": "concept", "Cloudflare": "product", "Prometheus": "product",
    "Grafana": "product", "Sentry": "product", "Datadog": "product", "OpenTelemetry": "product", "vLLM": "product",
    "Ollama": "product", "Whisper": "product", "Qdrant": "product", "LangChain": "product", "Confluence": "product",
    "Slack": "product", "REST": "acronym", "API": "acronym", "p95": "acronym", "GPU": "acronym", "CI": "acronym",
    "SQLite": "product", "Docker": "product",
}

SCRIPTS = {
"01_infra_deploy": dict(title="인프라·배포 회의", decisions=[
    {"decision": "Kubernetes 전환은 이번 분기에 하지 않고 Docker Compose 구성을 유지한다", "trigger": "운영 서버가 다섯 대를 넘으면 Kubernetes 전환 재검토", "trigger_class": "metric_connected (server_count > 5)"},
    {"decision": "CI를 GitHub Actions로 옮기고 Jenkins는 이번 달 말까지만 운영한다. Argo CD는 도입하지 않는다", "trigger": "빌드 시간이 이십 분을 넘는 상태가 일주일 넘게 계속되면 러너 구성 재검토", "trigger_class": "compound (metric + duration)"},
    {"decision": "업로드 파일을 S3 저장으로 바꾸고 CloudFront를 앞에 둔다", "trigger": "전송 비용이 월 삼십만 원을 넘으면 재검토", "trigger_class": "needs_mapping (월 전송 비용)"},
  ], not_decisions=["Terraform 도입 (오늘 정하지 않음)", "Nginx 설정 정리 공유 (할 일)"], text="""
@PM 오늘은 배포 구조 정리하는 자리니까 결론 위주로 가죠. 지금 스테이징이랑 운영이 둘 다 [[Docker Compose|EN]]로 떠 있잖아요.
@SRE 네. 서버 두 대에 [[Docker Compose|도커 컴포즈]] 파일을 하나씩 두고 [[Nginx|엔진엑스]]가 앞에서 요청을 받고 있어요. 솔직히 지금 규모면 큰 문제는 없습니다.
@BE 근데 지난주에 [[Kubernetes|EN]]로 옮기자는 얘기가 또 나왔죠. 오토스케일링 때문에요.
@SRE [[Kubernetes|케이에이츠]]까지 가면 클러스터를 운영할 사람이 따로 있어야 해요. 지금 저 혼자라 그건 무리입니다.
@PM 그러면 [[Kubernetes|쿠버]] 전환은 이번 분기에는 하지 않고, [[Docker Compose|도커 컴포즈]] 구성을 그대로 유지하죠.
@SRE 대신 기준은 있어야죠. 운영 서버가 다섯 대를 넘으면 그때 [[Kubernetes|쿠버네티스]] 전환을 다시 검토하는 걸로 하죠.
@PM 좋아요. 다음은 배포 파이프라인이요. 지금 [[Jenkins|젠킨스]] 서버가 하나 있는데 플러그인 업데이트할 때마다 깨지잖아요.
@BE 네, 지난달에만 두 번 멈췄어요. 저는 이참에 [[GitHub Actions|깃헙 액션]]으로 옮기는 게 맞다고 봐요. 저장소가 어차피 거기 있으니까요.
@SRE 저도 찬성이에요. [[Argo CD|아르고 씨디]]까지 붙이자는 의견도 있었는데, 그건 [[Kubernetes|쿠버]]를 안 쓰면 의미가 없어서요.
@PM 그럼 [[CI|씨아이]]는 [[GitHub Actions|깃허브 액션스]]로 옮기기로 하고, [[Jenkins|젠킨스]]는 이번 달 말까지만 운영하죠. [[Argo CD|아르고씨디]]는 도입하지 않습니다.
@BE 빌드 시간이 문제인데요. 지금 평균 십이 분 걸려요.
@PM 빌드 시간이 이십 분을 넘는 상태가 일주일 넘게 계속되면 러너 구성을 다시 보죠.
@SRE 인프라 코드는요? [[Terraform|테라폼]] 얘기는 어떻게 할까요?
@BE [[Terraform|EN]]은 써 보고 싶긴 한데, 지금 리소스가 열 개도 안 돼서 콘솔로 관리해도 돼요.
@PM 그건 오늘은 정하지 말죠. 다음 분기 계획 세울 때 다시 이야기해요.
@BE 마지막으로 정적 파일이요. 이미지랑 첨부 파일이 지금 서버 디스크에 계속 쌓이고 있어요.
@SRE [[S3|에스쓰리]]로 옮기고 앞에 [[CloudFront|클라우드프론트]]를 붙이면 깔끔하죠.
@PM 비용은요?
@SRE 지금 용량이면 한 달에 오만 원도 안 나와요.
@PM 그러면 업로드 파일은 [[S3|에스 쓰리]] 저장으로 바꾸고 [[CloudFront|클라우드 프런트]]를 앞에 두는 걸로 하죠. 전송 비용이 월 삼십만 원을 넘으면 다시 검토하고요.
@SRE 네, 그리고 [[Nginx|엔진 엑스]] 설정은 제가 이번 주에 정리해서 공유드릴게요.
"""),

"02_data_search": dict(title="데이터·검색 회의", decisions=[
    {"decision": "메시지 큐는 RabbitMQ를 그대로 유지한다", "trigger": "이벤트가 하루 오십만 건을 넘으면 Kafka 전환 재검토", "trigger_class": "needs_mapping (일일 이벤트 수)"},
    {"decision": "분석 쿼리는 PostgreSQL 읽기 전용 복제본으로만 돌린다", "trigger": "복제본 지연이 오 초를 넘으면 재검토", "trigger_class": "needs_mapping (복제 지연)"},
    {"decision": "MySQL 인덱스부터 개선한다 (OpenSearch는 지금 도입하지 않음)", "trigger": "검색 API p95가 800 밀리초 아래로 안 내려오면 OpenSearch 도입 재검토", "trigger_class": "metric_connected (search_api_p95_ms) — '아래로 안 내려오면' 표현 주의"},
    {"decision": "캐시는 Redis를 유지한다", "trigger": "메모리 사용률이 80%를 넘으면 노드 증설 검토", "trigger_class": "needs_mapping (메모리 사용률)"},
  ], not_decisions=["분석 DB 선택 ClickHouse vs BigQuery (오늘 결정하지 않음)", "pgvector 이전 (의견)", "Redshift 후보 제외 (현황 설명)"], text="""
@PM 오늘 안건은 데이터 쪽 세 가지예요. 주문 이벤트 처리, 검색, 그리고 분석용 DB요.
@BE 주문 이벤트는 지금 [[RabbitMQ|래빗엠큐]]로 받고 [[Celery|셀러리]] 워커가 처리하고 있어요. 하루에 대략 이만 건 정도요.
@DATA 분석팀에서는 [[Kafka|EN]]로 바꾸면 나중에 스트림 처리하기 좋다고 하던데요.
@BE [[Kafka|카프카]]가 좋긴 한데 지금 물량이면 과해요. 브로커 운영도 일이고요.
@PM 그러면 메시지 큐는 [[RabbitMQ|래빗 엠큐]] 그대로 유지하죠. 이벤트가 하루 오십만 건을 넘으면 [[Kafka|카프카]] 전환을 다시 봅시다.
@DATA 분석 DB는 고민이 좀 있어요. 지금 운영 [[PostgreSQL|포스트그레스]]에 바로 쿼리를 날리고 있거든요.
@BE 그게 제일 위험해요. 무거운 집계 하나 돌면 운영 응답이 같이 느려져요.
@DATA 그래서 [[ClickHouse|클릭하우스]]를 따로 두자는 안이 있고, [[BigQuery|빅쿼리]]로 보내자는 안도 있어요.
@PM 둘 중에 오늘 정할 수 있어요?
@DATA 아직은 비용 비교가 안 끝나서요. 다음 주에 견적 받고 다시 말씀드릴게요.
@PM 그럼 분석 DB 선택은 오늘 결정하지 않는 걸로 하죠. 대신 그 전까지 분석 쿼리는 [[PostgreSQL|포스그레]] 읽기 전용 복제본으로만 돌리기로 합시다.
@BE 복제본 지연이 오 초를 넘으면 알려 주세요. 그때 다시 볼게요.
@PM 검색은요? 상품 검색이 지금 [[MySQL|마이에스큐엘]] LIKE 쿼리잖아요.
@BE 네, 상품이 삼만 개를 넘어가면서 느려졌어요. [[p95|피구십오]]가 1.2초 정도 나와요.
@DATA [[OpenSearch|오픈서치]]를 붙이는 게 정석이긴 한데, 운영 부담이 있죠.
@BE 저는 [[PostgreSQL|EN]] 쪽으로 데이터를 옮기면서 [[pgvector|피지벡터]]랑 전문 검색을 같이 쓰는 방법도 보고 있어요.
@PM 그건 마이그레이션이 너무 크네요. 일단 [[MySQL|마이 에스큐엘]] 인덱스부터 손보고, 검색 [[API|에이피아이]] [[p95|피 구십오]]가 800 밀리초 아래로 안 내려오면 [[OpenSearch|오픈 서치]] 도입을 다시 검토하죠.
@DATA 참고로 [[Redshift|레드시프트]]는 후보에서 뺐어요. 이름이 [[Redis|레디스]]랑 비슷해서 회의록에서 자꾸 헷갈리던데, 둘은 완전히 다른 거예요.
@BE 캐시는 [[Redis|레디스]] 그대로 쓰는 거 맞죠?
@PM 네, 캐시는 [[Redis|EN]] 유지입니다. 메모리 사용률이 80%를 넘으면 그때 노드 증설을 보죠.
"""),

"03_auth_api": dict(title="인증·API 회의", decisions=[
    {"decision": "모바일 인증은 Keycloak을 직접 운영한다", "trigger": "월간 활성 사용자가 십만 명을 넘으면 관리형 서비스 재비교", "trigger_class": "needs_mapping (월간 활성 사용자 — user_count 아님)"},
    {"decision": "기업 고객 SSO(SAML 연동)는 지금 하지 않는다", "trigger": "고객이 계약할 때 SAML 연동을 요구하면", "trigger_class": "event"},
    {"decision": "내부 통신은 REST를 유지하고 gRPC는 도입하지 않는다", "trigger": None, "trigger_class": None},
    {"decision": "실시간 알림은 WebSocket으로 바꾼다", "trigger": "동시 접속이 만 명을 넘으면 별도 서버 분리 검토", "trigger_class": "needs_mapping (동시 접속자)"},
    {"decision": "Cloudflare를 앞단에 두고 레이트 리밋을 적용한다", "trigger": "로그인 실패가 하루 오천 건을 넘으면 정책 재검토", "trigger_class": "needs_mapping (일일 로그인 실패)"},
  ], not_decisions=["GraphQL (오늘 결론 내지 않음)", "Auth0 / Okta (비교·현황)"], text="""
@PM 오늘은 인증하고 [[API|에이피아이]] 구조 얘기예요. 지금 로그인은 자체 세션 방식이죠?
@BE 네, 서버 세션에 쿠키 방식이요. 모바일 앱 나오면서 [[JWT|제이더블유티]]로 바꾸자는 얘기가 있었어요.
@SEC [[JWT|조트]]로 가면 토큰 만료랑 폐기 처리를 꼼꼼하게 해야 해요. 리프레시 토큰이 탈취되면 골치 아파요.
@BE 그래서 직접 만들지 말고 [[Keycloak|EN]]이나 [[Auth0|오쓰제로]] 같은 걸 쓰자는 의견이었고요.
@PM 비용 차이가 커요?
@SEC [[Auth0|오스 제로]]는 월간 사용자 기준이라 사용자가 늘면 꽤 나오고, [[Keycloak|키 클락]]은 무료지만 우리가 운영해야죠.
@PM 그럼 모바일 인증은 [[Keycloak|키클록]]을 직접 운영하는 쪽으로 가죠. 월간 활성 사용자가 십만 명을 넘으면 관리형 서비스를 다시 비교하고요.
@SEC 기업 고객용 [[SSO|에스에스오]]는요? [[Okta|옥타]]를 쓰는 고객사가 하나 있어요.
@PM 그 고객이 계약할 때 [[SAML|쌤엘]] 연동을 요구하면 그때 붙이죠. 지금은 안 합니다.
@SEC 네, [[Keycloak|키클락]]이 [[SAML|EN]]을 지원하니까 나중에 붙이는 건 어렵지 않아요.
@BE [[API|에이피아이]] 쪽은요, 내부 서비스끼리 [[gRPC|지알피씨]]로 바꾸자는 안이 있었죠.
@FE 프론트에서는 [[GraphQL|그래프큐엘]]을 원하고요. 화면마다 필요한 필드가 달라서요.
@PM 둘 다 지금 당장 필요해요?
@BE 솔직히 아니요. 서비스가 세 개뿐이라 [[REST|레스트]]로 충분해요.
@PM 그러면 내부 통신은 [[REST|레스트]] 유지하고, [[gRPC|지 알 피 씨]]는 도입하지 않습니다. [[GraphQL|EN]]은 오늘 결론 내지 말고 화면 개편 때 다시 보죠.
@FE 실시간 알림은요? 지금 오 초마다 폴링하고 있어요.
@BE [[WebSocket|웹소켓]]으로 바꾸면 서버 부하가 오히려 줄어들 거예요.
@PM 좋아요, 알림은 [[WebSocket|웹 소켓]]으로 바꾸는 걸로 하죠. 동시 접속이 만 명을 넘으면 별도 서버로 분리하는 걸 검토하고요.
@SEC 마지막으로 공격 트래픽이요. 지난주에 로그인 [[API|에이피아이]]로 분당 삼천 건씩 요청이 들어왔어요.
@SEC [[Cloudflare|클라우드플레어]]를 앞단에 두고 레이트 리밋을 거는 게 제일 빠를 것 같아요.
@PM 그건 바로 하죠. [[Cloudflare|클라우드 플레어]] 적용하고, 로그인 실패가 하루 오천 건을 넘으면 정책을 다시 봅시다.
"""),

"04_observability_ai": dict(title="모니터링·AI 회의", decisions=[
    {"decision": "에러 추적은 Sentry를 도입하고 Datadog은 도입하지 않는다 (Prometheus·Grafana 유지)", "trigger": None, "trigger_class": None},
    {"decision": "OpenTelemetry는 지금 붙이지 않는다", "trigger": "장애 분석에 한 시간 넘게 걸리는 일이 한 달에 두 번 이상 생기면 도입 검토", "trigger_class": "needs_mapping (월간 장기 장애 분석 건수)"},
    {"decision": "음성 인식은 Whisper 로컬 실행을 유지한다", "trigger": "전사 시간이 녹음 길이의 절반을 넘기 시작하면 재검토", "trigger_class": "needs_mapping (전사 RTF)"},
  ], not_decisions=["로컬 모델 서빙 vLLM vs Ollama (오늘 결정하지 않음)", "벡터 DB Qdrant vs pgvector (다음 회의)", "LangChain 미사용 (의견으로만 기록)", "Confluence / Slack 공유 (할 일)"], text="""
@PM 오늘 마지막 회의예요. 모니터링이랑 AI 기능 두 가지만 보고 끝내죠.
@SRE 지금 메트릭은 [[Prometheus|EN]]로 모으고 [[Grafana|그라파나]] 대시보드로 보고 있어요. 에러 추적은 따로 없어요.
@BE [[Sentry|EN]]를 붙이면 스택 트레이스까지 바로 보이니까 디버깅이 훨씬 빨라져요.
@SRE [[Datadog|데이터독]]으로 다 합치자는 얘기도 있었는데 견적이 월 이백만 원 넘게 나와요.
@PM 그건 너무 비싸네요. 에러 추적은 [[Sentry|센트리]]를 도입하고, [[Datadog|데이터 독]]은 도입하지 않는 걸로 하죠.
@SRE [[Prometheus|프로메테우스]]랑 [[Grafana|EN]]는 그대로 두고요.
@BE 트레이싱은요? [[OpenTelemetry|오픈텔레메트리]]로 계측해 두면 나중에 백엔드를 바꿔도 되잖아요.
@SRE 좋은 생각인데 지금 붙이면 작업량이 커요. 장애 분석에 한 시간 넘게 걸리는 일이 한 달에 두 번 이상 생기면 그때 [[OpenTelemetry|오픈 텔레메트리]] 도입을 검토하죠.
@PM 네, 그렇게 하죠. 다음은 AI 요약 기능이요.
@ML 회의 요약은 지금 외부 [[API|에이피아이]]를 쓰고 있는데, 데이터를 밖으로 못 보내는 고객이 있어서 로컬 모델을 검토하고 있어요.
@ML 후보는 [[vLLM|브이엘엘엠]]으로 서빙하는 방법이랑 [[Ollama|올라마]]로 간단하게 띄우는 방법이에요.
@BE [[GPU|지피유]] 서버가 필요하겠네요.
@ML 네, 그래서 오늘 바로 정하기는 어렵고요. 성능 테스트 결과를 보고 다음 회의에서 정하고 싶어요.
@PM 그럼 로컬 모델 서빙 방식은 오늘 결정하지 않습니다.
@ML 음성 인식은 지금 [[Whisper|위스퍼]]를 로컬로 돌리고 있는데 이건 그대로 둬도 될 것 같아요.
@PM 네, 음성 인식은 [[Whisper|EN]] 로컬 실행을 유지하죠. 전사 시간이 녹음 길이의 절반을 넘기 시작하면 다시 봅시다.
@ML 그리고 검색용 벡터 DB는 [[Qdrant|큐드런트]]랑 [[pgvector|피지 벡터]] 중에 고민하고 있는데요.
@BE 저는 [[LangChain|랭체인]] 같은 프레임워크는 안 썼으면 해요. 디버깅이 어려워서요.
@PM 그건 의견으로만 적어 두죠. 벡터 DB랑 프레임워크는 다음 회의에서 같이 보겠습니다.
@SRE 참고로 지난주 장애 보고서는 [[Confluence|컨플루언스]]에 올려 뒀어요. 링크는 [[Slack|슬랙]]에 공유할게요.
@PM 네, 오늘은 여기까지 하죠.
"""),

"05_weekly_long": dict(title="주간 플랫폼 회의 (긴 회의, 혼합)", decisions=[
    {"decision": "결제 웹훅 재시도는 RabbitMQ 지연 큐로 처리한다 (Kafka 도입 제안은 취소됨)", "trigger": "웹훅 실패가 하루 천 건을 넘으면 재검토", "trigger_class": "needs_mapping (일일 웹훅 실패)"},
    {"decision": "SQLite에서 PostgreSQL로의 이전은 이번 분기에 하지 않는다", "trigger": "가입자 수가 이만 명을 넘으면 이전 재검토", "trigger_class": "metric_connected (user_count > 20000)"},
    {"decision": "배포 승인 단계는 GitHub Actions의 environment 승인으로 처리한다", "trigger": "배포 실패가 일주일에 세 번 이상 나오면 재검토", "trigger_class": "needs_mapping (주간 배포 실패)"},
    {"decision": "Grafana 알림은 Slack 채널 하나로 모은다", "trigger": None, "trigger_class": None},
  ], not_decisions=["Kafka 도입 (제안 후 같은 회의에서 취소)", "작년 Nginx→Cloudflare 결정 (과거 결정 설명)", "Terraform·Kubernetes (이번에는 논의만)", "Docker Desktop 라이선스 (다음 회의)", "Redis 캐시 TTL (의견)"], text="""
@PM 자, 주간 회의 시작할게요. 안건이 좀 많아서 하나씩 빠르게 가겠습니다. 첫 번째는 결제 웹훅 재시도예요.
@BE 결제사에서 오는 웹훅이 가끔 실패하는데, 지금은 실패하면 그냥 로그만 남기고 끝이에요. 어제도 세 건 놓쳤어요.
@BE 그래서 저는 이참에 [[Kafka|카프카]]를 도입해서 이벤트를 다 거기로 보내는 걸로 하죠, 라고 말하려고 했는데요.
@SRE 잠깐만요, [[Kafka|EN]]까지 갈 일인가요? 하루에 웹훅이 몇 건이에요?
@BE 하루 이천 건 정도요.
@SRE 그 정도면 지금 쓰고 있는 [[RabbitMQ|래빗엠큐]]에 지연 큐 하나 만드는 걸로 충분해요.
@BE 아, 그러네요. 방금 [[Kafka|카프카]] 도입하자고 한 건 취소할게요.
@PM 그럼 결제 웹훅 재시도는 [[RabbitMQ|래빗 엠 큐]] 지연 큐로 처리하는 걸로 하죠. 웹훅 실패가 하루 천 건을 넘으면 그때 다시 보고요.
@SRE 참고로 작년에 [[Nginx|엔진엑스]] 앞에 [[Cloudflare|클라우드플레어]]를 두기로 했던 것도 이런 식이었어요. 그때도 처음엔 거창하게 가자고 했다가 작게 시작했죠.
@PM 네, 그건 지난 일이니까 넘어가고요. 두 번째, 데이터베이스요.
@BE 지금 서비스 DB가 아직 [[SQLite|에스큐엘라이트]]인데, 동시 쓰기가 늘면서 가끔 잠금 에러가 나요.
@DATA 그래서 [[PostgreSQL|프로그레스큐엘]]로 옮기자는 얘기가 계속 나오죠.
@BE 저는 옮기는 건 찬성인데 지금은 아니라고 봐요. 기능 개발 일정이 너무 빡빡해서요.
@PM 잠금 에러가 얼마나 자주 나요?
@BE 일주일에 한두 번이요. 아직은 재시도로 버티고 있어요.
@PM 그러면 [[PostgreSQL|포스트그레스큐엘]] 이전은 이번 분기에는 하지 않는 걸로 하죠. 가입자 수가 이만 명을 넘으면 그때 이전을 다시 검토합시다.
@DATA 지금 가입자가 만 이천 명 정도니까 여유는 좀 있네요.
@PM 세 번째는 배포 승인이에요. 운영 배포를 아무나 누를 수 있는 게 문제였죠.
@SRE 네, 지금 [[GitHub Actions|깃허브 액션]] 워크플로를 누구나 수동 실행할 수 있어요.
@BE [[GitHub Actions|EN]]에 environment 승인 기능이 있으니까 그걸 쓰면 될 것 같아요. 별도 도구는 필요 없고요.
@PM 좋아요. 배포 승인은 [[GitHub Actions|깃헙 액션스]]의 environment 승인으로 처리하죠. 배포 실패가 일주일에 세 번 이상 나오면 다시 봅시다.
@SRE 그리고 [[Terraform|테라폼]]이랑 [[Kubernetes|쿠버네티스]] 얘기도 잠깐 나왔었는데요.
@PM 그건 오늘은 논의만 하고 넘어가죠. 둘 다 지금 우선순위가 아니에요.
@BE 아, 하나 더요. [[Docker|도커]] 데스크톱 라이선스가 내년부터 유료로 바뀐대요.
@SRE 그건 비용 확인하고 다음 회의에서 정하죠. 닥터 소견서처럼 근거를 좀 모아 와야 할 것 같아요.
@PM 네, 다음 회의 안건으로 넣어 둘게요. 네 번째, 알림이요.
@SRE 지금 [[Grafana|그라파나]] 알림이 이메일, 문자, [[Slack|슬랙]]으로 다 흩어져 있어서 아무도 안 봐요.
@PM 그럼 [[Grafana|그라파나]] 알림은 [[Slack|EN]] 채널 하나로 모으는 걸로 하죠.
@BE 캐시 쪽은요? [[Redis|레디스]] TTL을 좀 늘리면 좋겠다는 의견이 있어요.
@SRE 저는 지금도 괜찮다고 봐요. 레디 상태 체크만 제대로 되면요.
@PM 그건 의견으로만 남겨 두죠. 마지막으로 [[p95|피구십오]] 응답 시간 공유해 주세요.
@SRE 검색 [[API|에이피아이]] [[p95|피 나인티 파이브]]가 이번 주 평균 0.7초였어요. 지난주보다 0.1초 줄었습니다.
@PM 좋네요. 오늘은 여기까지 하겠습니다. 수고하셨어요.
"""),
}


def build():
    gold = {"version": "stt_term_holdout_v1", "created": "2026-12-05",
            "rules": "녹음 전에 고정. 녹음 후 대본·gold 수정 금지 (오류는 adjudications.json에 별도 기록). "
                     "읽는 법: EN = 영어 원어 발음, 한글 = 그 발음 그대로.",
            "scripts": {}}
    for sid, s in SCRIPTS.items():
        lines = [ln for ln in s["text"].strip().splitlines() if ln.strip()]
        plain, guide, occ = [], [f"# {sid} — {s['title']} (읽기 가이드)\n",
                                  "굵은 글씨가 기술 용어. 괄호 안이 **읽는 법**: `EN` = 영어 원어 발음, 한글 = 그 발음 그대로 읽기.\n"
                                  "화자 표시(PM, SRE…)는 소리 내 읽지 않는다. 여러 명이 나눠 읽어도, 한 명이 다 읽어도 된다.\n"], []
        seen_en: set[str] = set()
        seen_any: set[str] = set()
        for li, ln in enumerate(lines):
            m = re.match(r"@(\S+)\s+(.*)", ln)
            speaker, body = (m.group(1), m.group(2)) if m else ("", ln)
            for mm in MARK.finditer(body):
                canon, how = mm.group(1), mm.group(2)
                occ.append({"index": len(occ), "line": li + 1, "canonical": canon, "spoken_as": how,
                            "spoken_mode": "english" if how == "EN" else "korean_form",
                            "category": CATEGORY.get(canon, "other"), "seen_in_dev": canon in SEEN_IN_DEV,
                            "english_anchor_before": canon in seen_en, "first_mention": canon not in seen_any,
                            "context": MARK.sub(lambda x: x.group(1), body)})
                seen_any.add(canon)
                if how == "EN":
                    seen_en.add(canon)
            plain.append(MARK.sub(lambda x: x.group(1), body))
            guide.append(f"- **{speaker}**: " + MARK.sub(lambda x: f"**{x.group(1)}**({x.group(2)})", body))
        (HERE / f"script_{sid}.txt").write_text("\n\n".join(plain) + "\n", encoding="utf-8")
        (HERE / f"reading_guide_{sid}.md").write_text("\n".join(guide) + "\n", encoding="utf-8")
        gold["scripts"][sid] = {"title": s["title"], "recording_file": f"rec_{sid}.(m4a|wav)", "chars": sum(len(p) for p in plain),
                                "terms": occ, "decisions": s["decisions"], "not_decisions": s["not_decisions"]}
    (HERE / "gold.json").write_text(json.dumps(gold, ensure_ascii=False, indent=1), encoding="utf-8")
    for sid, g in gold["scripts"].items():
        t = g["terms"]
        print(sid, "chars", g["chars"], "terms", len(t), "korean_form", sum(x["spoken_mode"] == "korean_form" for x in t),
              "english", sum(x["spoken_mode"] == "english" for x in t), "new_terms", len({x["canonical"] for x in t if not x["seen_in_dev"]}),
              "decisions", len(g["decisions"]))


if __name__ == "__main__":
    build()
