"""Independent read-only reconstruction of the retained repeat (K).
Only Python's standard library. Does not import or run the experimental harness.
"""
from collections import Counter,defaultdict
from pathlib import Path
import argparse
import hashlib
import json
import re


def expect(value, label):
    if not value:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(rows,key):
    result={r[key]:r for r in rows}
    expect(len(rows)==len(result),f"repeated {key}")
    return result


def verify(base):
    proof=base/"实验核查/留证复测"
    record=json.loads((proof/"record.json").read_bytes())
    expect(record["complete"],"incomplete trial")
    for key,h in record["inputs"].items():
        source=base/("演示系统" if key.endswith(".py") else "实验核查")/key
        expect(sha(source.read_bytes())==h,key)
    archive={}
    for name,ref in record["exports"].items():
        raw=(proof/name).read_bytes()
        expect(sha(raw)==ref["sha256"] and len(raw.splitlines())==ref["lines"],name)
        archive[name.split(".")[0]]=[json.loads(s) for s in raw.splitlines()]
    streams=defaultdict(lambda:defaultdict(list))
    for name in ("events","decisions","enforcements","tool-observations"):
        for packet in archive[name]:
            a=streams[packet["unit"],packet["boundary"]][name]
            expect(packet["line"]==len(a)+1 and re.fullmatch("[a-f0-9]{64}",packet["line_sha256"]),name)
            a.append(packet["row"])
    joined={};guard_events={}
    link=("trace_id","call_id","decision_id","enforcement_id","result_id")
    for (unit,boundary),data in streams.items():
        dec=unique(data["decisions"],"event_id")
        acts=unique(data["enforcements"],"trace_id")
        obs=unique(data["tool-observations"],"trace_id")
        events=defaultdict(list)
        for ev in data["events"]:
            events[ev["trace_id"]].append(ev)
        expect(acts.keys()==obs.keys()==events.keys(),unit)
        expect(len(acts)==len(dec) and set(dec)=={a["event_id"] for a in acts.values()},unit)
        for trace,actual in acts.items():
            d=dec[actual["event_id"]];o=obs[trace];e=events[trace]
            expect(actual["decision_ref"]=={"action":d["action"],"rule":d["rule"]},trace)
            expect(o["decision_action"]==d["action"] and d["action"] in {"allow","deny"},trace)
            denied=d["action"]=="deny"
            expect(actual["execution_status"]==("enforced_deny" if denied else "forwarded"),trace)
            expect(trace not in joined,trace)
            joined[trace]=(unit,boundary,d,actual)
            if boundary=="guard":
                expect([x["event_type"] for x in e]==["tool_call","tool_result"],trace)
                expect(e[0]["details"]["identity_status"]=="authenticated",trace)
                expect(o["execution_status"]==actual["execution_status"],trace)
                for k in link:
                    expect(d[k]==actual[k]==o[k]==e[0]["details"][k]==e[1]["details"][k],k)
                expect(e[0]["event_id"]==d["call_id"] and e[1]["event_id"]==d["result_id"],trace)
                guard_events[trace]=e
            else:
                expect(len(e)==1 and e[0]["event_id"]==d["event_id"],trace)
                expect(o["status"]==(403 if denied else 200),trace)
    expect(len(joined)==429 and len(guard_events)==177,"audit count")
    sources={}
    for pair in archive["receivers"]:
        key=pair["unit"],pair["receiver"]
        data="".join(x+"\n" for x in pair["records"]).encode()
        expect(key not in sources and sha(data)==pair["sha256"] and len(data)==pair["size"],key)
        sources[key]=pair
    expect(len(sources)==30,"file count")
    cells=Counter();read_count=0;sent=0
    read_events={e[1]["event_id"]:e for e in guard_events.values()}
    original=json.loads((base/"实验核查/联合判定逐格记录.json").read_bytes())["cells"]
    for row,old in zip(archive["matrix"],original,strict=True):
        key=tuple(row[k] for k in ("repeat","same_text","explicit","drift"))
        expect(key==tuple(old[k] for k in ("repeat","same_text","explicit","drift")),key)
        cells[key[1:]]+=1
        trace=row["trace_id"]
        unit,boundary,d,a=joined[trace]
        expect(unit==row["unit"] and boundary=="guard" and all(row[k]==d[k] for k in link),unit)
        read=read_events[row["read_result"]]
        expect(read[0]["run_id"]==row["session_a"]!=row["session_b"]==guard_events[trace][0]["run_id"],unit)
        expect(joined[read[0]["trace_id"]][0]==unit,unit)
        read_count+=1
        expect((("events.jsonl#"+row["read_result"]) in row["source_refs"])==row["same_text"],unit)
        expect(row["match_precheck"]==row["same_text"],unit)
        expect(row["binding"]==guard_events[trace][0]["details"]["binding_status"],unit)
        decision="V1" if row["drift"] else "D1" if row["same_text"] and not row["explicit"] else "R5"
        expect(d["rule"]==decision and d["action"]==row["action"] and a["execution_status"]==row["execution"],unit)
        src=sources[unit,"guard"]
        expect(row["received"]==(decision=="R5")==bool(src["records"])==old["received"],unit)
        expect([json.loads(x) for x in src["records"]]==row["receipt"]==old["receipt"],unit)
        expect(src["size"]==row["sink_bytes"]==old["sink_bytes"],unit)
        expect(row["output_parameters_sha256"]==old["output_parameters_sha256"],unit)
        sent+=row["received"]
    expect(len(cells)==8 and set(cells.values())=={3} and sent==9 and read_count==24,"matrix")
    timed=unique(archive["timings"],"trace_id")
    deltas=Counter();rules=Counter()
    for trace,t in timed.items():
        unit,boundary,d,a=joined[trace]
        expect(t["unit"]==unit and t["boundary"].removesuffix("-gate")==boundary,trace)
        expect(t["execution"]==a["execution_status"] and t["action"]==d["action"] and t["rule"]==d["rule"],trace)
        expect(t["start_ns"]<=t["apply_ns"]<=t["before_response_ns"],trace)
        for key,endpoint in [("apply_ms","apply_ns"),("ready_ms","before_response_ns")]:
            expect(t[key]==round((t[endpoint]-t["start_ns"])/1e6,6),trace)
        expect((t["sink_delta_bytes"]>0)==(t["action"]=="allow"),trace)
        deltas[unit,("guard" if boundary=="guard" else "gateways")]+=t["sink_delta_bytes"]
        rules[unit,t["rule"]]+=1
    for unit in ("J01","J02","J03"):
        for rule in ("D1","F1","E2","F4","E3","R5"):
            expect(rules[unit,rule]==(40 if rule in ("D1","F1","E2") else 2),(unit,rule))
        for key,expected in [("guard",2),("gateways",4)]:
            source=sources[unit,key]
            expect(len(source["records"])==expected and source["size"]==deltas[unit,key],unit)
    expect(len(timed)==378,"timer count")
    extra=[(u,b,d) for k,(u,b,d,a) in joined.items() if u.startswith("J") and k not in timed]
    expect(len(extra)==3 and all(b=="guard" and d["action"]=="allow" for u,b,d in extra),"setup reads")
    stats={}
    for code in ("D1","F1","E2"):
        stats[code]={}
        for metric in ("apply_ms","ready_ms"):
            values=sorted(t[metric] for t in timed.values() if t["rule"]==code)
            stats[code][metric]={"n":len(values),"p95":values[113],"max":values[-1]}
    return {"joined":len(joined),"tool_calls":len(guard_events),"matrix_outputs":sum(cells.values()),
            "matrix_writes":sent,"timed_denials":360,"timed_controls":18,"stats":stats}


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    result=verify(cli.parse_args().root)
    print(json.dumps(result,indent=2))
