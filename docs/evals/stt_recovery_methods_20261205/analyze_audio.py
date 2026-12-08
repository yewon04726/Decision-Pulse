import difflib
import json
import re
from pathlib import Path

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'stt_hint_comparison_20261205'/'results'
TERMS=['PostgreSQL','프로그레스 SQL','프로그레스SQL','프로그레스큐엘','ProgressQL','프로스그레스 SQL',
       'Redis','레디스','검색 에디셋','Elasticsearch','엘라스틱 설치','일라스틱 서치','GitHub Action','GitHub Actions',
       '기터브 액션','DB','TV','800mm초','800 밀리초','800mS','감사합니다']


def plain(s): return re.sub(r'\s+',' ',re.sub(r'\[\d\d:\d\d:\d\d\]','',s)).strip()


def main():
    manifest=json.loads((HERE/'audio_manifest.json').read_text())
    assert manifest['status']=='complete' and len(manifest['runs'])==22
    summary={'note':'String observations, not audio accuracy. Runs are fixed once each.', 'runs':[],
             'db_table_changes':[k for k,v in manifest['db_before']['tables'].items() if v!=manifest['db_after']['tables'].get(k)],
             'tracked_files_unchanged':manifest['tracked_before']==manifest['tracked_after'],
             'schema_unchanged':manifest['db_before']['schema']==manifest['db_after']['schema']}
    for run in manifest['runs']:
        path=HERE/'audio_results'/run['input']/(run['method']+'.txt')
        s=path.read_text()
        counts={t:len(re.findall(r'(?<![A-Za-z0-9])'+re.escape(t)+r'(?![A-Za-z0-9])',s,re.I)) for t in TERMS}
        row={'input':run['input'],'method':run['method'],'seconds':run['seconds'],'counts':counts}
        if run['input'].startswith('full_'):
            old=OLD/('personal_db' if run['input']=='full_db' else 'personal_ops')/'C0.txt'
            raw=old.read_text()
            (path.with_suffix('.diff')).write_text(''.join(difflib.unified_diff(raw.splitlines(True),s.splitlines(True),fromfile='original_C0',tofile=run['method'])))
            row['text_similarity_to_C0_not_accuracy']=round(difflib.SequenceMatcher(None,plain(raw),plain(s),autojunk=False).ratio(),4)
        summary['runs'].append(row)
    (HERE/'audio_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    print('DB changed tables:',summary['db_table_changes'],'tracked unchanged:',summary['tracked_files_unchanged'])
    for r in summary['runs']:
        print(r['input'],r['method'],{k:v for k,v in r['counts'].items() if v})


if __name__=='__main__': main()
