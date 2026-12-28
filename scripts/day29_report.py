"""Combine two explicitly selected isolated runs. Keep confirmations and raw cards in .runtime."""
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
legacy, current = sys.argv[1:]
assert re.fullmatch('qf_w34_day29_[a-f0-9]{10}',legacy)
assert re.fullmatch('qf_day21_[a-f0-9]{10}',current)


def read(db, name):
    return json.loads((root/'.runtime'/'d21'/db/name).read_text('utf-8-sig'))


def save(name, data):
    path = root/'第六周'/'验收证据'/('Day29-'+name+'.json')
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')


first = read(legacy,'original45.json')
second = read(legacy,'original30.json')
new = read(current,'day29.json')
metrics = first['metrics']
assert metrics['guard_write_delta']==0 and metrics['cards_valid']==metrics['cards_generated']
assert metrics['audit_trace_matches']==metrics['audit_trace_total']
assert not second['error'] and all(r['passed'] for r in second['results'])
assert len(first['cases'])==45 and len(second['dialogs'])==30
old = []
for row in first['cases']:
    turns = [{k:t[k] for k in ('intent','events','trace','texts','codes','citations')} for t in row['turns']]
    old.append(dict(id=row['id'],task=row['label'],expected=row['expected'],actual=turns,passed=row['passed']))
for row in second['dialogs']:
    actual = row['actual']
    messages = [{k:v for k,v in m.items() if k in ('text','code','status','id','policy_version','version')}
                for m in actual['messages']]
    old.append(dict(id=row['id'],task=row['input'],expected=row['expected'],passed=row['passed'],
                    actual=dict(trace=actual['trace'],events=actual['events'],messages=messages)))
cases = sorted(new['cases'],key=lambda c:c['id'])
assert {c['id'] for c in cases}=={f'W6-{g}{i+1:02}' for g,n in zip('BAGU',[12,8,6,4]) for i in range(n)}
assert len(cases)==30 and len({c['id'] for c in old+cases})==105 and all(c['passed'] for c in old+cases)
race = new['race']
assert len(race['samples'])==100 and race['result_codes']=={'ASSIGNED':1,'WINDOW_FULL':99}
save('原75段',dict(db=legacy,time=second['time'],metrics=metrics,cases=old,
     extra_checks=[r['id'] for r in second['results']],guard=next(r for r in second['results'] if r['id']=='W4-G-SQL')))
save('新增30段',dict(db=current,cases=cases))
save('窗口100并发',dict(db=current,**race))
print('PASS 75 + 30 = 105',race['result_codes'],race['latency_ms'])
