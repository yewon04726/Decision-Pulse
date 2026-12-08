"""범용 소프트웨어 한글 이름 사전 (프로젝트와 무관, Wikidata 공개 데이터). 대본·녹음을 보기 전에 만든다.
소프트웨어 계열 항목 중 한국어 이름(한글 포함)과 영어 이름이 둘 다 있는 것."""
import json, re, subprocess, time, urllib.parse
from pathlib import Path
CLASSES = ["Q7397", "Q341", "Q506883", "Q1639024", "Q166142", "Q9143", "Q8366", "Q176165", "Q5300", "Q1193246", "Q1172284"]
# software, free software, FOSS, mathematical software?, application, programming language, algorithm?, RDBMS?, ... (질의 실패 시 줄인다)
def run(cls):
    q = f"""SELECT DISTINCT ?item ?en ?ko WHERE {{
      ?item wdt:P31/wdt:P279? wd:{cls} .
      ?item rdfs:label ?en FILTER(LANG(?en)="en")
      {{ ?item rdfs:label ?ko FILTER(LANG(?ko)="ko") }} UNION {{ ?item skos:altLabel ?ko FILTER(LANG(?ko)="ko") }}
      FILTER(REGEX(?ko, "[가-힣]"))
    }}"""
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})
    out = subprocess.run(["curl", "-s", "--max-time", "120", "-A", "term-coverage-eval/0.1", url], capture_output=True, text=True)
    try:
        return json.loads(out.stdout)["results"]["bindings"]
    except json.JSONDecodeError:
        return None
entries, log = {}, {}
for cls in CLASSES:
    rows = run(cls)
    log[cls] = None if rows is None else len(rows)
    for b in rows or []:
        qid = b["item"]["value"].rsplit("/", 1)[-1]
        e = entries.setdefault(qid, {"qid": qid, "en": b["en"]["value"], "ko": set()})
        e["ko"].add(re.sub(r"\s*\(.*?\)", "", b["ko"]["value"]).strip())
    time.sleep(5)
out = [{"qid": e["qid"], "en": e["en"], "ko": sorted(k for k in e["ko"] if k)} for e in entries.values()]
Path("wikidata_generic_software_ko.json").write_text(json.dumps({"classes": log, "entries": out}, ensure_ascii=False, indent=0))
print(log, "entries", len(out))
