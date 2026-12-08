"""스택 목록(영문 기술명)마다 한국 개발자가 말하는 한글 발음 표기 후보를 자동 생성 (사람 검수 없이 고정).
보내는 데이터: 공개 기술 이름 목록뿐 (회의 내용·녹음 없음). 모델: backend .env의 OpenRouter 설정 (키는 출력하지 않음).

  backend/.venv/bin/python gen_variants.py <stack_manifest.json> <out.json>
"""

import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend"))
from config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL, OPENROUTER_MODEL  # noqa: E402

PROMPT = """다음은 소프트웨어 기술 이름 목록이다. 각 이름에 대해 한국 개발자가 회의에서 소리 내어 말할 때 쓰는 한글 표기를 적어라.
- 실제로 흔히 쓰는 발음·줄임말만 (예: Kubernetes → 쿠버네티스, 쿠버, 케이에이츠 / PostgreSQL → 포스트그레스, 포스트그레스큐엘, 포스그레)
- 이름마다 1~6개. 글자 하나씩 읽기 같은 부자연스러운 형태는 넣지 않는다.
- 이미 영어 약어로만 말하는 것(예: API)은 한글 표기를 비워도 된다.
JSON만 출력: {"variants": {"<영문 이름>": ["한글 표기", ...], ...}}"""


def main(manifest_path: str, out_path: str):
    out = Path(out_path)
    if out.exists():
        raise SystemExit("이미 있음 (다시 생성하지 않는다)")
    stack = json.loads(Path(manifest_path).read_text())["stack"]
    body = {"model": OPENROUTER_MODEL, "temperature": 0,
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": json.dumps(stack, ensure_ascii=False)}],
            "response_format": {"type": "json_object"}}
    r = httpx.post(f"{OPENROUTER_BASE_URL}/chat/completions", json=body, timeout=300,
                   headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"})
    r.raise_for_status()
    data = r.json()
    text = data["choices"][0]["message"]["content"]
    variants = json.loads(text[text.find("{"): text.rfind("}") + 1])["variants"]
    out.write_text(json.dumps({"model": OPENROUTER_MODEL, "stack": stack, "variants": variants,
                               "usage": data.get("usage")}, ensure_ascii=False, indent=1))
    print("terms", len(stack), "with variants", sum(1 for v in variants.values() if v), "cost", (data.get("usage") or {}).get("cost"))


if __name__ == "__main__":
    main(*sys.argv[1:])
