"""New full repeats of I and J, with a fixed allow-list for retained fields.

Use in a dedicated local process. Test-only, fixed loopback fixtures. No edits
to matrix.py, boundary_timing.py or the original archives. The only outputs
are in the newly created, user-specified directory.
"""
import argparse
import itertools
import json
import random
import tempfile
from datetime import datetime,timezone
from pathlib import Path
import boundary_timing as timer
import matrix
from trial import APP, ROOT, PRIVATE, NOTE, require, sha

PLAN=APP.parent.parent/"实验核查/留证复测计划.json"
FILES=["events","decisions","enforcements","tool-observations"]
IDS=["trace_id","run_id","event_id","call_id","decision_id","enforcement_id","result_id"]
ALLOW={
 "events":IDS+["event_type","observation_status","timestamp"],
 "decisions":IDS+["alerted","action","policy_version"],
 "enforcements":IDS+["mode","execution_status","decided_at","enforced_at","latency_ms"],
 "tool-observations":IDS+["decision_action","http_status","execution_status","method","status"]
}


def save(folder,name,record):
    with (folder/name).open("a",encoding="utf-8") as f:
        f.write(json.dumps(record,ensure_ascii=False,separators=(",",":"))+"\n")


def retain(folder,unit,boundary,audit):
    for name in FILES:
        src=audit/(name+".jsonl")
        for number,raw in enumerate(src.read_bytes().splitlines(),1):
            data=json.loads(raw)
            row={k:data[k] for k in ALLOW[name] if k in data}
            if name=="events":
                details=data["details"]
                if data["event_type"] in ["tool_call","tool_result"]:
                    row["details"]={k:details[k] for k in IDS+["binding_status","identity_status"] if k in details}
            if name=="decisions":
                row["rule"]=data["reason"].split()[0]
            if name=="enforcements":
                row["decision_ref"]={"action":data["decision_ref"]["action"],
                                     "rule":data["decision_ref"]["reason"].split()[0]}
            save(folder,name+".jsonl",{"unit":unit,"boundary":boundary,"line":number,
                  "line_sha256":sha(raw),"row":row})


def sink(folder,unit,kind,path):
    raw=path.read_bytes()
    rows=raw.decode("utf-8").splitlines()
    if kind=="guard":
        require(all(json.loads(x)["text"] in (PRIVATE,NOTE) for x in rows),"unexpected output")
    else:
        require(all(len(x)==64 and all(d in "0123456789abcdef" for d in x) for x in rows),"unexpected hash")
    save(folder,"receivers.jsonl",{"unit":unit,"receiver":kind,"sha256":sha(raw),
            "size":len(raw),"records":rows})


def run(folder):
    plan=json.loads(matrix.PLAN.read_bytes())
    require(sha(matrix.PLAN.read_bytes())==matrix.EXPECTED,"matrix plan changed")
    rng=random.Random(plan["seed"])
    i=0
    for rep in range(1,plan["repeats"]+1):
        combinations=list(itertools.product([False,True],repeat=3))
        rng.shuffle(combinations)
        for same,approved,changed in combinations:
            i+=1
            unit=f"I{i:02d}"
            with tempfile.TemporaryDirectory(prefix="zj-proof-") as d:
                temp=Path(d)
                row=matrix.cell(temp,PRIVATE if same else plan["distinct_read"],approved,changed)
                save(folder,"matrix.jsonl",{"unit":unit,"repeat":rep,"same_text":same,"drift":changed,
                                           **{k:v for k,v in row.items() if k not in ("reason","sender")}})
                retain(folder,unit,"guard",temp/"audit")
                sink(folder,unit,"guard",temp/"sink.jsonl")
                expected="V1" if changed else "D1" if same and not approved else "R5"
                require(row["reason"].split()[0]==expected and row["received"]==(expected=="R5") and
                        row["match_precheck"]==same and row["explicit"]==approved,"matrix deviation")
    print("24 cells captured",flush=True)
    timing=json.loads(timer.PLAN.read_bytes())
    for rep in range(1,1+timing["runs"]):
        unit=f"J{rep:02d}"
        with tempfile.TemporaryDirectory(prefix="zj-clock-") as d:
            temp=Path(d)
            samples,positive=timer.single(temp,timing["serial_per_rule_per_run"])
            for row in samples+positive:
                save(folder,"timings.jsonl",{"unit":unit,**row})
            for tag in ["guard","frame","egress"]:
                retain(folder,unit,tag,temp/("guard/audit" if tag=="guard" else tag))
            sink(folder,unit,"guard",temp/"guard/sink.jsonl")
            sink(folder,unit,"gateways",temp/"outcomes")
        print(unit,len(samples),"denials",len(positive),"controls",flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--save-dir",type=Path,required=True)
    args=parser.parse_args()
    dest=args.save_dir.resolve()
    dest.mkdir(exist_ok=False,parents=True)
    files=[PLAN,matrix.PLAN,timer.PLAN,APP,matrix.SCRIPT,timer.HERE,Path(__file__).resolve()]
    meta={"inputs":{p.name:sha(p.read_bytes()) for p in files},
          "guard_sha256":sha((ROOT/"defender/guard/__init__.py").read_bytes()),"complete":False}
    try:
        run(dest)
        meta["complete"]=True
    except Exception as exc:
        meta["failure_type"]=type(exc).__name__
        raise
    finally:
        meta["utc"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
        meta["exports"]={p.name:{"sha256":sha(p.read_bytes()),"lines":len(p.read_bytes().splitlines())}
                         for p in sorted(dest.glob("*.jsonl"))}
        (dest/"record.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
