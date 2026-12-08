"""Frozen local audio comparisons; no production writes or external calls."""
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
import config
from services.stt import _segments, _timestamp

FILES = {
    'db': '/Users/yewon/Documents/실전AI/신수동.m4a',
    'ops': '/Users/yewon/Documents/실전AI/신수동 2.m4a',
}
LEXICAL = {
    'db': 'SQLite, PostgreSQL, Redis, Elasticsearch, API, p95, MVP.',
    'ops': 'GitHub Actions, GitHub, CI/CD, CPU, DB, SSO, SAML, IdP, OIDC.',
}
NATURAL = {
    'db': '데이터베이스와 검색 성능에 관한 회의입니다. 기술 용어: SQLite, PostgreSQL, Redis, Elasticsearch, API, p95, MVP.',
    'ops': '배포, 모니터링, 인증에 관한 회의입니다. 기술 용어: GitHub Actions, GitHub, CI/CD, CPU, DB, SSO, SAML, IdP, OIDC.',
}
CLIPS = [
    ('pg', 'db', 52, 93, 'PostgreSQL, SQLite.', '데이터베이스 PostgreSQL, SQLite에 관한 대화입니다.'),
    ('redis', 'db', 94, 130, 'Redis, API, p95.', '검색 성능과 캐시 Redis, API, p95에 관한 대화입니다.'),
    ('db', 'db', 180, 198.12, 'DB, API, Elasticsearch.', '데이터베이스 DB, 검색 Elasticsearch, API 인증에 관한 대화입니다.'),
    ('gha1', 'ops', 5, 44, 'GitHub Actions, CI/CD.', '배포 자동화 GitHub Actions, CI/CD에 관한 대화입니다.'),
    ('gha2', 'ops', 49, 76, 'GitHub Actions.', '프로덕션 배포와 GitHub Actions에 관한 대화입니다.'),
    ('ending', 'ops', 215, 225.69, '백업, 보관 기간.', '백업 보관 기간에 관한 대화입니다.'),
]


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1024*1024), b''): h.update(b)
    return h.hexdigest()


def snapshot():
    with sqlite3.connect(f'file:{ROOT / "backend/decision_debt.db"}?mode=ro', uri=True) as con:
        con.execute('BEGIN')
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        tables = {}
        for name in names:
            rows = con.execute('SELECT * FROM "' + name.replace('"', '""') + '" ORDER BY rowid').fetchall()
            tables[name] = {'rows': len(rows), 'sha256': hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()}
        return {'schema': con.execute('pragma user_version').fetchone()[0], 'tables': tables}


def tracked_hashes():
    paths = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    return {p: sha(ROOT/p) for p in paths if (ROOT/p).is_file()}


def main():
    path = HERE / 'audio_manifest.json'
    if path.exists(): raise SystemExit('Refusing to repeat: manifest exists')
    m = {'date_kst': '2026-12-05', 'status': 'running', 'plan_sha256': sha(HERE/'PLAN.md'),
         'script_sha256': sha(__file__), 'model_sha256': sha(config.WHISPER_MODEL_PATH),
         'db_before': snapshot(), 'tracked_before': tracked_hashes(), 'runs': [], 'inputs': {}}
    dump(path, m)
    wavs = HERE / 'clips'; wavs.mkdir(exist_ok=False)
    try:
        for key, original in FILES.items():
            out = wavs / f'full_{key}.wav'
            subprocess.run([config.FFMPEG, '-nostdin', '-v', 'error', '-i', original, '-ar', '16000', '-ac', '1', '-c:a', 'pcm_s16le', str(out)], check=True, capture_output=True)
            m['inputs'][key] = {'original': original, 'sha256': sha(original), 'wav_sha256': sha(out)}
        jobs = []
        for key in FILES:
            jobs += [(f'full_{key}', 'A_carry_lexical', wavs/f'full_{key}.wav', ['--prompt', LEXICAL[key], '--carry-initial-prompt']),
                     (f'full_{key}', 'B_carry_natural', wavs/f'full_{key}.wav', ['--prompt', NATURAL[key], '--carry-initial-prompt'])]
        for name, key, start, end, lex, natural in CLIPS:
            out = wavs / f'{name}.wav'
            subprocess.run([config.FFMPEG, '-nostdin', '-v', 'error', '-ss', str(start), '-i', str(wavs/f'full_{key}.wav'), '-t', str(end-start), '-c:a', 'pcm_s16le', str(out)], capture_output=True, check=True)
            m['inputs'][f'clip_{name}'] = {'source': key, 'start': start, 'end': end, 'sha256': sha(out)}
            jobs += [(name, 'C_no_hint', out, []), (name, 'D_lexical', out, ['--prompt', lex]),
                     (name, 'E_natural', out, ['--prompt', natural])]
        for name, method, wav, extra in jobs:
            folder = HERE/'audio_results'/name; folder.mkdir(parents=True, exist_ok=True)
            base = folder/method
            cmd = [config.WHISPER_CLI, '-m', str(config.WHISPER_MODEL_PATH), '-f', str(wav), '-l', config.WHISPER_LANGUAGE, '-oj', '-of', str(base), '-np'] + extra
            run = {'input': name, 'method': method, 'command': cmd, 'status': 'started'}
            m['runs'].append(run); dump(path, m)
            print(f'START {name} {method}', flush=True)
            started = time.monotonic()
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=config.STT_TIMEOUT_SECONDS)
            run.update(seconds=round(time.monotonic()-started, 3), returncode=p.returncode)
            base.with_suffix('.stdout.log').write_text(p.stdout); base.with_suffix('.stderr.log').write_text(p.stderr)
            if p.returncode or not base.with_suffix('.json').exists():
                run['status'] = 'failed'; raise RuntimeError(f'{name}/{method}: failed, logs preserved')
            segments = _segments(json.loads(base.with_suffix('.json').read_text()))
            base.with_suffix('.txt').write_text('\n'.join(f"[{_timestamp(s['start_ms'])}] {s['text']}" for s in segments)+'\n')
            run.update(status='complete', segment_count=len(segments)); dump(path, m)
            print(f'DONE {name} {method} {run["seconds"]}s', flush=True)
        m['status'] = 'complete'
    except Exception as e:
        m.update(status='failed', error=str(e)); raise
    finally:
        m['db_after'] = snapshot(); m['tracked_after'] = tracked_hashes(); dump(path, m)


if __name__ == '__main__': main()
