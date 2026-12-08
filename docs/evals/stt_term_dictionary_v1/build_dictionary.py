"""사전 조립 (녹음 전, 사람 수정 없음).
tier A(프로젝트): 스택 정식 표기 + 자동 발음 표기(stack_variants_v2.json) + 같은 영어 이름의 Wikidata 한글 이름
tier B(범용): Wikidata 소프트웨어 한글 이름 중 tier A가 아닌 것"""
import json, re
from pathlib import Path
v = json.loads(Path("stack_variants_v2.json").read_text())
wd = json.loads(Path("wikidata_generic_software_ko.json").read_text())["entries"]
stack = v["stack"]
low = {s.lower(): s for s in stack}
entries = []
for s in stack:
    entries.append({"canonical": s, "surface": s, "tier": "A", "source": "canonical"})
    for k in v["variants"].get(s, []):
        entries.append({"canonical": s, "surface": k, "tier": "A", "source": "llm_variant"})
for e in wd:
    canon = low.get(e["en"].lower())
    for k in e["ko"]:
        if not re.search(r"[가-힣]", k):
            continue
        entries.append({"canonical": canon or e["en"], "surface": k, "tier": "A" if canon else "B",
                        "source": f"wikidata:{e['qid']}"})
seen, out = set(), []
for e in entries:
    key = (e["canonical"], e["surface"], e["tier"])
    if key not in seen:
        seen.add(key); out.append(e)
Path("dictionary_v2.json").write_text(json.dumps({"built_before_recording": True, "stack_terms": len(stack), "entries": out},
                                                 ensure_ascii=False, indent=0))
from collections import Counter
print(Counter((e["tier"], e["source"].split(":")[0]) for e in out), "total", len(out))
