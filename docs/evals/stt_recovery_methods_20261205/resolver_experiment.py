"""Experimental mention annotations; never replaces stored evidence or approves mappings."""
import difflib
import hashlib
import json
import re
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'stt_hint_comparison_20261205' / 'results'
# Alias registration is explicit prior knowledge, NOT learned phonetic recovery.
ALIASES = {
    'PostgreSQL': {'normal': ['포스트그레스큐엘', '포스트그레SQL'], 'corrupt': ['프로그레스 SQL']},
    'SQLite': {'normal': ['에스큐엘라이트'], 'corrupt': []},
    'Redis': {'normal': ['레디스'], 'corrupt': []},
    'Elasticsearch': {'normal': ['엘라스틱서치', '일라스틱 서치'], 'corrupt': []},
    'GitHub Actions': {'normal': ['깃허브 액션', '깃헙 액션', 'GitHub Action'], 'corrupt': ['기터브 액션']},
    'GitHub': {'normal': ['깃허브', '깃헙'], 'corrupt': ['기터브']},
    'SAML': {'normal': ['샘엘'], 'corrupt': []},
    'IdP': {'normal': ['아이디피'], 'corrupt': []},
    'SSO': {'normal': ['에스에스오'], 'corrupt': []},
    'CI/CD': {'normal': ['CICD'], 'corrupt': []},
    'DB': {'normal': ['디비'], 'corrupt': []},
}


def norm(s): return re.sub(r'[^a-z0-9가-힣]', '', s.lower())


def jamo(s):
    result = ''
    for ch in norm(s):
        n = ord(ch)-0xAC00
        if 0 <= n < 11172:
            result += chr(0x1100+n//588)+chr(0x1161+(n%588)//28)
            if n%28: result += chr(0x11A7+n%28)
        else: result += ch
    return result


def alternatives(canonical):
    v=ALIASES[canonical]
    return [canonical]+v['normal']+v['corrupt']


def exact(surface, scope):
    return [c for c in scope if c in ALIASES and any(norm(surface)==norm(a) for a in alternatives(c))]


def propose(surface, context, scope, method):
    matches = exact(surface, scope)
    if method == 'T1_exact':
        return (matches[0], 'registered_alias') if len(matches)==1 else (None, 'no_unique_alias')
    if method == 'T2_fuzzy':
        ranked = sorted([(max(difflib.SequenceMatcher(None, jamo(surface), jamo(a)).ratio() for a in alternatives(c)), c)
                         for c in scope if c in ALIASES], reverse=True)
        if not ranked: return None, 'empty_scope'
        margin = ranked[0][0]-(ranked[1][0] if len(ranked)>1 else 0)
        if ranked[0][0]>=0.80 and margin>=0.12:
            return ranked[0][1], f'similarity={ranked[0][0]:.4f},margin={margin:.4f};not_probability'
        return None, 'low_similarity_or_margin'
    if len(matches)!=1: return None, 'no_unique_exact_alias'
    candidate = matches[0]
    # Conservative conflict detection; intentionally incomplete, evaluated as a heuristic.
    if re.search(r'아니라|다른 제품|별개|사람 이름|성함|소설 제목', context):
        return None, 'context_conflict_review'
    if any(norm(surface)==norm(a) for a in ALIASES[candidate]['corrupt']):
        anchor = re.search(r'(?<![A-Za-z0-9])'+re.escape(candidate)+r'(?![A-Za-z0-9])', context, re.I)
        if not anchor: return None, 'corrupt_alias_without_canonical_anchor'
        return candidate, 'registered_corrupt_alias_plus_same_document_anchor;review_required'
    return candidate, 'canonical_or_registered_normal_alias;review_required'


# Gold refers to a synthetic intended mapping/abstention, not audio transcription gold.
CASES = [
    ('pg_anchor','프로그레스 SQL','PostgreSQL을 검토했다. 프로그레스 SQL로 옮기지 않는다.',['PostgreSQL','SQLite'],'PostgreSQL'),
    ('pg_no_anchor','프로그레스 SQL','프로그레스 SQL로 옮기지 않는다.',['PostgreSQL','SQLite'],None),
    ('progress_other','프로그레스 SQL','PostgreSQL이 아니라 다른 제품 프로그레스 SQL이다.',['PostgreSQL'],None),
    ('pg_normal','포스트그레스큐엘','포스트그레스큐엘을 검토한다.',['PostgreSQL'],'PostgreSQL'),
    ('sqlite','에스큐엘라이트','에스큐엘라이트를 유지한다.',['SQLite'],'SQLite'),
    ('redis','레디스','레디스는 도입하지 않는다.',['Redis'],'Redis'),
    ('redis_wrong_scope','레디스','레디스라는 표현이다.',['SQLite'],None),
    ('redis_person','레디스','레디스는 사람 이름이다.',['Redis'],None),
    ('redis_boundary','레디스커버','프로젝트 레디스커버를 시작한다.',['Redis'],None),
    ('gha_normal','깃허브 액션','깃허브 액션을 도입한다.',['GitHub Actions','GitHub'],'GitHub Actions'),
    ('gha_corrupt_anchor','기터브 액션','GitHub Actions를 검토했다. 기터브 액션은 보류한다.',['GitHub Actions','GitHub'],'GitHub Actions'),
    ('gha_corrupt_unknown','기터브 액션','기터브 액션은 보류한다.',['GitHub Actions','GitHub'],None),
    ('gha_unseen','깃허브 액숀','배포에 깃허브 액숀을 쓴다.',['GitHub Actions','GitHub'],'GitHub Actions'),
    ('github','깃허브','깃허브 로그인을 쓴다.',['GitHub','GitHub Actions'],'GitHub'),
    ('saml','샘엘','인증에 샘엘을 쓴다.',['SAML','SSO'],'SAML'),
    ('saml_name','샘엘','샘엘은 사람 이름이다.',['SAML'],None),
    ('idp','아이디피','사내 아이디피 연동이다.',['IdP'],'IdP'),
    ('sso','에스에스오','에스에스오 계약이다.',['SSO'],'SSO'),
    ('cicd','CICD','CICD를 구성한다.',['CI/CD'],'CI/CD'),
    ('db','디비','디비 쪽은 마무리한다.',['DB'],'DB'),
    ('db2_other','DB2','DB2를 사용한다.',['DB'],None),
    ('tv','TV','TV를 본다.',['DB'],None),
    ('query_wrong','검색 에디셋','검색 에디셋부터 붙인다.',['Redis'],None),
    ('pg_typo','포스트그레스큐앨','포스트그레스큐앨 데이터베이스다.',['PostgreSQL','SQLite'],'PostgreSQL'),
    ('none_scope','기터브','기터브 표현이다.',[],None),
    ('elastic','일라스틱 서치','일라스틱 서치는 미결정이다.',['Elasticsearch'],'Elasticsearch'),
]


def mentions(text):
    surfaces = sorted(set(a for c in ALIASES for a in alternatives(c)), key=len, reverse=True)
    # Exact registered surfaces only. Korean suffix must be a grammatical particle,
    # not arbitrary word continuation (e.g., 레디스커버).
    suffix = r'(?=$|[\s.,!?·/):]|(?:으로|로|부터|처럼|하고|이나|이랑|에는|에서|은|는|이|가|을|를|의|와|과|도|에|만)(?=$|[\s.,!?·/):]))'
    pattern = re.compile(r'(?<![A-Za-z0-9가-힣])(?:'+'|'.join(map(re.escape,surfaces))+')'+suffix,re.I)
    return [(m.start(),m.end(),m.group()) for m in pattern.finditer(text)]


def annotate(text, scope):
    annotations=[]
    for start,end,surface in mentions(text):
        c, reason=propose(surface,text,scope,'T3_guarded')
        annotations.append({'start':start,'end':end,'surface':surface,'canonical_candidate':c,
                            'reason':reason,'approved':False,'status':'review_required' if c else 'unresolved'})
    return {'raw_sha256':hashlib.sha256(text.encode()).hexdigest(),'annotations':annotations}


def preview(text, annotations):
    result=[]; last=0
    for a in annotations:
        assert text[a['start']:a['end']]==a['surface']
        assert a['start']>=last
        result += [text[last:a['start']], a['canonical_candidate'] or a['surface']]
        last=a['end']
    return ''.join(result)+text[last:]


def main():
    out=HERE/'resolver_results.json'
    if out.exists(): raise SystemExit('Refusing overwrite')
    (HERE/'resolver_cases.json').write_text(json.dumps(CASES,ensure_ascii=False,indent=2)+'\n')
    result={'note':'Synthetic rule fixtures, not blind or audio accuracy. All real annotations unapproved.',
            'script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'methods':{},'actual':{}}
    for method in ['T1_exact','T2_fuzzy','T3_guarded']:
        rows=[]
        for id,surface,context,scope,gold in CASES:
            pred,reason=propose(surface,context,scope,method)
            rows.append({'id':id,'gold':gold,'prediction':pred,'reason':reason,'correct':gold==pred})
        result['methods'][method]={'cases':rows,'correct':sum(r['correct'] for r in rows),
                                  'wrong_mapping':sum(r['prediction'] is not None and not r['correct'] for r in rows),
                                  'missed_mapping':sum(r['prediction'] is None and r['gold'] is not None for r in rows)}
    for key in ['personal_db','personal_ops','hub_merged']:
        text=(OLD/key/'C0.txt').read_text()
        scope=['PostgreSQL','SQLite','Redis','Elasticsearch','DB'] if key=='personal_db' else list(ALIASES)
        ann=annotate(text,scope)
        (HERE/f'{key}_annotations.json').write_text(json.dumps(ann,ensure_ascii=False,indent=2)+'\n')
        p=preview(text,ann['annotations'])
        (HERE/f'{key}_preview_UNAPPROVED.txt').write_text(p)
        # Mechanical check: untouched spans and named protected expressions must remain.
        original_digits=re.findall(r'\d+(?:[.,]\d+)*',text)
        assert original_digits==re.findall(r'\d+(?:[.,]\d+)*',p)
        protected=['않','넘으면','초과','이상','미만','연속','지속','또는','거나','하지','1000','1,000','800','3일','5회','30분']
        assert all(text.count(t)==p.count(t) for t in protected)
        assert ann['raw_sha256']==hashlib.sha256((OLD/key/'C0.txt').read_bytes()).hexdigest()
        result['actual'][key]={'mentions':len(ann['annotations']),
                              'suggested_changes':sum(a['canonical_candidate'] is not None and a['canonical_candidate']!=a['surface'] for a in ann['annotations']),
                              'unresolved':sum(a['canonical_candidate'] is None for a in ann['annotations']),
                              'approved':0,'numbers_and_protected_expressions_preserved':True,
                              'registered_spans_only':True}
    # Exact digital-silence detection only: never apply an uncalibrated volume threshold.
    result['zero_pcm_gate']={'digital_zero_10s_blocked':not any(b'\0'*320000),
                             'single_nonzero_sample_allowed':any(b'\0'*319998+b'\1\0'),
                             'real_audio':{}}
    for f in sorted((HERE/'clips').glob('*.wav')):
        with wave.open(str(f),'rb') as w: data=w.readframes(w.getnframes())
        result['zero_pcm_gate']['real_audio'][f.name]={'would_skip_as_zero':not any(data)}
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:{x:y for x,y in v.items() if x!='cases'} for k,v in result['methods'].items()},ensure_ascii=False))
    print(json.dumps(result['actual'],ensure_ascii=False))


if __name__=='__main__': main()
