"""Post-hoc integration demo, NOT an independent performance evaluation.

Only a matching local no-hint audio segment can support an unresolved registered
alias; it never supplies surrounding generated text. Every suggestion stays unapproved.
"""
import hashlib
import json
from pathlib import Path
from resolver_experiment import OLD, exact, preview, norm

HERE=Path(__file__).resolve().parent


def main():
    out=HERE/'hybrid_result.json'
    if out.exists(): raise SystemExit('Refusing overwrite')
    text=(OLD/'personal_ops'/'C0.txt').read_text()
    obj=json.loads((HERE/'personal_ops_annotations.json').read_text())
    originals=json.loads((OLD/'personal_ops'/'C0.json').read_text())['transcription']
    # Only original C0 segments containing the surface are aligned; local segment
    # times are shifted by the saved crop start. No hinted output is used as truth.
    additions=[]
    for ann in obj['annotations']:
        if ann['canonical_candidate'] is not None: continue
        candidates=exact(ann['surface'],['GitHub Actions','GitHub'])
        if len(candidates)!=1: continue
        candidate=candidates[0]
        # Surface text offset locates the original line, including repeated mentions.
        line_start=text.rfind('\n',0,ann['start'])+1
        line_end=text.find('\n',ann['end'])
        line=text[line_start:line_end if line_end>=0 else len(text)]
        stamp=line[1:9]
        h,m,s=map(int,stamp.split(':')); start_ms=(h*3600+m*60+s)*1000
        original=next((seg for seg in originals if seg['offsets']['from']//1000==start_ms//1000 and ann['surface'] in seg['text']),None)
        if original is None: continue
        for clip,offset in [('gha1',5),('gha2',49)]:
            local=json.loads((HERE/'audio_results'/clip/'C_no_hint.json').read_text())['transcription']
            for seg in local:
                lo=seg['offsets']['from']+offset*1000; hi=seg['offsets']['to']+offset*1000
                if max(lo,original['offsets']['from'])>=min(hi,original['offsets']['to']): continue
                # Accept exact canonical or registered normal alias spelling only;
                # no fuzzy match, no corrupt alias supporting itself.
                from resolver_experiment import ALIASES
                variants=[candidate]+ALIASES[candidate]['normal']
                if not any(norm(v) in norm(seg['text']) for v in variants): continue
                ann.update(canonical_candidate=candidate,reason='registered_alias_supported_by_overlapping_no_hint_retranscription;review_required',status='review_required')
                ann['audio_support']={'clip':clip,'method':'C_no_hint','text':seg['text'],'original_start_ms':lo,'original_end_ms':hi}
                additions.append({'surface':ann['surface'],'start':ann['start'],'canonical':candidate,'support':ann['audio_support']})
                break
            if ann['canonical_candidate']: break
    rendered=preview(text,obj['annotations'])
    (HERE/'personal_ops_hybrid_preview_UNAPPROVED.txt').write_text(rendered)
    (HERE/'personal_ops_hybrid_annotations.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
    # Restore canonical replacements by walking saved output spans. Proves other
    # text is unchanged, independently of how edit diff algorithms align strings.
    pos=0;last=0
    for a in obj['annotations']:
        untouched=text[last:a['start']]
        assert rendered[pos:pos+len(untouched)]==untouched
        pos+=len(untouched)
        inserted=a['canonical_candidate'] or a['surface']
        assert rendered[pos:pos+len(inserted)]==inserted
        pos+=len(inserted);last=a['end']
        assert a['approved'] is False
    assert rendered[pos:]==text[last:]
    assert hashlib.sha256(text.encode()).hexdigest()==obj['raw_sha256']
    result={'note':'Post-hoc prototype with reviewed experiment outputs, not holdout evaluation; same-model agreement not truth.',
            'additional_supported_mentions':additions,'still_unresolved':[a for a in obj['annotations'] if a['canonical_candidate'] is None],
            'untouched_text_preserved':True,'all_unapproved':True}
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
