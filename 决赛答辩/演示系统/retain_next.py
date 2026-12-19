"""Optional capture for a future repeat when a synthetic unit raises.

Preserve the already frozen retain.py verbatim. Only this process's temporary
directory context is extended. No change to a policy, input, server or log.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import retain


def digest(data):
    return hashlib.sha256(data).hexdigest()


def keep_row(row):
    # Restrict recovery further than a successful run. Never copy a partially
    # written body or an exception message into the proof directory.
    def checked_ids(obj):
        return {key:obj[key] for key in retain.IDS if isinstance(obj.get(key),str)
                and re.fullmatch("[a-f0-9]{32}",obj[key])}
    part=checked_ids(row)
    for field,allowed in {
        "action":{"deny","allow","alert"},
        "decision_action":{"deny","allow","alert"},
        "execution_status":{"forwarded","shadow_forwarded","enforced_deny"},
        "event_type":{"request","network","tool_call","tool_result"},
        "mode":{"enforce","shadow"}
    }.items():
        if isinstance(row.get(field),str) and row[field] in allowed:
            part[field]=row[field]
    detail=row.get("details")
    if isinstance(detail,dict):
        part["details"]=checked_ids(detail)
    if isinstance(row.get("status"),int) and 100<=row["status"]<=599:
        part["status"]=row["status"]
    reason=row.get("reason")
    if isinstance(reason,str) and re.match(r"^[A-Z][0-9]+(?: |$)",reason):
        part["rule"]=reason.split()[0]
    return part


def recovery(source,unit,dest,exception):
    found={}
    subdirs=["audit"] if unit.startswith("I") else ["guard/audit","frame","egress"]
    for sub in subdirs:
        for table in retain.FILES:
            key=sub+"/"+table+".jsonl"
            file=source/key
            if not file.is_file():continue
            raw=file.read_bytes()
            rows=[]
            for n,line in enumerate(raw.splitlines(),1):
                record={"line":n,"sha256":digest(line)}
                try:
                    data=json.loads(line)
                    if not isinstance(data,dict):raise ValueError()
                    record["fields"]=keep_row(data)
                except (ValueError,UnicodeError):
                    record["incomplete"]=True
                rows.append(record)
            found[key]={"size":len(raw),"sha256":digest(raw),"rows":rows}
    for key in (["sink.jsonl"] if unit.startswith("I") else ["guard/sink.jsonl","outcomes"]):
        file=source/key
        if file.is_file():
            raw=file.read_bytes()
            found[key]={"size":len(raw),"sha256":digest(raw),"lines":len(raw.splitlines())}
    record={"failed_unit":unit,"complete":False,"failure_type":type(exception).__name__,
            "recovery_sha256":digest(Path(__file__).read_bytes()),"available":found}
    with (dest/"incomplete-unit.json").open("x",encoding="utf-8") as f:
        json.dump(record,f,ensure_ascii=False,indent=2)
        f.write("\n")


def capture(dest):
    counts=Counter()
    @contextmanager
    def folder(*,prefix):
        label={"zj-proof-":"I","zj-clock-":"J"}[prefix]
        counts[label]+=1
        with tempfile.TemporaryDirectory(prefix=prefix) as current:
            try:
                yield current
            except Exception as exc:
                try:
                    recovery(Path(current),f"{label}{counts[label]:02d}",dest,exc)
                except Exception as trouble:
                    print("Recovery incomplete:",type(trouble).__name__)
                raise
    return SimpleNamespace(TemporaryDirectory=folder)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--save-dir",type=Path,required=True)
    out=parser.parse_args().save_dir.resolve()
    # The original main() creates out exclusively and records complete:false
    # and the exception class if a trial fails.
    with patch.object(retain,"tempfile",capture(out)):
        retain.main()
    with (out/"capture-version.txt").open("x",encoding="utf-8") as f:
        f.write(digest(Path(__file__).read_bytes())+"  retain_next.py\n")


if __name__=="__main__":
    main()
