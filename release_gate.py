#!/usr/bin/env python3
"""Local UATV release gate. Checks report structure/identity; not proof of semantic truth or real separate execution."""
import hashlib, json, re, sys, tempfile, shutil
from pathlib import Path
from validator_code import validate
ROOT=Path(__file__).resolve().parent
IDS={
 'V1': 'R01 R02 R03 R04 R06 R07 R08 R09 R10 R11 R12 R13 R14 R15 R16 R22 R23 R24 R25 R26 R27 R28 R29'.split(),
 'V2': 'R03 R06 R07 R08 R09 R10 R11 R12 R13 R14 R15 R16 R20 M01 M02 M03 M04 M05'.split(),
 'V4': 'R02 R04 R09 R16 R17 R18 R19 R20 R21 R22 S01 S02 S03 S04'.split(),
 'V3': ['C08']}

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):
 obj=json.loads(path.read_text(encoding='utf-8'))
 if not isinstance(obj,dict): raise ValueError(f'{path.name}: expected object')
 return obj

def gate(folder):
 errors=[]; human=[]; failed=[]
 ready=folder/'ready.txt'
 if ready.exists(): ready.unlink()
 try:
  p=load(folder/'package.json'); g=ROOT/'02_Glossary.md'; rules=ROOT/'01_Regulations.md'
  expected={'package_sha256':sha(folder/'package.json'),'glossary_sha256':sha(g),'rules_sha256':sha(rules)}
  if p.get('original')!=(folder.parent/'original.txt').read_bytes().decode('utf-8'): errors.append('Original text changed')
  if p.get('job_id')!=folder.parent.name or f"r{p.get('revision')}"!=folder.name: errors.append('Job/revision path mismatch')
  if p.get('open_issues'): human.append('Unresolved package issues: '+str(p['open_issues']))
  code=validate(p,g.read_text(encoding='utf-8'))
  (folder/'V3_code_actual.json').write_text(json.dumps(code,ensure_ascii=False,indent=2),encoding='utf-8')
  if code['status']=='HUMAN_REVIEW': human.append(str(code['blocking_issues']))
  elif code['status']=='BLOCKED': errors.append(str(code['blocking_issues']))
  elif code['status']!='PASS': failed.append(str(code['blocking_issues']))
  for role,ids in IDS.items():
   path=folder/('V3_C08.json' if role=='V3' else role+'.json')
   try: r=load(path)
   except Exception as e: errors.append(f'{role}: missing/invalid report: {e}'); continue
   if r.get('role')!=role: errors.append(f'{role}: wrong role')
   for k in ['job_id','revision','rules_version','glossary_version']:
    if k not in r or r[k]!=p.get(k): errors.append(f'{role}: wrong {k}')
   for k,v in expected.items():
    if r.get(k)!=v: errors.append(f'{role}: wrong or missing {k}')
   if not isinstance(r.get('blocking_issues'),list): errors.append(f'{role}: missing blocking_issues list')
   elif r['blocking_issues'] and r.get('status')=='PASS': errors.append(f'{role}: PASS contradicts blocking issues')
   checks=r.get('checks')
   if not isinstance(checks,list) or not all(isinstance(c,dict) for c in checks): errors.append(f'{role}: missing/malformed checks'); continue
   found=[c.get('id') for c in checks]
   if len(found)!=len(set(str(x) for x in found)) or not set(ids).issubset(found): errors.append(f'{role}: duplicate/missing required check IDs')
   for c in checks:
    st=c.get('status'); label=f'{role}/{c.get("id")}'
    ev=c.get('evidence')
    if not isinstance(ev,(str,list,dict)) or not ev or (isinstance(ev,str) and ev.strip().lower() in ('','ok','pass','n/a')): errors.append(f'{label}: missing evidence')
    if st=='HUMAN_REVIEW': human.append(label)
    elif st=='FAIL': failed.append(label)
    elif st not in ('PASS','N/A'): errors.append(f'{label}: {st}')
    if role=='V3' and st=='N/A': errors.append('C08 requires PASS')
   st=r.get('status')
   if st=='HUMAN_REVIEW': human.append(role)
   elif st=='FAIL': failed.append(role)
   elif st!='PASS': errors.append(f'{role}: {st}')
  if human or errors or failed:
   return {'status':'HUMAN_REVIEW' if human else 'BLOCKED' if errors else 'FAIL','human_review':human,'blocked':errors,'failed':failed}
  draft=p['draft']; parts=[]
  # Output order for supported formats. Keep each field verbatim, not a model rewrite.
  for key in ('card_lines','headline','body','description','other_public_fields','hashtags','tags'):
   value=draft.get(key)
   if not value: continue
   if isinstance(value,str): parts.append(value)
   elif isinstance(value,list) and all(isinstance(x,str) for x in value):
    parts.append((', ' if key=='tags' else ' ' if key=='hashtags' else '\n').join(value))
   elif key=='other_public_fields' and isinstance(value,dict) and all(isinstance(x,str) for x in value.values()): parts.extend(value.values())
   else: return {'status':'BLOCKED','reason':f'Unsupported rendering of {key}'}
  if set(draft)-{'card_lines','headline','body','description','other_public_fields','hashtags','tags'}: return {'status':'BLOCKED','reason':'Unknown public draft fields'}
  text='\n\n'.join(parts)
  if not text.strip(): return {'status':'BLOCKED','reason':'Empty rendered text'}
  # Post hashtags must be preserved in the checked body/headline; do not append a duplicate.
  if p.get('format')=='post' and draft.get('hashtags'):
   return {'status':'BLOCKED','reason':'For posts, keep all hashtags in the checked body at their original position; do not populate a separate hashtags field.'}
  if sha(folder/'package.json')!=expected['package_sha256'] or sha(g)!=expected['glossary_sha256'] or sha(rules)!=expected['rules_sha256']: return {'status':'BLOCKED','reason':'Input changed during gate'}
  ready.write_text(text,encoding='utf-8')
  return {'status':'READY','package_sha256':expected['package_sha256'],'output':str(ready),'text':text}
 except Exception as e: return {'status':'BLOCKED','reason':str(e)}

def self_test():
 with tempfile.TemporaryDirectory() as tmp:
  job=Path(tmp)/'TEST'; r=job/'r1'; r.mkdir(parents=True)
  original='Сибіга повідомив про 5 людей.'; (job/'original.txt').write_text(original,encoding='utf-8')
  p={'job_id':'TEST','revision':1,'rules_version':'1.0','glossary_version':'library-2026-12-02','format':'post','original':original,'draft':{'body':'西比哈表示，有5人。'},'terms':[{'original':'Сибіга','dictionary_key':'Сибіга','dictionary_match':True,'expected':'西比哈','actual':'西比哈','field':'body'}],'number_map':[{'original':'5','translated':'5','original_value':5,'translated_value':5,'unit':'people','field':'body'}],'timecodes':[],'sources':[],'open_issues':[]}
  def write(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
  write(r/'package.json',p)
  for role,ids in IDS.items():
   report={k:p[k] for k in ('job_id','revision','rules_version','glossary_version')}; report.update(role=role,status='PASS',blocking_issues=[],checks=[{'id':i,'status':'PASS','evidence':'Synthetic fixture, not actual AI audit'} for i in ids],package_sha256=sha(r/'package.json'),glossary_sha256=sha(ROOT/'02_Glossary.md'),rules_sha256=sha(ROOT/'01_Regulations.md')); write(r/('V3_C08.json' if role=='V3' else role+'.json'),report)
  assert gate(r)['status']=='READY'; print('PASS synthetic complete package')
  path=r/'V2.json'; saved=path.read_bytes(); path.unlink(); assert gate(r)['status']=='BLOCKED' and not (r/'ready.txt').exists(); print('PASS missing report blocked'); path.write_bytes(saved)
  v=load(path); v['checks'].pop(); write(path,v); assert gate(r)['status']=='BLOCKED'; print('PASS missing check blocked'); path.write_bytes(saved)
  v=load(path); v['package_sha256']='stale'; write(path,v); assert gate(r)['status']=='BLOCKED'; print('PASS stale hash blocked'); path.write_bytes(saved)
  v=load(path); v['status']='FAIL'; v['checks'][0]['status']='FAIL'; write(path,v); assert gate(r)['status']=='FAIL'; print('PASS failed audit blocked'); path.write_bytes(saved)
  (job/'original.txt').write_text('changed',encoding='utf-8'); assert gate(r)['status']=='BLOCKED'; print('PASS changed original blocked')
 print('6/6 gate tests passed (synthetic reports, not live agent tests)')

if __name__=='__main__':
 if len(sys.argv)==2 and sys.argv[1]=='--self-test': self_test()
 elif len(sys.argv)==2:
  result=gate(Path(sys.argv[1])); print(json.dumps(result,ensure_ascii=False,indent=2)); sys.exit(0 if result['status']=='READY' else 1)
 else: sys.exit('Usage: python release_gate.py <job revision directory> or --self-test')
