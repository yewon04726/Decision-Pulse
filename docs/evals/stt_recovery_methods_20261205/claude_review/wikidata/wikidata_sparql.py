"""holdout v1 용어의 Wikidata 한국어 이름/별칭 확인 — SPARQL 1회 요청 (API rate limit 회피). 공개 데이터 읽기만."""
import json, subprocess, urllib.parse
from pathlib import Path
gold = json.loads(Path("../../../datasets/stt_term_holdout_v1/gold.json").read_text())
terms = sorted({t["canonical"] for s in gold["scripts"].values() for t in s["terms"]})
values = " ".join(json.dumps(t) + "@en" for t in terms)
query = f"""
SELECT ?term ?item ?itemDesc ?ko (GROUP_CONCAT(DISTINCT ?alias; separator="|") AS ?aliases) (COUNT(DISTINCT ?site) AS ?sitelinks) WHERE {{
  VALUES ?term {{ {values} }}
  ?item rdfs:label ?term .
  OPTIONAL {{ ?item schema:description ?itemDesc FILTER(LANG(?itemDesc)="en") }}
  OPTIONAL {{ ?item rdfs:label ?ko FILTER(LANG(?ko)="ko") }}
  OPTIONAL {{ ?item skos:altLabel ?alias FILTER(LANG(?alias)="ko") }}
  OPTIONAL {{ ?site schema:about ?item }}
}} GROUP BY ?term ?item ?itemDesc ?ko
"""
url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": query, "format": "json"})
out = subprocess.run(["curl", "-s", "--max-time", "60", "-A", "term-coverage-eval/0.1", url], capture_output=True, text=True)
data = json.loads(out.stdout)["results"]["bindings"]
best = {}
for b in data:  # 같은 영어 이름의 항목이 여럿이면 sitelink(위키 문서 수)가 가장 많은 것 = 가장 대표적인 항목
    t = b["term"]["value"]; n = int(b["sitelinks"]["value"])
    if t not in best or n > best[t]["sitelinks"]:
        best[t] = {"term": t, "qid": b["item"]["value"].rsplit("/", 1)[-1], "en_desc": b.get("itemDesc", {}).get("value"),
                   "ko_label": b.get("ko", {}).get("value"), "ko_aliases": [a for a in b.get("aliases", {}).get("value", "").split("|") if a],
                   "sitelinks": n}
rows = [best.get(t, {"term": t, "qid": None, "en_desc": None, "ko_label": None, "ko_aliases": [], "sitelinks": 0}) for t in terms]
Path("wikidata_coverage.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
for r in rows:
    print(f"{r['term']:<16} {r['qid'] or '-':<11} ko={r['ko_label']!s:<14} aliases={r['ko_aliases'][:3]} ({(r['en_desc'] or '')[:35]})")
