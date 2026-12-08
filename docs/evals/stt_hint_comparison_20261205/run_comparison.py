"""Local one-shot diagnostic. No production mutations, API calls, or secret output."""
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
import config
from services.stt import _segments, _timestamp


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def db_snapshot():
    with sqlite3.connect(f'file:{ROOT / "backend/decision_debt.db"}?mode=ro', uri=True) as con:
        dump = '\n'.join(con.iterdump())
        return {'logical_sha256': hashlib.sha256(dump.encode()).hexdigest(),
                'schema_version': con.execute('pragma user_version').fetchone()[0]}


def main():
    manifest_path = HERE / 'manifest.json'
    if manifest_path.exists():
        old = json.loads(manifest_path.read_text())
        if (sys.argv[1:] != ['--resume-initialization-failure'] or old['status'] != 'failed'
            or len(old['runs']) != 1 or old['runs'][0].get('returncode') != -6
            or list((HERE / 'results').glob('*/C[01].json'))):
            raise SystemExit('Existing manifest: refusing repeat execution.')
        archive = HERE / 'failed_sandbox_initialization'
        archive.mkdir(exist_ok=False)
        shutil.move(str(manifest_path), str(archive / 'manifest.json'))
        shutil.move(str(HERE / 'results'), str(archive / 'results'))
    items = [
        ('personal_db', '/Users/yewon/Documents/실전AI/신수동.m4a', 'src-2af7c9f2',
         'SQLite, PostgreSQL, Redis, Elasticsearch, API, p95, MVP.'),
        ('personal_ops', '/Users/yewon/Documents/실전AI/신수동 2.m4a', 'src-2b4e3063',
         'GitHub Actions, GitHub, CI/CD, CPU, DB, SSO, SAML, IdP, OIDC.'),
        ('hub_merged', '/Users/yewon/Downloads/010.회의_음성_데이터/01.데이터/2.Validation/원천데이터_0908_add/D26/G02/S000007/S000007_full.wav',
         'src-2aa36415', 'SQLite, PostgreSQL, Redis, Elasticsearch, GitHub Actions, CI/CD, SSO, SAML, IdP, OIDC.'),
        ('silence', None, None, 'SQLite, PostgreSQL, Redis, Elasticsearch, GitHub Actions, CI/CD, SSO, SAML, IdP, OIDC.'),
    ]
    manifest = {'status': 'running', 'date_kst': '2026-12-05', 'db_before': db_snapshot(),
                'plan_sha256': digest(HERE / 'PLAN.md'), 'script_sha256': digest(Path(__file__)),
                'model': str(config.WHISPER_MODEL_PATH), 'model_sha256': digest(config.WHISPER_MODEL_PATH),
                'version': subprocess.run([config.WHISPER_CLI, '--version'], capture_output=True, text=True).stdout.strip(),
                'runs': []}
    write_json(manifest_path, manifest)
    try:
        for key, original, source_id, prompt in items:
            folder = HERE / 'results' / key
            folder.mkdir(parents=True, exist_ok=False)
            if source_id:
                with sqlite3.connect(f'file:{ROOT / "backend/decision_debt.db"}?mode=ro', uri=True) as con:
                    con.row_factory = sqlite3.Row
                    row = dict(con.execute('SELECT s.id,s.title,s.content,a.original_filename,a.segments_json,a.transcription_model,a.duration_seconds FROM sources s JOIN source_audio a ON s.id=a.source_id WHERE s.id=?', (source_id,)).fetchone())
                write_json(folder / 'historical_db.json', row)
                (folder / 'historical_db.txt').write_text(row['content'])
            with tempfile.TemporaryDirectory(prefix='dd-stt-eval-') as tmp:
                wav = Path(tmp) / 'input.wav'
                if original:
                    subprocess.run([config.FFMPEG, '-nostdin', '-v', 'error', '-i', original,
                                    '-ar', '16000', '-ac', '1', '-c:a', 'pcm_s16le', str(wav)], check=True, capture_output=True)
                else:
                    with wave.open(str(wav), 'wb') as f:
                        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000)
                        f.writeframes(b'\0' * 16000 * 2 * 10)
                duration = float(subprocess.run([config.FFPROBE, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(wav)], capture_output=True, text=True, check=True).stdout.strip())
                input_meta = {'original': original, 'original_sha256': digest(Path(original)) if original else None,
                              'converted_wav_sha256': digest(wav), 'duration_seconds': duration}
                write_json(folder / 'input.json', input_meta)
                for condition in ('C0', 'C1'):
                    base = folder / condition
                    cmd = [config.WHISPER_CLI, '-m', str(config.WHISPER_MODEL_PATH), '-f', str(wav),
                           '-l', config.WHISPER_LANGUAGE, '-oj', '-of', str(base), '-np']
                    if condition == 'C1':
                        cmd += ['--prompt', prompt]
                    run = {'file': key, 'condition': condition, 'command': cmd, 'status': 'started'}
                    manifest['runs'].append(run)
                    write_json(manifest_path, manifest)
                    print(f'START {key} {condition}', flush=True)
                    start = time.monotonic()
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=config.STT_TIMEOUT_SECONDS)
                    run.update(seconds=round(time.monotonic()-start, 3), returncode=proc.returncode)
                    base.with_suffix('.stdout.log').write_text(proc.stdout)
                    base.with_suffix('.stderr.log').write_text(proc.stderr)
                    if proc.returncode != 0 or not base.with_suffix('.json').exists():
                        run['status'] = 'failed'
                        raise RuntimeError(f'{key}/{condition} failed; inspect saved logs')
                    segments = _segments(json.loads(base.with_suffix('.json').read_text()))
                    transcript = '\n'.join(f"[{_timestamp(s['start_ms'])}] {s['text']}" for s in segments)
                    base.with_suffix('.txt').write_text(transcript + '\n')
                    run.update(status='complete', segments=len(segments), rtf=round(run['seconds']/duration, 4))
                    write_json(manifest_path, manifest)
                    print(f'DONE {key} {condition}: {run["seconds"]} sec, {len(segments)} segments', flush=True)
        manifest['status'] = 'complete'
    except Exception as exc:
        manifest['status'] = 'failed'
        manifest['error'] = str(exc)
        raise
    finally:
        manifest['db_after'] = db_snapshot()
        write_json(manifest_path, manifest)


if __name__ == '__main__':
    main()
