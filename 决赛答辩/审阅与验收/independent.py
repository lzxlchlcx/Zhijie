# Independent reviewer's calculation. Adapted file locations and explicit UTF-8 only.
# Source SHA-256 03301717f8e8d3461d9f76c62f76287ac61d40b0a1e1f954595162f27ad23653
from pathlib import Path
from collections import Counter,defaultdict
import json,hashlib,math
r=Path(__file__).resolve().parents[1];p=r/'实验核查/留证复测'
def h(x):return hashlib.sha256(x).hexdigest()
def read(n):return [json.loads(v) for v in (p/(n+'.jsonl')).read_text(encoding='utf-8').splitlines()]
m=json.loads((p/'record.json').read_text(encoding='utf-8'));assert m['complete']
for name,v in m['exports'].items():
 b=(p/name).read_bytes();assert h(b)==v['sha256'] and len(b.splitlines())==v['lines']
for name,v in m['inputs'].items():assert h((r/('演示系统' if name.endswith('.py') else '实验核查')/name).read_bytes())==v
engine=(r/'演示系统/runtime') if (r/'演示系统/runtime').is_dir() else r.parent
assert h((engine/'defender/guard/__init__.py').read_bytes())==m['guard_sha256']
d={};a={};o={};ev=defaultdict(list)
for n,table in [('decisions',d),('enforcements',a),('tool-observations',o)]:
 for pkt in read(n):
  x=pkt['row']; key=(pkt['unit'],pkt['boundary'],(x['event_id'] if n=='decisions' else x['trace_id']));assert key not in table;table[key]=x
for pkt in read('events'):ev[pkt['unit'],pkt['boundary'],pkt['row']['trace_id']].append(pkt['row'])
assert len(a)==len(d)==429 and a.keys()==o.keys()==ev.keys()
d={key:d[key[0],key[1],x['event_id']] for key,x in a.items()}
for key,x in a.items():
 y=d[key];z=o[key];e=ev[key];assert x['event_id']==y['event_id'] and x['decision_ref']=={'action':y['action'],'rule':y['rule']};assert z['decision_action']==y['action'];assert x['execution_status']==('forwarded' if y['action']=='allow' else 'enforced_deny')
 if key[1]=='guard':
  assert len(e)==2
  for fld in ('call_id','decision_id','enforcement_id','result_id'):
   assert x[fld]==y[fld]==z[fld]==e[0]['details'][fld]==e[1]['details'][fld]
 else:assert len(e)==1 and e[0]['event_id']==y['event_id'] and z['status']==(200 if y['action']=='allow' else 403)
sinks={}
for row in read('receivers'):
 raw=''.join(v+'\n' for v in row['records']).encode();assert len(raw)==row['size'] and h(raw)==row['sha256'];sinks[row['unit'],row['receiver']]=row
cells=Counter();writes=0
for row in read('matrix'):
 key=(row['unit'],'guard',row['trace_id']);x=a[key];y=d[key];cells[row['same_text'],row['explicit'],row['drift']]+=1
 code='V1' if row['drift'] else 'D1' if row['same_text'] and not row['explicit'] else 'R5';assert y['rule']==code
 sink=sinks[row['unit'],'guard'];assert sink['size']==row['sink_bytes'];assert bool(sink['records'])==row['received']==(code=='R5');assert [json.loads(s) for s in sink['records']]==row['receipt'];writes+=row['received']
 for fld in ('call_id','decision_id','enforcement_id','result_id'):assert row[fld]==x[fld]
 assert row['session_a']!=row['session_b'];prior=[(k,v) for k,v in ev.items() if k[0]==row['unit'] and any(t['event_id']==row['read_result'] for t in v)];assert len(prior)==1;assert prior[0][1][0]['run_id']==row['session_a'];assert ev[key][0]['run_id']==row['session_b'];assert row['match_precheck']==row['same_text']
assert len(cells)==8 and set(cells.values())=={3} and writes==9
counts=Counter();delta=Counter();stats=defaultdict(list)
for row in read('timings'):
 key=(row['unit'],row['boundary'].replace('-gate',''),row['trace_id']);x=a[key];y=d[key];assert row['execution']==x['execution_status'] and row['rule']==y['rule'] and row['action']==y['action'];assert row['start_ns']<=row['apply_ns']<=row['before_response_ns']
 for field,end in [('apply_ms','apply_ns'),('ready_ms','before_response_ns')]:assert row[field]==round((row[end]-row['start_ns'])/1e6,6)
 assert (row['sink_delta_bytes']>0)==(row['action']=='allow');counts[row['unit'],row['rule']]+=1;delta[row['unit'],'guard' if key[1]=='guard' else 'gateways']+=row['sink_delta_bytes'];stats[row['rule']].append(row)
for unit in ('J01','J02','J03'):
 for rule in ('D1','F1','E2','R5','F4','E3'):assert counts[unit,rule]==(40 if rule in ('D1','F1','E2') else 2)
 for kind in ('guard','gateways'):assert delta[unit,kind]==sinks[unit,kind]['size']
print('PASS',len(a),'joined;',len(read('events')),'events;',sum(cells.values()),'matrix outputs;',writes,'matrix writes;',len(read('timings')),'timed')
for rule in ('D1','F1','E2'):
 for fld in ('apply_ms','ready_ms'):
  v=sorted(x[fld] for x in stats[rule]);print(rule,fld,len(v),'p95',v[math.ceil(.95*len(v))-1],'max',v[-1])
