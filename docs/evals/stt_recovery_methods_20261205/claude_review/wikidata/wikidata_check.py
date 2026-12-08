"""holdout v1 용어 49개의 Wikidata 한국어 이름 등록 여부 확인 (공개 API 읽기만)."""
import json, subprocess, time, urllib.parse
from pathlib import Path
UA = {"User-Agent": "term-coverage-eval/0.1"}
API = "https://www.wikidata.org/w/api.php"
gold = json.loads(Path("../../../datasets/stt_term_holdout_v1/gold.json").read_text())
terms = sorted({t["canonical"] for s in gold["scripts"].values() for t in s["terms"]})
TECH = ("software", "database", "framework", "library", "protocol", "service", "platform", "tool", "system", "language",
        "format", "standard", "web", "queue", "cloud", "server", "monitoring", "engine", "api", "authentication", "model")

def get(params):
    q = API + "?" + urllib.parse.urlencode({**params, "format": "json"})
    for attempt in range(4):
        out = subprocess.run(["curl", "-s", "--max-time", "20", "-A", UA["User-Agent"], q], capture_output=True, text=True)
        try:
            return json.loads(out.stdout)
        except json.JSONDecodeError:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Wikidata 응답 실패: {out.stdout[:120]!r}")

rows, picks = [], {}
for term in terms:
    hits = get({"action": "wbsearchentities", "search": term, "language": "en", "type": "item", "limit": 5}).get("search", [])
    pick = next((h for h in hits if any(k in (h.get("description") or "").lower() for k in TECH)), None)
    rows.append({"term": term, "qid": pick["id"] if pick else None, "en_desc": pick.get("description") if pick else None,
                 "ko_label": None, "ko_aliases": []})
    time.sleep(1.5)
ids = [r["qid"] for r in rows if r["qid"]]
ents = {}
for i in range(0, len(ids), 50):  # 한 번에 최대 50개
    ents.update(get({"action": "wbgetentities", "ids": "|".join(ids[i:i + 50]), "props": "labels|aliases", "languages": "ko"})["entities"])
for r in rows:
    e = ents.get(r["qid"] or "", {})
    r["ko_label"] = (e.get("labels", {}).get("ko") or {}).get("value")
    r["ko_aliases"] = [a["value"] for a in e.get("aliases", {}).get("ko", [])]
Path("wikidata_coverage.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
for r in rows:
    print(f"{r['term']:<16} {r['qid'] or '-':<11} ko={r['ko_label']!s:<14} aliases={r['ko_aliases'][:3]}  ({(r['en_desc'] or '')[:40]})")
