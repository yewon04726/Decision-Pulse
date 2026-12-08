"""Text-only observations; never call these audio-grounded accuracy scores."""
import difflib
import json
import re
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
TERMS = ['SQLite', 'PostgreSQL', 'Redis', 'Elasticsearch', 'GitHub Actions', 'GitHub Action',
         'GitHub', 'CI/CD', 'SSO', 'SAML', 'IdP', 'OIDC',
         '프로그레스 SQL', '기터브 액션', '기터브', '레디스', '일라스틱 서치']


def plain(text):
    return re.sub(r'\s+', ' ', re.sub(r'\[\d\d:\d\d:\d\d\]', '', text)).strip()


def main():
    manifest = json.loads((HERE / 'manifest.json').read_text())
    assert manifest['status'] == 'complete', 'Do not analyze incomplete run.'
    result = {'metric_note': 'Occurrences in output, not accuracy or recovery; aliases are not inherently errors.',
              'db_unchanged': manifest['db_before'] == manifest['db_after'], 'files': {}}
    for folder in sorted((HERE / 'results').iterdir()):
        c0, c1 = [(folder / f'{c}.txt').read_text() for c in ('C0', 'C1')]
        def counts(text):
            return {term: len(re.findall(r'(?<![A-Za-z0-9])' + re.escape(term) + r'(?![A-Za-z0-9])', text, re.I)) for term in TERMS}
        entry = {'C0_counts': counts(c0), 'C1_counts': counts(c1)}
        historical = folder / 'historical_db.txt'
        if historical.exists():
            entry['C0_equals_historical_stripped'] = c0.strip() == historical.read_text().strip()
            entry['C0_equals_historical_ignoring_time_whitespace'] = plain(c0) == plain(historical.read_text())
            saved = json.loads((folder / 'historical_db.json').read_text())
            with sqlite3.connect(f'file:{HERE.parents[2] / "backend/decision_debt.db"}?mode=ro', uri=True) as con:
                current = con.execute('SELECT s.content,a.segments_json FROM sources s JOIN source_audio a ON s.id=a.source_id WHERE s.id=?', (saved['id'],)).fetchone()
            entry['stored_transcript_and_segments_unchanged'] = current == (saved['content'], saved['segments_json'])
        entry['C0_plain_chars'] = len(plain(c0))
        entry['C1_plain_chars'] = len(plain(c1))
        result['files'][folder.name] = entry
        (folder / 'C0_vs_C1.diff').write_text(''.join(difflib.unified_diff(c0.splitlines(True), c1.splitlines(True), fromfile='C0', tofile='C1')))
    (HERE / 'comparison.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
