"""Negative controls on throwaway copies and fabricated diagnostics, no server."""
import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
import recheck

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"演示系统"))
import retain
import retain_next


def failed_sample(destination,prefix,sub):
    def diagnostic(dest):
        with retain.tempfile.TemporaryDirectory(prefix=prefix) as folder:
            path=Path(folder)/sub
            path.mkdir(parents=True)
            row={"action":"deny","trace_id":"a"*32,"reason":"D1 DO_NOT_RETAIN",
                 "details":{"result_id":"b"*32,"token":"DO_NOT_RETAIN"}}
            (path/"decisions.jsonl").write_bytes(json.dumps(row).encode()+b'\n{"DO_NOT_RETAIN":')
            (path/"ignored.txt").write_text("DO_NOT_RETAIN")
            raise RuntimeError("DO_NOT_RETAIN")
    dst=destination/sub
    with patch.object(retain,"run",diagnostic),patch.object(sys,"argv",["retain_next.py","--save-dir",str(dst)]):
        try:retain_next.main()
        except RuntimeError:pass
        else:raise AssertionError("expected failure")
    master=json.loads((dst/"record.json").read_bytes())
    assert not master["complete"] and master["failure_type"]=="RuntimeError"
    raw=(dst/"incomplete-unit.json").read_bytes()
    report=json.loads(raw)
    assert report["failed_unit"]==("I01" if sub=="audit" else "J01")
    assert b"DO_NOT_RETAIN" not in raw and b"ignored.txt" not in raw
    rows=report["available"][sub+"/decisions.jsonl"]["rows"]
    assert rows[1]["incomplete"] and rows[0]["fields"]["trace_id"]=="a"*32


def mutation(parent,name,alter):
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        dst=Path(tmp)
        shutil.copytree(ROOT/"实验核查",dst/"实验核查")
        shutil.copytree(ROOT/"演示系统",dst/"演示系统")
        checkdir=dst/"实验核查/留证复测"
        file=checkdir/name
        rows=[json.loads(x) for x in file.read_bytes().splitlines()]
        alter(rows)
        file.write_bytes(b"".join(json.dumps(x,ensure_ascii=False).encode()+b"\n" for x in rows))
        # Refresh the outer count and file digest to test the join itself.
        meta=checkdir/"record.json"
        data=json.loads(meta.read_bytes())
        data["exports"][name]={"sha256":recheck.sha(file.read_bytes()),"lines":len(rows)}
        meta.write_text(json.dumps(data,ensure_ascii=False))
        try:recheck.verify(dst)
        except (KeyError,ValueError):return
        raise AssertionError(name+" mutation was not detected")


if __name__=="__main__":
    assert recheck.verify(ROOT)["joined"]==429
    with tempfile.TemporaryDirectory() as folder:
        temp=Path(folder)
        failed_sample(temp,"zj-proof-","audit")
        failed_sample(temp,"zj-clock-","frame")
        for filename,change in [
            ("events.jsonl",lambda a:a.pop(0)),
            ("decisions.jsonl",lambda a:a.pop()),
            ("enforcements.jsonl",lambda a:a[3]["row"].update(call_id="f"*32)),
            ("tool-observations.jsonl",lambda a:a[-1]["row"].update(status=500)),
            ("timings.jsonl",lambda a:a[0].update(ready_ms=-42)),
            ("receivers.jsonl",lambda a:a[-1].update(size=0)),
            ("matrix.jsonl",lambda a:a[0].update(same_text=not a[0]["same_text"]))]:
            mutation(temp,filename,change)
    print("K negative controls: 7/7 inconsistent copies detected, 2/2 partial captures redacted")
