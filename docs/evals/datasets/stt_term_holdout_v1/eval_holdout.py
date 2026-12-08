"""holdout v1 평가 실행 (EVAL_PLAN.md에 고정한 방법 그대로).

  python3 eval_holdout.py stt      # 녹음당 1회 STT (-l ko, 힌트 없음, -ojf)
  python3 eval_holdout.py crops    # E2 crop 대상 선정 + -l en 재인식 (상한 150)
  python3 eval_holdout.py score    # 정렬·방법별 후보·채점 → results/summary.json, results/occurrences.json
결과는 results/에만 쓴다. 이미 있는 결과는 다시 실행하지 않는다.
"""

import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REC = HERE / "recordings"
RES = HERE / "results"
MODEL = str(Path.home() / "models" / "whisper" / "ggml-large-v3-turbo-q5_0.bin")
CODEX = HERE.parent.parent / "stt_recovery_methods_20261205"
sys.path.insert(0, str(CODEX))
import resolver_experiment as T3  # noqa: E402  (수정 없이 import만)

IDS = ["01_infra_deploy", "02_data_search", "03_auth_api", "04_observability_ai", "05_weekly_long"]
CROP_CAP = 150
DEV_GLOSSARY = list(T3.ALIASES)
DISTRACTORS = {"02_data_search": ["레드시프트", "Redshift"], "05_weekly_long": ["닥터", "레디 상태", "레디"]}


def rec_path(sid):
    return REC / f"#{sid}.m4a"


def whisper(audio, base, lang):
    if Path(f"{base}.json").exists():
        return "skip"
    r = subprocess.run(["whisper-cli", "-m", MODEL, "-f", str(audio), "-l", lang, "-ojf", "-of", str(base), "-np"],
                       capture_output=True, text=True)
    Path(f"{base}.log").write_text(f"returncode={r.returncode}\n" + r.stderr[-1500:])
    return r.returncode


def to_wav(src, dst, start=None, dur=None):
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.2f}", "-t", f"{dur:.2f}"]
    cmd += ["-i", str(src), "-ar", "16000", "-ac", "1", str(dst)]
    subprocess.run(cmd, check=True)


def stt():
    RES.mkdir(exist_ok=True)
    for sid in IDS:
        wav = RES / f"{sid}.wav"
        if not wav.exists():
            to_wav(rec_path(sid), wav)
        print(sid, whisper(wav, RES / f"stt_{sid}", "ko"))


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8", errors="replace"))


def transcript_and_words(sid):
    """전사 문자열(세그먼트 text를 공백으로 이음) + 단어 목록 (전사 내 char span, 최소 token p, 시간)"""
    d = load_json(RES / f"stt_{sid}.json")
    text, words, probs = "", [], []
    for seg in d["transcription"]:
        seg_text = seg["text"].strip()
        base = len(text) + (1 if text else 0)
        text += (" " if text else "") + seg_text
        toks = [t for t in seg.get("tokens", []) if not t["text"].startswith("[_")]
        probs += [t["p"] for t in toks]
        cursor, cur = 0, None
        for t in toks:
            piece = t["text"]
            if piece.startswith(" ") or cur is None:
                if cur:
                    words.append(cur)
                stripped = piece.lstrip()
                pos = seg_text.find(stripped, cursor) if stripped else cursor
                pos = cursor if pos < 0 else pos
                cur = {"w": stripped, "p": t["p"], "t0": t["offsets"]["from"], "t1": t["offsets"]["to"], "start": base + pos}
                cursor = pos + len(stripped)
            else:
                cur["w"] += piece
                cur["p"] = min(cur["p"], t["p"])
                cur["t1"] = t["offsets"]["to"]
                cursor += len(piece)
        if cur:
            words.append(cur)
    for w in words:
        w["end"] = w["start"] + len(w["w"])
    return text, words, sorted(probs)


def crop_targets(sid):
    text, words, probs = transcript_and_words(sid)
    q10 = probs[len(probs) // 10]
    return [w for w in words if len(re.findall(r"[가-힣]", w["w"])) >= 2 and not re.search(r"[A-Za-z]", w["w"]) and w["p"] <= q10], q10


def crops():
    plan, runs = [], 0
    allt = []
    for sid in IDS:
        tg, q10 = crop_targets(sid)
        allt += [(w["p"], sid, i, w) for i, w in enumerate(tg)]
    allt.sort(key=lambda x: x[0])
    for p, sid, i, w in allt[:CROP_CAP]:
        tag = f"crop_{sid}_{i:03d}"
        wav = RES / f"{tag}.wav"
        start = max(0, w["t0"] / 1000 - 0.4)
        dur = (w["t1"] - w["t0"]) / 1000 + 0.8
        if not wav.exists():
            to_wav(RES / f"{sid}.wav", wav, start, dur)
        rc = whisper(wav, RES / tag, "en")
        runs += 1
        plan.append({"tag": tag, "sid": sid, "word": w["w"], "p": round(w["p"], 4), "start": w["start"], "end": w["end"],
                     "t0_ms": w["t0"], "t1_ms": w["t1"], "rc": rc})
    (RES / "crop_plan.json").write_text(json.dumps({"cap": CROP_CAP, "candidates_total": len(allt), "run": runs, "crops": plan},
                                                   ensure_ascii=False, indent=1))
    print("crop targets", len(allt), "run", runs)


def norm(s):
    return re.sub(r"[^a-z0-9가-힣]", "", s.lower())


def script_occurrences(sid, gold):
    """대본 평문(줄을 공백으로 이음)과 용어 출현별 char span"""
    lines = (HERE / f"script_{sid}.txt").read_text(encoding="utf-8").split("\n\n")
    lines = [ln.strip() for ln in lines if ln.strip()]
    text, spans = "", []
    terms = gold["scripts"][sid]["terms"]
    ti = 0
    for li, ln in enumerate(lines):
        base = len(text) + (1 if text else 0)
        text += (" " if text else "") + ln
        cursor = 0
        while ti < len(terms) and terms[ti]["line"] == li + 1:
            c = terms[ti]["canonical"]
            pos = ln.find(c, cursor)
            assert pos >= 0, (sid, li, c)
            spans.append((base + pos, base + pos + len(c)))
            cursor = pos + len(c)
            ti += 1
    assert ti == len(terms)
    return text, spans


def align_windows(script, transcript, spans):
    sm = difflib.SequenceMatcher(None, script, transcript, autojunk=False)
    blocks = sm.get_matching_blocks()
    smap = {}
    for a, b, n in blocks:
        for k in range(n):
            smap[a + k] = b + k
    out = []
    for s, e in spans:
        prev = max((smap[i] for i in range(max(0, s - 40), s) if i in smap), default=None)
        nxt = min((smap[i] for i in range(e, min(len(script), e + 40)) if i in smap), default=None)
        if prev is None or nxt is None or nxt <= prev:
            out.append(None)
        else:
            out.append((prev + 1, nxt))
    return out


def overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


def score():
    gold = json.loads((HERE / "gold.json").read_text())
    occ_rows, cand_rows = [], []
    for sid in IDS:
        transcript, words, _ = transcript_and_words(sid)
        script, spans = script_occurrences(sid, gold)
        windows = align_windows(script, transcript, spans)
        terms = gold["scripts"][sid]["terms"]
        meeting_glossary = sorted({t["canonical"] for t in terms})
        cands = {"M1": [], "M2-dev": [], "M2-meeting": []}
        for a in T3.annotate(transcript, DEV_GLOSSARY)["annotations"]:
            if a["canonical_candidate"]:
                cands["M1"].append({"span": (a["start"], a["end"]), "canonical": a["canonical_candidate"], "surface": a["surface"],
                                    "why": a["reason"]})
        crop_plan = json.loads((RES / "crop_plan.json").read_text())
        for c in [c for c in crop_plan["crops"] if c["sid"] == sid]:
            d = load_json(RES / f"{c['tag']}.json")
            out = " ".join(s["text"].strip() for s in d["transcription"])
            for scope_name, scope in (("M2-dev", DEV_GLOSSARY), ("M2-meeting", meeting_glossary)):
                hits = [g for g in scope if norm(g) and norm(g) in norm(out)]
                hits = [g for g in hits if not any(norm(g) in norm(h) and g != h for h in hits)]  # 더 긴 용어 우선
                for g in hits:
                    cands[scope_name].append({"span": (c["start"], c["end"]), "canonical": g, "surface": c["word"], "why": f"en crop: {out[:80]}"})
        cands["M3"] = cands["M1"] + cands["M2-meeting"]
        for i, t in enumerate(terms):
            w = windows[i]
            win_text = transcript[w[0]:w[1]] if w else None
            row = {"sid": sid, "index": i, "canonical": t["canonical"], "spoken_as": t["spoken_as"], "spoken_mode": t["spoken_mode"],
                   "category": t["category"], "seen_in_dev": t["seen_in_dev"], "english_anchor_before": t["english_anchor_before"],
                   "stt_window": win_text, "aligned": w is not None}
            row["M0"] = bool(win_text) and norm(t["canonical"]) in norm(win_text)
            for m, cl in cands.items():
                row[m] = row["M0"] or (w is not None and any(c["canonical"] == t["canonical"] and overlaps(c["span"], w) for c in cl))
            occ_rows.append(row)
        for m, cl in cands.items():
            for c in cl:
                matched = [terms[i]["canonical"] for i, w in enumerate(windows) if w and overlaps(c["span"], w)]
                dist = any(d in transcript[max(0, c["span"][0] - 2):c["span"][1] + 2] for d in DISTRACTORS.get(sid, []))
                cand_rows.append({"sid": sid, "method": m, "canonical": c["canonical"], "surface": c["surface"], "why": c["why"],
                                  "correct": c["canonical"] in matched, "overlaps_gold": matched, "distractor": dist})
        (RES / f"transcript_{sid}.txt").write_text(transcript, encoding="utf-8")

    def rate(rows, m):
        return {"hit": sum(r[m] for r in rows), "n": len(rows), "rate": round(sum(r[m] for r in rows) / len(rows), 3) if rows else None}

    methods = ["M0", "M1", "M2-dev", "M2-meeting", "M3"]
    groups = {"all": occ_rows,
              "spoken_english": [r for r in occ_rows if r["spoken_mode"] == "english"],
              "spoken_korean_form": [r for r in occ_rows if r["spoken_mode"] == "korean_form"],
              "korean_with_anchor": [r for r in occ_rows if r["spoken_mode"] == "korean_form" and r["english_anchor_before"]],
              "korean_no_anchor": [r for r in occ_rows if r["spoken_mode"] == "korean_form" and not r["english_anchor_before"]],
              "seen_in_dev": [r for r in occ_rows if r["seen_in_dev"]], "new_terms": [r for r in occ_rows if not r["seen_in_dev"]],
              "product": [r for r in occ_rows if r["category"] == "product"], "acronym": [r for r in occ_rows if r["category"] == "acronym"],
              "concept": [r for r in occ_rows if r["category"] == "concept"]}
    cand_summary = {}
    for m in methods[1:]:
        cs = [c for c in cand_rows if c["method"] == m]
        uniq = {(c["sid"], c["canonical"], c["surface"], c["correct"]) for c in cs}
        cand_summary[m] = {"candidates": len(cs), "correct": sum(c["correct"] for c in cs), "wrong": sum(not c["correct"] for c in cs),
                           "distractor_hits": sum(c["distractor"] for c in cs), "precision": round(sum(c["correct"] for c in cs) / len(cs), 3) if cs else None}
    crop_plan = json.loads((RES / "crop_plan.json").read_text())
    summary = {"recall_by_group": {g: {m: rate(rows, m) for m in methods} for g, rows in groups.items()},
               "candidates": cand_summary, "unaligned_occurrences": sum(not r["aligned"] for r in occ_rows),
               "crops": {"targets": crop_plan["candidates_total"], "run": crop_plan["run"]}}
    (RES / "occurrences.json").write_text(json.dumps(occ_rows, ensure_ascii=False, indent=1))
    (RES / "candidates.json").write_text(json.dumps(cand_rows, ensure_ascii=False, indent=1))
    (RES / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({g: {m: v["rate"] for m, v in d.items()} for g, d in summary["recall_by_group"].items()}, ensure_ascii=False, indent=0))
    print(json.dumps(cand_summary, ensure_ascii=False), "unaligned", summary["unaligned_occurrences"])


if __name__ == "__main__":
    {"stt": stt, "crops": crops, "score": score}[sys.argv[1]]()
