"""Claude 검토 실험 (PROGRESS.md #1에 고정한 계획). 로컬 whisper.cpp만, production/DB 변경 없음.
  python3 run_review.py e1    # full_db / full_ops: -l ko, 힌트 없음, -ojf (token 확률)
  python3 run_review.py e2    # E1 token 시간으로 용어 span crop → -l en / -l auto
결과는 results/에만 쓴다. 이미 있는 결과는 다시 실행하지 않는다."""
import json, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
CLIPS = HERE.parent / "clips"
RES = HERE / "results"
MODEL = str(Path.home() / "models" / "whisper" / "ggml-large-v3-turbo-q5_0.bin")
SUSPECTS = ["프로그레스", "기터브", "에디셋", "TV", "레디스", "일라스틱", "엘라스틱"]
CONTROLS = ["사용자", "배포", "기능"]


def whisper(wav, base, lang, extra=()):
    if Path(str(base) + ".json").exists():
        print("skip (exists)", base); return
    cmd = ["whisper-cli", "-m", MODEL, "-f", str(wav), "-l", lang, "-ojf", "-of", str(base), "-np", *extra]
    r = subprocess.run(cmd, capture_output=True, text=True)
    (Path(str(base) + ".cmd.txt")).write_text(" ".join(cmd) + f"\nreturncode={r.returncode}\n" + r.stderr[-2000:])
    print(base.name, "rc", r.returncode)


def tokens(path):
    d = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    out = []
    for seg in d["transcription"]:
        for t in seg.get("tokens", []):
            if t["text"].startswith("[_"):
                continue
            out.append({"text": t["text"], "p": t["p"], "t0": t["offsets"]["from"], "t1": t["offsets"]["to"], "seg": seg["text"]})
    return out


def e1():
    for name in ("full_db", "full_ops"):
        whisper(CLIPS / f"{name}.wav", RES / f"E1_{name}", "ko")


def find_spans(toks, word):
    """연속 token을 이어 붙여 word가 시작되는 token 위치들 → (t0, t1, joined text, token probs)"""
    spans = []
    for i in range(len(toks)):
        joined, j = "", i
        while j < len(toks) and len(joined.replace(" ", "")) < len(word) + 6:
            joined += toks[j]["text"]; j += 1
            if word in joined.replace(" ", "") and word not in "".join(t["text"] for t in toks[i + 1:j]).replace(" ", ""):
                spans.append((toks[i]["t0"], toks[j - 1]["t1"], joined.strip(), [round(t["p"], 3) for t in toks[i:j]]))
                break
    out = []
    for s in spans:
        if not out or s[0] >= out[-1][1]:
            out.append(s)
    return out


def e2():
    plan = []
    for name in ("full_db", "full_ops"):
        toks = tokens(RES / f"E1_{name}.json")
        for w in SUSPECTS:
            for k, (t0, t1, txt, ps) in enumerate(find_spans(toks, w)):
                plan.append({"src": name, "kind": "suspect", "word": w, "k": k, "t0_ms": t0, "t1_ms": t1, "asr": txt, "token_p": ps})
        for w in CONTROLS:
            sp = find_spans(toks, w)
            if sp:
                t0, t1, txt, ps = sp[0]
                plan.append({"src": name, "kind": "control", "word": w, "k": 0, "t0_ms": t0, "t1_ms": t1, "asr": txt, "token_p": ps})
    ctrl = [p for p in plan if p["kind"] == "control"][:3]
    # PROGRESS #2 수정(실행 전): 레디스(정상 음차, 비교용)는 첫 1곳만 → 총 11 crop × 2 = 22회
    plan = [p for p in plan if p["kind"] == "suspect" and (p["word"] != "레디스" or p["k"] == 0)] + ctrl
    (RES / "E2_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    runs = 0
    for p in plan:
        start = max(0, p["t0_ms"] / 1000 - 0.4); dur = (p["t1_ms"] - p["t0_ms"]) / 1000 + 0.8
        tag = f"E2_{p['src']}_{p['kind']}_{p['word']}_{p['k']}"
        wav = RES / f"{tag}.wav"
        if not wav.exists():
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i",
                            str(CLIPS / f"{p['src']}.wav"), "-ar", "16000", "-ac", "1", str(wav)], check=True)
        for lang in ("en", "auto"):
            if runs >= 22:
                print("run cap reached"); return
            whisper(wav, RES / f"{tag}_{lang}", lang); runs += 1


if __name__ == "__main__":
    {"e1": e1, "e2": e2}[sys.argv[1]]()
