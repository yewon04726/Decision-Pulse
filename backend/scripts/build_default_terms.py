"""기본 기술 용어 사전(backend/data/default_terms.json)을 1회 만든다.

- 정식 표기 목록(아래 NAMES)은 널리 쓰이는 개발 도구 이름이다. 회의 내용이나 평가 정답에서 가져오지 않았다.
- 한국어 발음 표기는 OpenRouter LLM으로 만든다. holdout v2와 같은 프롬프트를 쓰고, 보내는 것은 이름 목록뿐이다.
- 일반 단어와 겹치는 표기(STOP_SURFACES)는 뺀다. 예: 아마존, 스프링, 볼트.
  v2 평가에서 범용 사전이 일반 단어 오탐을 낸 것을 반영했다.
- 이미 파일이 있으면 다시 만들지 않는다.

실행 (backend 폴더에서): .venv/bin/python scripts/build_default_terms.py
제외 목록만 바꿨을 때: .venv/bin/python scripts/build_default_terms.py --refilter (LLM 호출 없음)
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from services.term_dictionary import generate_variants  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "default_terms.json"

NAMES = [
    # 언어·런타임
    "TypeScript", "JavaScript", "Python", "Java", "Kotlin", "Go", "Rust", "Swift", "Node.js", "Deno",
    # 프론트엔드·모바일
    "React", "Next.js", "Vue", "Nuxt", "Svelte", "Angular", "React Native", "Flutter", "Expo", "Vite", "Webpack",
    "Tailwind CSS", "Storybook", "Redux", "Zustand", "React Query",
    # 백엔드 프레임워크
    "Spring Boot", "FastAPI", "Django", "Flask", "Express", "NestJS", "GraphQL", "gRPC",
    # 데이터베이스·검색·캐시
    "PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis", "Elasticsearch", "OpenSearch", "DynamoDB", "Cassandra",
    "ClickHouse", "Snowflake", "BigQuery", "Redshift", "Supabase", "Firebase", "pgvector", "Qdrant", "Pinecone",
    "Milvus", "Chroma",
    # 메시징·스트리밍
    "Kafka", "Kafka Connect", "RabbitMQ", "Amazon SQS", "Amazon SNS", "Debezium", "Apache Flink", "Apache Spark",
    "Airflow", "dbt",
    # 클라우드
    "AWS", "Amazon S3", "Amazon EC2", "Amazon EKS", "Amazon ECS", "Amazon RDS", "AWS Lambda", "Amazon MSK",
    "CloudFront", "Google Cloud", "Azure", "Cloudflare", "Vercel", "Netlify",
    # 인프라·배포
    "Kubernetes", "Docker", "Docker Compose", "Helm", "Terraform", "Ansible", "Argo CD", "Jenkins",
    "GitHub Actions", "GitLab CI", "Nginx", "Istio", "Karpenter", "Vault", "Keycloak", "Auth0",
    # 관측
    "Datadog", "Sentry", "Grafana", "Grafana Loki", "Grafana Tempo", "Prometheus", "OpenTelemetry", "Jaeger",
    "New Relic", "PagerDuty", "Kibana", "Logstash",
    # 테스트
    "Jest", "Vitest", "Playwright", "Cypress", "Selenium", "JMeter", "k6",
    # 협업·도구
    "GitHub", "GitLab", "Jira", "Confluence", "Slack", "Notion", "Figma", "Linear",
    # 분석·마케팅
    "Amplitude", "Mixpanel", "Google Analytics", "Looker Studio", "Tableau", "Braze",
    # AI·ML
    "PyTorch", "TensorFlow", "MLflow", "Hugging Face", "LangChain", "vLLM", "Ollama", "OpenAI", "Whisper",
    # 결제
    "Toss Payments", "Stripe",
]

# 일반 단어와 같은 표기는 넣지 않는다 (회의에서 기술명이 아닌 뜻으로 자주 쓰인다)
STOP_SURFACES = {
    # 일반 단어·흔한 표현
    "아마존", "스프링", "볼트", "비트", "고", "뷰", "익스프레스", "엑스포", "리니어", "크로마", "스파크", "플링크",
    "템포", "노드", "람다", "네스트", "앰플", "오텔", "테이블로", "지에이", "티에스", "컨플", "컴포즈", "다이나모",
    "타스", "알엔", "엘라스틱", "넥스트", "루커", "아르고", "스위프트", "로키",
}


def refilter():
    """LLM을 다시 부르지 않고, 저장된 생성 결과(terms + dropped)에 STOP_SURFACES만 다시 적용한다."""
    data = json.loads(OUT.read_text())
    raw = {n: list(v) for n, v in data["terms"].items()}
    for n, v in data["dropped_common_words"]:
        raw[n].append(v)
    data["terms"], data["dropped_common_words"] = _filter(raw)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("terms", len(data["terms"]), "variants", sum(len(v) for v in data["terms"].values()),
          "dropped", len(data["dropped_common_words"]))


def _filter(raw: dict[str, list[str]]):
    terms, dropped = {}, []
    for name in NAMES:
        keep = []
        for v in raw.get(name, []):
            v = " ".join(v.split())
            if v.replace(" ", "") in STOP_SURFACES or len(v.replace(" ", "")) < 2:
                dropped.append((name, v))
            elif v not in keep:
                keep.append(v)
        terms[name] = keep
    return terms, dropped


async def main():
    if OUT.exists():
        raise SystemExit(f"이미 있음: {OUT} (다시 만들지 않는다)")
    if len(set(NAMES)) != len(NAMES):
        raise SystemExit("NAMES 중복")
    variants: dict[str, list[str]] = {}
    for i in range(0, len(NAMES), 40):
        batch = NAMES[i:i + 40]
        variants.update(await generate_variants(batch))
    terms, dropped = _filter(variants)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"version": 1, "model": config.OPENROUTER_MODEL, "terms": terms,
                               "dropped_common_words": dropped}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("terms", len(terms), "variants", sum(len(v) for v in terms.values()), "dropped", len(dropped))


if __name__ == "__main__":
    refilter() if sys.argv[1:] == ["--refilter"] else asyncio.run(main())
