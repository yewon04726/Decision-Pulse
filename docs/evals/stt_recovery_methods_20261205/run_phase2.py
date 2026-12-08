import json
import subprocess
import time
from pathlib import Path
from run_audio import HERE, config, sha, dump, snapshot, tracked_hashes, _segments, _timestamp


def main():
    out=HERE/'phase2_manifest.json'
    if out.exists(): raise SystemExit('Refusing repeat execution')
    m={'status':'running','plan_sha256':sha(HERE/'PHASE2_PLAN.md'),'script_sha256':sha(__file__),
       'db_before':snapshot(),'tracked_before':tracked_hashes(),'runs':[]}
    dump(out,m)
    folder=HERE/'phase2'; folder.mkdir(exist_ok=False)
    try:
        wide=folder/'pg_wide.wav'
        subprocess.run([config.FFMPEG,'-nostdin','-v','error','-i',str(HERE/'clips/full_db.wav'),'-t','94','-c:a','pcm_s16le',str(wide)],check=True,capture_output=True)
        jobs=[('pg','F_wide',wide,[])]
        for key in ['pg','gha1']:
            original=HERE/'clips'/f'{key}.wav'
            jobs.append((key,'G_beam8',original,['-bs','8','-bo','8','-nf','-tp','0']))
            for name,filter in [('H_loudnorm','loudnorm=I=-16:TP=-1.5:LRA=11'),('I_slow','atempo=0.9')]:
                wav=folder/f'{key}_{name}.wav'
                subprocess.run([config.FFMPEG,'-nostdin','-v','error','-i',str(original),'-af',filter,'-ar','16000','-ac','1','-c:a','pcm_s16le',str(wav)],check=True,capture_output=True)
                jobs.append((key,name,wav,[]))
        for key,method,wav,extra in jobs:
            base=folder/f'{key}_{method}'
            cmd=[config.WHISPER_CLI,'-m',str(config.WHISPER_MODEL_PATH),'-f',str(wav),'-l',config.WHISPER_LANGUAGE,'-oj','-of',str(base),'-np']+extra
            r={'input':key,'method':method,'wav_sha256':sha(wav),'command':cmd,'status':'started'}
            m['runs'].append(r);dump(out,m);print(f'START {key} {method}',flush=True)
            start=time.monotonic();p=subprocess.run(cmd,capture_output=True,text=True,timeout=config.STT_TIMEOUT_SECONDS)
            r.update(seconds=round(time.monotonic()-start,3),returncode=p.returncode)
            base.with_suffix('.stdout.log').write_text(p.stdout);base.with_suffix('.stderr.log').write_text(p.stderr)
            if p.returncode or not base.with_suffix('.json').exists():
                r['status']='failed';raise RuntimeError(f'{key}/{method} failed')
            segs=_segments(json.loads(base.with_suffix('.json').read_text()))
            base.with_suffix('.txt').write_text('\n'.join(f"[{_timestamp(s['start_ms'])}] {s['text']}" for s in segs)+'\n')
            r['status']='complete';dump(out,m);print(f'DONE {key} {method}',flush=True)
        m['status']='complete'
    except Exception as exc:
        m.update(status='failed',error=str(exc));raise
    finally:
        m.update(db_after=snapshot(),tracked_after=tracked_hashes());dump(out,m)


if __name__=='__main__':main()
