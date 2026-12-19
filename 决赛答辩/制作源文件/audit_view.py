"""Build a single local, read-only drill-down page for the jury."""
import csv
import json
import collections
import hashlib
from pathlib import Path
from recheck import verify

BASE=Path(__file__).resolve().parents[1]
B=BASE/"实验核查"
K=B/"留证复测"
HERE=Path(__file__).resolve().parent
inputs={}


def take(path):
    data=path.read_bytes()
    inputs[path.relative_to(B).as_posix()]=hashlib.sha256(data).hexdigest()
    return data.decode("utf-8-sig")


def table(name):
    return list(csv.reader(take(B/(name+".csv")).splitlines()))[1:]


def lines(name):
    return [json.loads(row) for row in take(K/(name+".jsonl")).splitlines()]


def ledger():
    verified=verify(BASE)
    records={}
    by_event={}
    for item in lines("enforcements"):
        row=item["row"]
        by_event[row["event_id"]]=row["trace_id"]
        records[row["trace_id"]]={"execution":item,"events":[]}
    for item in lines("decisions"):
        records[by_event[item["row"]["event_id"]]]["decision"]=item
    for item in lines("tool-observations"):
        records[item["row"]["trace_id"]]["observation"]=item
    for item in lines("events"):
        records[item["row"]["trace_id"]]["events"].append(item)
    for name in ["matrix","timings"]:
        for item in lines(name):
            records[item["trace_id"]][name]=item
    assert len(records)==verified["joined"]
    return list(records.values())


def normal():
    groups=collections.defaultdict(list)
    mapping={}
    for rnd,key,family,call,action,flag,execution,done in table("正常业务调用"):
        mapping[key]=family
        groups[rnd,key].append([call,action,flag,execution,done])
    result=[]
    for key,group in mapping.items():
        item=[key,group]
        for rnd in ("a","b"):
            rows=groups[rnd,key]
            assert all(r[1:]==["allow","0","forwarded","1"] for r in rows)
            item.append([r[0] for r in rows])
        result.append(item)
    return result


def main():
    data={"pairs":json.loads(take(B/"必要效果明细.json")),"normal":normal(),
          "cpu":table("CPU同期采样"),"traces":ledger(),"receivers":lines("receivers"),
          "first":json.loads(take(B/"边界计时记录.json"))["samples"],
          "sources":inputs}
    text=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    doc=(HERE/"audit_template.html").read_text().replace("__ARCHIVE__",text)
    (B/"逐项查证.html").write_text(doc,encoding="utf-8")
    print(len(data["traces"]),len(data["normal"]),len(data["sources"]))


if __name__=="__main__":
    main()
