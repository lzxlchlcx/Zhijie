"""Cross-check the actual show logs against the exact presentation and rehearsal."""
import argparse
import ast
from collections import Counter
from pathlib import Path
import hashlib
from itertools import accumulate
import json
import re
import zipfile
from xml.etree import ElementTree as ET

parser=argparse.ArgumentParser()
parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
args=parser.parse_args()
root=args.root.resolve()
accept=root/"审阅与验收"
ppt=root/"知界-全国总决赛答辩.pptx"
pages=json.loads((root/"制作源文件/页面索引.json").read_bytes())
lengths=[int(re.search(r"共 (\d+) 秒",p["time"])[1]) for p in pages[:22]]
starts=list(accumulate(lengths,initial=0))
assert starts[-1]==870 and starts[12]==510 and starts[15]==630
expected=[(n,j,starts[n-1]+seconds)
          for n,p in enumerate(pages[:22],1)
          for j,seconds in enumerate([0]+[q["time"] for q in p["timeline"]])]


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def get(name):
    r=json.loads((accept/name).read_bytes())
    assert r["success"] and not r["human_narration"],name
    return r


for name in ("放映逐步与跳转.json","主讲计时.json"):
    run=get(name)
    assert run["sha256"]==sha(ppt),name
    assert [(s["slide"],s["build"],s["plan_s"]) for s in run["steps"]]==expected
    assert len({s["pixels_sha256"] for s in run["steps"]})==len(expected)==67
    assert run["next_after_main"]==-1 and run["main_complete"]
    if name.startswith("主讲"):
        assert run["paced"] and 870<=run["main_end_s"]<872
        delay=max(abs(s["command_s"]-s["plan_s"]) for s in run["steps"])
        assert delay<2
        print("Route A",run["main_end_s"],"max command offset",round(delay,3))
    else:
        transitions=Counter((x["from"],x["actual"]) for x in run["clicks"])
        assert all(x["actual"]==x["target"] for x in run["clicks"])
        assert len(run["clicks"])==43
        assert transitions[(13,16)]==transitions[(22,23)]==transitions[(23,22)]==1
        assert Counter({i:transitions[(23,i)] for i in range(24,34)})==Counter({i:2 for i in range(24,34)})
        assert transitions[(24,23)]+sum(transitions[(i,23)] for i in range(25,34))==20
        print("Links",len(run["clicks"]),"actual jumps")
def check_b(name,mode):
    b=get(name)
    assert b.get("clock","real monotonic")==mode
    assert b["file_sha256"]==sha(root/"答辩手册/计时排练.html")
    actual=[(row["plan_s"],row["event"]) for row in b["steps"] if row["event"].startswith("slide ")]
    assert actual==[(t,f"slide {n} build {j}") for n,j,t in expected if n<=12 or n>=16 or (n,j)==(13,0)]
    others=[(s["plan_s"],s["event"]) for s in b["steps"] if not s["event"].startswith("slide ")]
    assert others==[(510,"enter offline handover"),(522,"reset and play at 1x"),
        (550,"compare receipts and open evidence"),(558,"scroll to receiver"),
        (570,"select scene 2"),(579,"select scene 3"),(590,"select scene 4"),
        (600,"select scene 5"),(610,"select scene 1"),(630,"skip to slide 16"),(870,"stop on slide 22")]
    assert abs(b["elapsed_s"]-870)<2 and b["max_event_offset_s"]<2
    print("Route B",mode,b["elapsed_s"],"max event offset",b["max_event_offset_s"])
check_b("交互路线模拟检查.json","Playwright virtual")
if (accept/"交互路线计时.json").exists():
    check_b("交互路线计时.json","real monotonic")
else:
    print("No final route B wall-time result attached. Only the simulated sequence was verified.")
for name,digest in json.loads((accept/"结构验收.json").read_bytes())["sha256"].items():
    assert sha(root/name)==digest,name
for path in root.rglob("*.md"):
    for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding="utf-8")):
        if "://" not in link:
            assert (path.parent/link.split("#")[0]).exists(),(path,link)
for path in root.rglob("*.py"):
    ast.parse(path.read_text(encoding="utf-8"))
for path in (ppt,root/"图示素材/技术图解-可编辑.pptx"):
    with zipfile.ZipFile(path) as z:
        assert not z.testzip()
        for name in z.namelist():
            if "/media/" in name:
                assert z.read(name).startswith(b"\x89PNG\r\n\x1a\n")
            if name.endswith(".rels"):
                assert all(r.get("TargetMode")!="External" and
                  not r.get("Type","").endswith(("/video","/audio","/oleObject","/media"))
                  for r in ET.fromstring(z.read(name)))
print("Digests, internal Markdown links, source files and slide assets OK")
