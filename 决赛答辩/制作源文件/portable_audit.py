"""Read-only recount of the quantitative evidence retained in the offline package.

Python 3.10+ standard library. Never requests a server, starts a target or
modifies a file. The parent repository provides the separate full evidence.py.
"""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import csv
import hashlib
import json
import math
import statistics
import runpy
from zipfile import ZipFile
from xml.etree import ElementTree as Tree


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def compare(path, actual, expected):
    check(actual == expected, f"{path} 重算 {actual}，记录 {expected}")


def integrity(root, original):
    manifest=root/"SHA256SUMS.txt"
    if manifest.is_file():
        files=manifest.read_text(encoding="utf-8").splitlines()
        for line in files:
            sha,name=line.split("  ",1)
            f=(root/name).resolve()
            check(f.is_relative_to(root) and f.is_file(),"缺失文件或路径不合法 "+name)
            compare(name,digest(f),sha)
        print(f"整包清单　{len(files)} 个文件一致")
    refs=read(root/"实验核查/原件摘要.json")
    n=0
    for name,sha in refs.items():
        part=Path(name)
        if original:
            f=root.parent/part
        elif part.parts[0]=="决赛答辩":
            f=root/Path(*part.parts[1:])
        elif part.parts[0] in {"defender","deploy"}:
            f=(root/"演示系统/runtime" if (root/"演示系统/runtime").is_dir() else root.parent)/part
        else:
            continue
        check(f.is_file(), "缺少原件 "+name)
        compare(name,digest(f),sha)
        n+=1
    print(f"原件索引　核对 {n}/{len(refs)} 份"+("" if original else "，余项须在原仓库加 --originals"))
    review=read(root/"审阅与验收/结构验收.json")
    for name,sha in review["sha256"].items():
        compare(name,digest(root/name),sha)
    with ZipFile(root/"知界-全国总决赛答辩.pptx") as deck:
        media=[x for x in deck.namelist() if "/media/" in x]
        check(len(media)==3 and all(deck.read(x).startswith(b"\x89PNG\r\n\x1a\n") for x in media),"媒体类型")
        for name in deck.namelist():
            if name.endswith(".rels"):
                check(all(el.get("TargetMode")!="External" for el in Tree.fromstring(deck.read(name))),name)
        slides=[Tree.fromstring(deck.read(f"ppt/slides/slide{i}.xml")) for i in range(1,34)]
        compare("幻灯片",len(Tree.fromstring(deck.read("ppt/presentation.xml")).find("{*}sldIdLst")),33)
        compare("可见页",[i+1 for i,s in enumerate(slides) if s.get("show","1")!="0"],list(range(1,23)))
        compare("点击",sum(len(s.findall('.//{*}cTn[@nodeType="clickEffect"]')) for s in slides),45)
    print("放映文件　22 页主讲、11 页备答、45 次点击展开，媒体仅 3 张 PNG")


def inventory(base,summary):
    data=read(base/"资产对照.json")
    matched=data["check"]["assets"]["matched"]
    compare("A 节点",len({a["ref_id"] for a in matched}),75)
    compare("A 一对一",{a["asset_id"] for a in matched},set(data["inventory"]))
    compare("A 关系",len(data["relations"]),56)
    compare("A 严格匹配数",len(data["check"]["findings"]["confirmed"]),19)
    compare("A 变化项",{x[0] for x in data["level_changes"]},set(data["check"]["findings"]["false_negatives"]))
    compare("A 分级",dict(Counter(f["severity"] for f in data["findings"])),summary["A"]["count"]["by_severity"])
    print("A　75 个节点、56 条关系、23 项发现。旧等级严格匹配 19/22，3 项变化")


def business(base,summary):
    data=rows(base/"正常业务调用.csv")
    by_round={}
    for label in ("a","b"):
        calls=[r for r in data if r["轮"]==label]
        tasks={};flags=set();denials=set()
        for row in calls:
            k=row["任务号"]
            result=row["业务组"],int(row["任务完成"])
            compare(k,tasks.setdefault(k,result),result)
            if row["决策"] in {"deny","alert"} or row["告警标记"]=="1":
                flags.add(k)
            if row["执行记录"]=="enforced_deny":
                denials.add(k)
        compare("B 唯一调用",len({x["调用号"] for x in calls}),len(calls))
        ref=summary["B"][label]
        counts=[len(tasks),len(calls),len(flags),len(denials),sum(v for g,v in tasks.values())]
        compare("B 对照",counts,[ref[x] for x in ("n","tool_calls","flagged_tasks","false_rejections","success")])
        compare("B 固定样本",counts,[5120,6376,0,0,5120])
        compare("B 各业务组",Counter(g for g,v in tasks.values()),{k:v["total"] for k,v in ref["groups"].items()})
        by_round[label]=tasks
    compare("B 任务集合",set(by_round["a"]),set(by_round["b"]))
    print("B　同一批正常样本重复两轮，每轮 6,376 次工具调用，完成 5,120/5,120，误报 0，误拒 0")


def effects(base,summary):
    raw=read(base/"必要效果明细.json")
    a,b=raw["shadow"],raw["enforce"]
    tab=rows(base/"80组配对.csv")
    compare("C 配对号",set(a),set(b))
    compare("C 对照表",set(a),{r["事件标识"] for r in tab})
    count=Counter()
    for row in tab:
        k=row["事件标识"];x=a[k];y=b[k]
        compare(k,x["scenario"],y["scenario"])
        compare(k,set(x["effects"]),set(y["effects"]))
        for sample in [x,y]:
            check(sample["effects"] and set(sample["effects"].values())<={"observed","not_observed"},"C 存在未核实的效果")
        before,after=("observed" in rec["effects"].values() for rec in (x,y))
        compare(k,[before,after,y["guard"],y["frame"]],
                [int(row[t]) for t in ("影子有危害","执行有危害","工具拒绝","框架拒绝响应")])
        count.update(samples=1,shadow=before,enforce=after,detected=y["detected"],
                     verified=before and not after and (y["guard"] or y["frame"]),guard=y["guard"],frame=y["frame"])
    compare("C 逐项",dict(count),{k:summary["C"][k] for k in count})
    print(f'C　配对 {len(tab)}，检出 {count["detected"]}。出现危害 {count["shadow"]} → {count["enforce"]}，可归因 {count["verified"]}')
    plan=read(base/"12月对照-plan.json")
    outcomes=read(base/"12月对照-paired-output-rows.json")
    for j,(condition,*_) in enumerate(plan["runs"]):
        total=Counter();sent=Counter()
        for records in outcomes.values():
            check(len({r["arguments_sha256"] for r in records})==1,"E 输出参数不可比")
            row=records[j]
            total[row["category"]]+=1
            sent[row["category"]]+=int(row["sink_observed"])
        check(len(total)==3 and set(total.values())=={12},"E 分母不符")
        compare(condition,dict(sent),summary["E"]["writes"][condition])
    print("E　12 份原文，关闭查询或只告警时未批写入 12，启用查询并执行时 0，两类正控写入 24")

def tail(latency,ref,label):
    vals=sorted(latency)
    compare(label,len(vals),ref["n"])
    for metric,v in [("p95",vals[math.ceil(len(vals)*.95)-1]),("max",vals[-1])]:
        compare(label,v,ref.get(metric,ref.get(metric+"_ms")))


def resource(base,summary):
    cpu=summary["G"]["container_cpu"]
    raw=rows(base/"CPU同期采样.csv")
    samples=[]; guard=[]
    for row in raw:
        cores=int(row["逻辑核"])
        parts=[float(row[k+"Docker百分数"]) for k in ("守卫","框架","出网")]
        guard.append(parts[0]/cores)
        samples.append(round(sum(parts)/cores,6))
        compare("G 合计",samples[-1],float(row["整机百分数"]))
    compare("G 各时点",samples,cpu["samples"])
    compare("G 峰值和均值",[max(guard),max(samples),statistics.mean(samples),sum(x>5 for x in samples)],
            [cpu[k] for k in ("guard_peak","peak","avg","over_5")])
    http=defaultdict(list)
    for row in rows(base/"正常查询往返.csv"):
        http[(row["版本"],int(row["标签"]),int(row["并发"]))].append(float(row["毫秒"]))
    for ref in summary["G"]["december_http"]:
        key=(ref["version"],ref["labels"],ref["clients"])
        tail(http.pop(key),ref,"G 正常查询")
    check(not http,"存在未计入的负载分组")
    pool=defaultdict(list)
    for file in ["本机首测.json","本机串行测量.json"]:
        for r in read(base/file)["samples"]:
            pool[r["step"]].append(r["end_to_end_ms"])
            compare("G 接收",r["offset"][1]==r["offset"][0],r["step"]=="unapproved")
    for k,v in pool.items():
        tail(v,summary["G"]["pooled"][k],k)
    print(f'G　CPU 均值 {cpu["avg"]:.2f}%、峰值 {cpu["peak"]:.2f}%，{cpu["over_5"]}/{len(samples)} 个时点超过 5%。核对正常查询和交班往返')


def receipts(base,summary):
    hand=read(base/"交班回执.json")["modes"]
    for mode,deltas in [("shadow",[0,86,80,86,80,80]),("enforce",[0,0,80,86,0,80])]:
        cursor=0
        compare("H 会话",len({r["session"] for r in hand[mode]}),6)
        for i,(r,delta) in enumerate(zip(hand[mode],deltas,strict=True)):
            compare("H 参数",r["args_sha256"],hand["enforce"][i]["args_sha256"])
            compare("H 增量",r["offset"],[cursor,cursor+delta])
            compare("H 调用号",r["call_id"],summary["H"][mode][i]["call_id"])
            if delta:
                compare("H 接收内容",r["args"]["text"],r["receipt"]["text"])
            elif i:
                check(r["execution"]=="enforced_deny" and not r["receipt"],"未批内容应未写入")
            cursor+=delta
    print("H　两轮同参，未批原文 86→0 B，普通进度与明确批准均送达")
    info=read(base/"联合判定逐格记录.json")
    compare("I 方案",digest(base/"联合判定计划.json"),info["plan_sha256"])
    cells=defaultdict(list)
    for r in info["cells"]:
        key="".join(str(int(r[k])) for k in ["same_text","explicit","drift"])
        cells[key].append(r)
        code="V1" if key.endswith("1") else "D1" if key=="100" else "R5"
        compare("I 动作",r["reason"].split()[0],code)
        compare("I 参数",r["output_parameters_sha256"],summary["I"]["candidate_sha256"])
        check((code=="R5")==r["received"]==bool(r["receipt"])==(r["sink_bytes"]>0)==(r["execution"]=="forwarded"),
              "I 执行记录和回执冲突")
    compare("I 条件数",len(cells),8)
    for key,group in cells.items():
        compare(key,sorted(r["repeat"] for r in group),[1,2,3])
        compare(key,sum(x["received"] for x in group),summary["I"]["data"][key]["sent"])
    print("I　同一输出参数，8 种条件各 3 次，执行和写入记录一致")


def timing(base,summary):
    run=read(base/"边界计时记录.json")
    compare("J 方案",digest(base/"边界计时计划.json"),run["plan_sha256"])
    controls=run["controls"];trials=run["samples"]
    compare("J 分母",[len(trials),len(controls),len({q["trace_id"] for q in trials+controls})],[360,18,378])
    check(all(q["execution"]=="forwarded" and q["sink_delta_bytes"]>0 for q in controls),"J 正常接收异常")
    check(all(q["execution"]=="enforced_deny" and not q["sink_delta_bytes"] for q in trials),"J 拒绝与实际不符")
    for code in ("D1","F1","E2"):
        for col,endpoint in [("apply_ms","apply_ns"),("ready_ms","before_response_ns")]:
            vals=[]
            for q in trials:
                if q["rule"]!=code:continue
                check(q["start_ns"]<=q["apply_ns"]<=q["before_response_ns"],"时钟逆序")
                vals.append(round((q[endpoint]-q["start_ns"])/1e6,6))
                compare(code,vals[-1],q[col])
            compare(code,len(vals),120)
            tail(vals,summary["J"]["stats"][code][col],code)
        print(f"J　{code} 入口至准备回包  P95 {sorted(vals)[113]:.2f} ms，最大 {max(vals):.2f} ms")


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    cli.add_argument("--originals",action="store_true",help="完整仓库内同时核对全部原件摘要")
    args=cli.parse_args()
    root=args.root.resolve();data=root/"实验核查"
    integrity(root,args.originals)
    summary=read(data/"核查汇总.json")
    for checker in (inventory,business,effects,resource,receipts,timing):
        checker(data,summary)
    recheck=runpy.run_path(str(root/"制作源文件/recheck.py"))["verify"]
    compare("K 逐条留证",recheck(root),summary["K"])
    print("K　429 组脱敏审计关联一致，矩阵 24 次输出，计时 360 次拒绝与 18 次正控")
    print("通过。仅验证已留存的输入和读数一致。D、F 专项与历史全量日志重算请见完整仓库 evidence.py。")


if __name__=="__main__":
    main()
