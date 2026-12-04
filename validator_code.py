#!/usr/bin/env python3
"""UATV V3 deterministic checks. Standard library, Python 3. No network."""
import argparse, hashlib, json, re, sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

CYR = re.compile(r'[\u0400-\u052f\u2de0-\u2dff\ua640-\ua69f\u1c80-\u1c8f]')
URL = re.compile(r'https?://[^\s<>]+')
TC = re.compile(r'(?<!\d)(?:\d{1,2}:)?\d{1,2}:\d{2}(?!\d)')
# Diagnostic subset only; no assertion of complete simplified-character detection.
SIMP = set('泽乌国军击飞弹无机发区战领罗苏亚东门车体统术际闻网电')
BAD = {'澤連斯基': '澤倫斯基', '弗拉迪米爾·澤倫斯基': '沃洛迪米爾·澤倫斯基', '瑟比加': '西比哈', '俄佔領軍': '俄占領軍', '扎波羅熱': '札波羅熱'}

def glossary_rows(text):
    result = {}
    for line in text.splitlines():
        if line.startswith('|'):
            cells = [x.strip() for x in line.strip('|').split('|')]
            if len(cells) >= 2 and cells[0] != 'Українською' and not cells[0].startswith('---'):
                result[cells[0]] = cells[1]
    return result

def fields_of(draft):
    def flatten(x, prefix):
        if isinstance(x, str): yield prefix, x
        elif isinstance(x, list):
            for i, item in enumerate(x): yield from flatten(item, f'{prefix}[{i}]')
        elif isinstance(x, dict):
            for k, item in x.items(): yield from flatten(item, f'{prefix}.{k}' if prefix else k)
    return dict(flatten(draft, ''))

def validate(p, glossary):
    issues = {f'C{i:02}': [] for i in range(1, 8)}
    def add(cid, msg, status='FAIL'):
        issues[cid].append({'status': status, 'evidence': msg})
    if not isinstance(p, dict): raise ValueError('Package must be a JSON object')
    for k in ('job_id','revision','rules_version','glossary_version','original','format','draft','terms','number_map','timecodes','sources'):
        if k not in p or p[k] is None: add('C01', f'Missing {k}', 'BLOCKED')
    if p.get('rules_version') != '1.0' or p.get('glossary_version') != 'library-2026-12-02':
        add('C01', 'Unexpected version; update validator configuration or load matching files', 'BLOCKED')
    if not isinstance(p.get('original'), str) or not p.get('original','').strip(): add('C01', 'Original missing/empty', 'BLOCKED')
    draft = p.get('draft') or {}
    fields = fields_of(draft)
    if not any(s.strip() for s in fields.values()): add('C01', 'No public text', 'BLOCKED')
    rows = glossary_rows(glossary)
    if not rows or rows.get('Сибіга') != '西比哈': add('C01', 'Glossary absent or wrong version', 'BLOCKED')
    raw = p.get('original') or ''
    for field, val in fields.items():
        txt = URL.sub('', val)
        if CYR.search(txt): add('C02', f'{field}: Cyrillic {CYR.search(txt).group()}')
        if re.search(r'FREE(?:Д|D)OM', txt, re.I): add('C02', f'{field}: forbidden media label')
        if '拜芭·布拉泽' in txt:
            add('C03', f'{field}: glossary conflict 泽/澤', 'HUMAN_REVIEW')
        if not (p.get('allow_simplified_seo_tags') is True and field.startswith('tags')):
            hit = sorted(set(txt) & SIMP)
            if hit: add('C03', f'{field}: diagnostic simplified characters {"".join(hit)}')
        for bad, expected in BAD.items():
            if bad in txt: add('C04', f'{field}: {bad} -> {expected}')
    # Direct checks for unambiguous common entries, independent of translator map.
    all_text = '\n'.join(fields.values())
    for pattern, expected in [(r'Сибіг[аиіуою]', '西比哈'), (r'Зеленськ\w*', '澤倫斯基'), (r'Бердянськ\w*', '別爾江斯克'), (r'Рубікон\w*', '魯比肯')]:
        if re.search(pattern, raw, re.I) and expected not in all_text:
            # In a permitted summary, omission must be assessed by V1/V2 instead.
            if p.get('format') not in ('summary','digest') and not p.get('allow_abridgment'):
                add('C04', f'Original contains {pattern}; {expected} absent')
    def items(key, cid):
        v = p.get(key)
        if not isinstance(v, list): add(cid, f'{key} must be list', 'BLOCKED'); return []
        return v
    for t in items('terms', 'C04'):
        if not isinstance(t, dict): add('C04', 'Malformed term', 'BLOCKED'); continue
        key = t.get('dictionary_key') or t.get('original')
        expected, actual, field = t.get('expected'), t.get('actual'), t.get('field')
        if not key or not expected or not actual or field not in fields:
            add('C04', f'Incomplete term/invalid field: {key}', 'BLOCKED'); continue
        if t.get('dictionary_match') is True and key not in rows:
            add('C04', f'Exact glossary key not found: {key}', 'BLOCKED')
        # Entries containing slash-separated context alternatives are reviewed by V1/V2.
        if key in rows and ' / ' not in rows[key] and rows[key] != expected:
            add('C04', f'{key}: expected {rows[key]}, supplied {expected}')
        if expected != actual or actual not in fields[field]: add('C04', f'{key}: expected form not present in {field}')
    if p.get('format') in ('youtube_title','youtube') or p.get('youtube_headline') is True:
        title = draft.get('headline')
        if not isinstance(title, str) or not title: add('C05', 'Missing YouTube title', 'BLOCKED')
        elif len(title) > 100: add('C05', f'YouTube title length {len(title)} > 100')
    for field, val in fields.items():
        if field.startswith('tags') and '、' in val: add('C05', f'{field}: Chinese separator in tags')
    if p.get('card_two_lines') is True:
        lines = draft.get('card_lines')
        if not isinstance(lines, list) or len(lines) != 2 or any(not isinstance(x,str) or not x.strip() or '\n' in x for x in lines):
            add('C05', 'Card must have exactly 2 nonempty lines')
    original_line_codes = [m.group() for line in raw.splitlines() if (m:=TC.match(line.lstrip()))]
    if original_line_codes:
        got = [m.group() for val in fields.values() for line in val.splitlines() if (m:=TC.match(line.lstrip()))]
        if got != original_line_codes: add('C06', f'Timecode sequence/line breaks: {got} != {original_line_codes}')
    for t in items('timecodes','C06'):
        if not isinstance(t,dict) or not t.get('original') or t.get('original') != t.get('translated') or t.get('field') not in fields:
            add('C06','Malformed or changed timecode mapping'); continue
        val = fields[t['field']]
        if not any(line.lstrip().startswith(t['translated']) for line in val.splitlines()): add('C06', f'Timecode not at start of line: {t["translated"]}')
    nums = items('number_map','C07')
    if re.search(r'\d', URL.sub('',raw)) and not nums and not (p.get('numeric_map_exception') is True and isinstance(p.get('numeric_map_exception_reason'),str) and p['numeric_map_exception_reason'].strip()):
        add('C07','Digits in original but numeric map empty; review models/timecodes too', 'BLOCKED')
    for n in nums:
        if not isinstance(n,dict) or n.get('field') not in fields or not n.get('original') or not n.get('translated'):
            add('C07','Incomplete numeric mapping', 'BLOCKED'); continue
        if n['original'] not in raw or n['translated'] not in fields[n['field']]: add('C07', 'Numeric mapping excerpts not present')
        try:
            a,b=Decimal(str(n['original_value'])),Decimal(str(n['translated_value']))
            if not a.is_finite() or not b.is_finite(): raise ValueError('nonfinite')
            if a!=b: add('C07', f'Numeric mismatch {a} != {b}')
        except (InvalidOperation, KeyError, ValueError): add('C07','Invalid or missing normalized numeric value','BLOCKED')
    def status(entries):
        for s in ('HUMAN_REVIEW','BLOCKED','FAIL'):
            if any(x['status']==s for x in entries): return s
        return 'PASS'
    checks=[{'id':k,'status':status(v),'evidence':v or [{'status':'PASS','evidence':'No violations detected by implemented checks'}]} for k,v in issues.items()]
    return {'role':'V3','job_id':p.get('job_id'),'revision':p.get('revision'),'rules_version':p.get('rules_version'),'glossary_version':p.get('glossary_version'),'status':status([x for v in issues.values() for x in v]),'checks':checks,'blocking_issues':[x for v in issues.values() for x in v], 'note':'Automated subset only. C08 and independent language/source validators required before release.'}

def self_test(glossary):
    from copy import deepcopy
    base={'job_id':'TEST','revision':1,'rules_version':'1.0','glossary_version':'library-2026-12-02','format':'post','original':'Сибіга повідомив про 5 людей.','draft':{'body':'西比哈表示，有5人。'},'terms':[{'original':'Сибіга','dictionary_key':'Сибіга','dictionary_match':True,'expected':'西比哈','actual':'西比哈','field':'body'}],'number_map':[{'original':'5','translated':'5','original_value':5,'translated_value':5,'unit':'people','field':'body'}],'timecodes':[],'sources':[]}
    cases=[]
    cases.append(('valid',base,'PASS',None))
    for name,body,cid in [('wrong name','瑟比加表示，有5人。','C04'),('Cyrillic','西比哈表示，有5人。 #Україна','C02'),('simplified','西比哈表示，有5人。 乌','C03'),('FREE media','西比哈表示，有5人。 FREEDOM','C02')]:
        p=deepcopy(base);p['draft']['body']=body;cases.append((name,p,'FAIL',cid))
    p=deepcopy(base);p['draft']['body']='西比哈表示，有6人。';p['number_map'][0].update(translated='6',translated_value=6);cases.append(('changed number',p,'FAIL','C07'))
    p=deepcopy(base);p['format']='youtube_title';p['draft']['headline']='烏'*101;cases.append(('long title',p,'FAIL','C05'))
    p=deepcopy(base);p['card_two_lines']=True;p['draft']['card_lines']=['只有一行'];cases.append(('card lines',p,'FAIL','C05'))
    p=deepcopy(base);p['original']='00:00 Сибіга\n01:00 Сибіга';p['draft']['body']='00:00 西比哈 01:00 西比哈';p['number_map']=[];cases.append(('timecodes collapsed',p,'BLOCKED','C06'))
    p=deepcopy(base);p['number_map']=[];cases.append(('missing number map',p,'BLOCKED','C07'))
    p=deepcopy(base);p['draft']['body']+=' 拜芭·布拉泽';cases.append(('glossary conflict',p,'HUMAN_REVIEW','C03'))
    for name,p,expected,cid in cases:
        out=validate(p,glossary)
        assert out['status']==expected,(name,out)
        if cid: assert any(c['id']==cid and c['status']!='PASS' for c in out['checks']), (name,out)
        print('PASS',name)
    print(f'{len(cases)}/{len(cases)} tests passed')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('package',nargs='?');ap.add_argument('glossary',nargs='?',default=str(Path(__file__).with_name('02_Glossary.md')));ap.add_argument('--self-test',action='store_true');a=ap.parse_args()
    g=Path(a.glossary).read_bytes()
    if a.self_test: self_test(g.decode('utf-8'));return
    if not a.package: ap.error('package required')
    raw=Path(a.package).read_bytes();out=validate(json.loads(raw),g.decode('utf-8'))
    out['execution_evidence']={'package_sha256':hashlib.sha256(raw).hexdigest(),'glossary_sha256':hashlib.sha256(g).hexdigest()}
    print(json.dumps(out,ensure_ascii=False,indent=2));sys.exit(0 if out['status']=='PASS' else 1)
if __name__=='__main__': main()
