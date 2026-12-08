"""holdout v2: _authoring/sources.json + stack_manifest.json → 대본 / 읽기 가이드 / gold.json (녹음 전 1회).
마크업 [[정식표기|읽는 법]] (EN = 영어 원어 발음). 대본은 별도 에이전트가 방법·이전 데이터를 보지 않고 작성했다."""

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = re.compile(r"\[\[([^|\]]+)\|([^\]]+)\]\]")


def build():
    sources = json.loads((HERE / "_authoring" / "sources.json").read_text())
    manifest = json.loads((HERE / "_authoring" / "stack_manifest.json").read_text())
    stack = set(manifest["stack"])
    gold = {"version": "stt_term_holdout_v2", "created": "2026-12-06", "company": manifest.get("company"),
            "domain": manifest.get("domain"), "stack": manifest["stack"], "scripts": {}}
    for sid, s in sources.items():
        lines = [ln for ln in s["text"].strip().splitlines() if ln.strip()]
        plain, guide, occ = [], [f"# {sid} — {s['title']} (읽기 가이드)\n",
                                  "굵은 글씨가 기술 용어. 괄호 안이 **읽는 법**: `EN` = 영어 원어 발음, 한글 = 그 발음 그대로.\n"
                                  "화자 표시(PM, BE…)는 읽지 않는다. 혼자 읽어도, 나눠 읽어도 된다.\n"], []
        seen_en: set[str] = set()
        for li, ln in enumerate(lines):
            m = re.match(r"@(\S+)\s+(.*)", ln)
            speaker, body = (m.group(1), m.group(2)) if m else ("", ln)
            for mm in MARK.finditer(body):
                canon, how = mm.group(1).strip(), mm.group(2).strip()
                occ.append({"index": len(occ), "line": li + 1, "canonical": canon, "spoken_as": how,
                            "spoken_mode": "english" if how == "EN" else "korean_form", "in_stack": canon in stack,
                            "english_anchor_before": canon in seen_en, "context": MARK.sub(lambda x: x.group(1), body)})
                if how == "EN":
                    seen_en.add(canon)
            plain.append(MARK.sub(lambda x: x.group(1), body))
            guide.append(f"- **{speaker}**: " + MARK.sub(lambda x: f"**{x.group(1)}**({x.group(2)})", body))
        (HERE / f"script_{sid}.txt").write_text("\n\n".join(plain) + "\n", encoding="utf-8")
        (HERE / f"reading_guide_{sid}.md").write_text("\n".join(guide) + "\n", encoding="utf-8")
        gold["scripts"][sid] = {"title": s["title"], "chars": sum(len(p) for p in plain), "terms": occ,
                                "decisions": s.get("decisions", []), "not_decisions": s.get("not_decisions", [])}
    (HERE / "gold.json").write_text(json.dumps(gold, ensure_ascii=False, indent=1), encoding="utf-8")
    t = [x for g in gold["scripts"].values() for x in g["terms"]]
    print("scripts", len(gold["scripts"]), "terms", len(t), "distinct", len({x["canonical"] for x in t}),
          "english", sum(x["spoken_mode"] == "english" for x in t), "in_stack", sum(x["in_stack"] for x in t),
          "chars", [g["chars"] for g in gold["scripts"].values()])


if __name__ == "__main__":
    build()
