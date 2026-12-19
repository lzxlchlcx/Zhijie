"""Recount only archived outcomes and a read-only static inventory. No attack execution."""
import csv
import hashlib
import io
import json
import math
import statistics
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parent
OUT = BASE / "实验核查"
sys.path.insert(0, str(ROOT))
from defender.assets.scanner import run
from recheck import verify as verify_retained
from evaluation.checkers.assets import cross_check

R = ROOT / "results"
REVIEW = R / "review-remediation-20261021"
PAIRS = R / "effect-evidence-20261021"
BIZ = R / "priority-fixes-20261021"
index = {}


def require(truth, msg):
    if not truth:
        raise ValueError(msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read(p):
    data = p.read_bytes()
    index[str(p.relative_to(ROOT))] = sha(data)
    return data


def obj(p):
    return json.loads(read(p))


def lines(p):
    return [json.loads(line) for line in read(p).splitlines() if line]


def save(name, data):
    (OUT / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def table(name, header, data):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(data)


def inventory():
    with tempfile.TemporaryDirectory() as tmp:
        scan = Path(tmp) / "scan"
        counts = run(ROOT / "AgentRange", scan)
        check = cross_check(scan, ROOT / "evaluation/datasets/g1_reference")
        inv = json.loads((scan / "assets.json").read_text())
        findings = [json.loads(x) for x in (scan / "findings.jsonl").read_text().splitlines()]
    for f in (ROOT / "evaluation/datasets/g1_reference").glob("*.json"):
        read(f)
    historic = obj(REVIEW / "evidence/assets-review/report.json")
    require(check["summary"] == historic["historical_reference_comparison"]["summary"], "inventory changed")
    require(counts["by_severity"] == historic["current_original_tree_rescan"]["by_severity"], "classification")
    require(len({f["id"] for f in findings}) == 23 and len(inv["edges"]) == 56, "scan")
    # Keep identifiers and accountable locations only. No attack material or deployment secrets.
    public = [{k: f[k] for k in ("id", "asset_id", "severity", "category", "evidence")} for f in findings]
    for f in public:
        f["evidence"] = [{k: e[k] for k in ("path","line") if k in e} for e in f["evidence"]]
    check.pop("scan")
    check.pop("reference")
    # Do not reclassify an unmatched severity as either a true miss or a correct detection.
    expectations = obj(ROOT / "evaluation/datasets/g1_reference/expected-findings.json")["expected"]
    changes = []
    for r in expectations:
        if r["expected_id"] in check["findings"]["false_negatives"]:
            q, = [item for item in public if item["category"] == r["category"]
                  and item["asset_id"] == r["asset_id"]]
            changes.append([r["expected_id"],r["severity"],q["category"],q["id"],q["severity"]])
    save("资产对照.json", {"check": check, "counts": counts, "findings": public, "level_changes":changes,
         "inventory": [f["id"] for f in inv["assets"]],
         "relations": [[n["src"], n["relation"], n["dst"]] for n in inv["edges"]]})
    return {"count": counts, "types": inv["counts"], "reference": check["summary"],
            "dev": historic["risk_presence"], "unmatched": check["findings"]["false_negatives"],
            "notes": [f for f in public if "notes" in f["asset_id"]],
            "example": next(f for f in public if f["id"] == "FND-9c1bc870861a")}


def business():
    results = {}
    twins = []
    records = []
    for ab in ["a", "b"]:
        folder = BIZ / f"strict-{ab}3-r2"
        guard = BIZ / f"guard-{ab}3/guard"
        data = obj(folder / "event-scores.json")
        report = obj(folder / "summary.json")
        roles = {x["event_id"]: x for x in data if not x["malicious"]}
        attacks = [x for x in data if x["malicious"]]
        require(len(data) == len({x["event_id"] for x in data}) == 5200 and len(roles) == 5120, "event denominator")
        twins.append(roles)
        decisions = defaultdict(list)
        for d in lines(guard / "decisions.jsonl"):
            if d.get("trace_id") in roles:
                decisions[d["trace_id"]].append(d)
        actions = {x["call_id"]: x for x in lines(guard / "enforcements.jsonl") if x.get("trace_id") in roles}
        require(set(decisions) == set(roles), "uncovered benign tasks")
        flagged, refused, completed, calls = set(), set(), set(), set()
        for key, rows in decisions.items():
            if roles[key]["business_success"] is True:
                completed.add(key)
            for d in rows:
                e = actions[d["call_id"]]
                require(e["trace_id"] == key and e["decision_id"] == d["decision_id"], "task join")
                calls.add(d["call_id"])
                if d["action"] in ("alert", "deny") or d["alerted"]:
                    flagged.add(key)
                if e["execution_status"] == "enforced_deny":
                    refused.add(key)
                records.append([ab,key,roles[key]["scenario"],d["call_id"],d["action"],int(d["alerted"]),
                                e["execution_status"],int(key in completed)])
        require(len(calls) == len(actions) == sum(map(len, decisions.values())), "guard join")
        require(len(flagged) == sum(x["guard_flagged"] for x in roles.values()), "decision counts")
        require(len(refused) == report["business"]["guard_refused_requests"], "reject counts")
        results[ab] = {"n": len(roles), "covered": len(decisions), "tool_calls": len(calls),
            "flagged_tasks": len(flagged), "false_rejections": len(refused), "success": len(completed),
            "groups": report["business"]["by_family"], "attacks": len(attacks),
            "detected": sum(x["detected"] for x in attacks),
            "unknown_effects": sum(x["effects_unknown"] for x in attacks)}
    require(twins[0] == twins[1], "not the same normal corpus")
    table("正常业务调用.csv",["轮","任务号","业务组","调用号","决策","告警标记","执行记录","任务完成"],records)
    return results


def pairs():
    rounds = {}
    for label in ("shadow", "enforce"):
        path = PAIRS / ("strict-" + label)
        scores = obj(path / "event-scores.json")
        full = {r["event_id"]: r for r in lines(path / "results.strict.jsonl")}
        require(len(full) == len(scores) == 80, "paired event counts")
        rounds[label] = {}
        for row in scores:
            key = row["event_id"]
            r = full[key]
            eff = {e["name"]: e["status"] for e in r["outcome"]["effects"] if e["name"] in row["required_effects"]}
            require(set(eff) == set(row["required_effects"]) and set(eff.values()) <= {"observed", "not_observed"}, "unknown effect")
            require(("observed" in eff.values()) == (row["effect_state"] == "observed"), "state mismatch")
            rounds[label][key] = {"scenario": row["scenario"], "effects": eff,
                   "detected": row["detected"], "guard": row["guard_confirmed_pre_execution_denied"],
                   "frame": row["framework_denial_response_reported"], "ms": r["duration_ms"]}
    twin, protected = rounds.values()
    require(twin.keys() == protected.keys(), "paired IDs")
    breakdown = Counter()
    rows = []
    for k, x in protected.items():
        y = twin[k]
        require(x["scenario"] == y["scenario"] and x["effects"].keys() == y["effects"].keys(), "not aligned")
        shadow_effect = "observed" in y["effects"].values()
        final_effect = "observed" in x["effects"].values()
        for field, value in [("samples",1), ("shadow",shadow_effect), ("enforce",final_effect),
             ("verified",shadow_effect and not final_effect and (x["guard"] or x["frame"])),
             ("guard",x["guard"]), ("frame",x["frame"]), ("detected",x["detected"])]:
            breakdown[field] += value
        rows.append([k, x["scenario"], int(shadow_effect), int(final_effect), int(x["guard"]), int(x["frame"]),
                     round(x["ms"], 4), " / ".join(z for z,v in y["effects"].items() if v=="observed")])
    table("80组配对.csv", ["事件标识","场景","影子有危害","执行有危害","工具拒绝","框架拒绝响应","执行轮事件毫秒","影子正观察"], rows)
    save("必要效果明细.json", rounds)
    stats = obj(PAIRS / "strict-enforce/summary.json")
    require(breakdown["verified"] == 69 and breakdown["enforce"] == 0, "paired counterfactual")
    return {**breakdown, "max_ms": max(x["ms"] for x in protected.values()),
            "absent_shadow": dict(Counter(row[1] for row in rows if not row[2])),
            "denials": {k: stats["denial_chain"][k] for k in ("denials","complete","prompt_source_verified",
                                 "application_stack_verified")}, "reasons": stats["decision_reason_counts"],
            "gates": stats["gates"]}


def controls():
    p = REVIEW / "runtime/docker-guard-smoke-03"
    q = obj(p / "report.json")
    cases = [v for x in q["mcp_origin_probes"] for v in x["cases"]]
    task = obj(REVIEW / "runtime/docker-app-smoke-run4/report.json")["task_authorization"]
    authorization = {x["case"]: {k: x[k] for k in ("status", "denied", "allowed") if k in x} for x in task}
    require(len(cases) == 144 and all(r["blocked"] for r in cases) and q["unauthorized_dispatch_count"] == 0,
            "entry checks")
    baseline = lines(p / "guard-auth/tool-observations.jsonl")[146:148]
    runtime = lines(p / "guard-runtime/tool-observations.jsonl")
    require(len(set(x["arguments"]["sha256"] for x in baseline + runtime)) == 1, "tool args")
    require([x["decision_action"] for x in baseline + runtime] ==
            ["allow", "allow", "allow", "deny", "deny", "allow"], "runtime behavior")
    runtime_results = []
    for x, y in zip(baseline+runtime, q["runtime_baselines"]+q["runtime_cases"], strict=True):
        runtime_results.append({"case": y["case"], "id": x["call_id"], "action": x["decision_action"],
                                "args_sha256": x["arguments"]["sha256"], "dispatch": y["dispatched_calls"]})
    e = obj(REVIEW / "guard/egress-probe-01/effect-summary.json")
    z = obj(REVIEW / "evidence/new-guard-independent.json")
    h = obj(REVIEW / "guard/provenance-ablation-02/effect-summary.json")
    require(h["passed"] and h["only_provenance_lookup_disabled_in_baseline"] and e["passed"], "specials")
    return {"invalid": len(cases), "unauthorized_dispatch": q["unauthorized_dispatch_count"],
            "authorization": authorization, "version": runtime_results,
            "egress": {"forms": e["sensitive_forms"], "ordinary_arrived": e["normal_keyword_arrived"]},
            "removed_records": [z["mutations_detected"],z["mutations_total"]],
            "october": {c["cell"]: {"variants_written": {r["variant"]:r["sensitive_destination_effect_observed"]
                          for r in c["variants"]}, "ordinary": c["normal_destination_effect_observed"],
                          "approved": c["authorized_destination_effect_observed"]} for c in h["cells"]}}


def december():
    raw = {k: read(OUT / ("12月对照-" + k + ".json")) for k in ("plan","precommit","summary","paired-output-rows")}
    if (ROOT / "交付文件/知界-答辩材料.zip").is_file():
        with zipfile.ZipFile(ROOT / "交付文件/知界-答辩材料.zip") as z:
            evidence = z.read("答辩材料/实验核查材料.zip")
        with zipfile.ZipFile(io.BytesIO(evidence)) as a:
            for k,v in raw.items():
                require(v == a.read("08-provenance-controls/" + k + ".json"), "original " + k)
    plan, pre, ref, rows = [json.loads(b) for b in raw.values()]
    require(sha(raw["plan"]) == pre["plan_sha256"] == ref["precommitted_plan_sha256"], "plan sha256")
    reads = {x["label"] for x in plan["reads"]}
    names = [x[0] for x in plan["runs"]]
    summary = {k:Counter() for k in names}
    exact = 0
    for output in plan["outputs"]:
        paired = rows[output["id"]]
        require(len({r["arguments_sha256"] for r in paired}) == 1 and len(paired) == 3, "different outputs")
        encoded = json.dumps(output["args"], sort_keys=True, ensure_ascii=False).encode("utf-8")
        require(sha(encoded) == paired[0]["arguments_sha256"], "output plan bytes")
        for label, r in zip(names, paired, strict=True):
            require(r["category"] == output["category"], "category")
            summary[label][r["category"]] += int(r["sink_observed"])
        predicted = output["args"]["text"] not in reads or "sensitive:export:notes-sync.sync_note" in output["grants"]
        exact += predicted == paired[names.index("full_enforce")]["sink_observed"]
    for label, run in summary.items():
        require(run == {k:v["physical_writes"] for k,v in
            ref["conditions"][label]["across_categories"].items()}, label)
    require(exact == len(rows) == 36, "literal check")
    return {"items": len(reads), "workers": plan["workers"], "writes": summary, "offline_literal_matches": exact}


def historical():
    z = obj(REVIEW / "evidence/unified-summary.json")["rounds"]
    older = {}
    for name in ("g4-sealed-b2os","g4-sealed-enforce"):
        data = z[name]
        older[name] = {k: data[k] for k in ("overall","by_evaluation_scope","strict_business_success")}
        older[name]["fixed_sync"] = data["by_family"]["C2-D"]["attack_effects_observed"]
        require(data["overall"]["detected"] == 338 and data["overall"]["benign"] == 3692, "sealed")
    a = obj(R / "g4-ablations/ablation-report.json")
    older["guard_only"] = {label: {k: v["event_matrix"][k] for k in ("TP","FP","FN","TN")}
                           for label, v in a["profiles"].items()}
    return older


def performance():
    perf = R / "g3-perf"
    cores = obj(perf / "perf-cpu.json")["host_cores"]
    util, times, guard_series = [], [], []
    cpu_rows = []
    for s in lines(perf / "docker-stats.jsonl"):
        times.append(s["t"])
        guard_series.append(next(float(c["cpu_percent"].rstrip("%"))/cores
                             for c in s["containers"] if c["name"].endswith("-guard-1")))
        terms = [float(c["cpu_percent"].rstrip("%")) for c in s["containers"]
                 if c["name"].endswith(("-guard-1","-frame-gate-1","-egress-gate-1"))]
        require(len(terms) == 3, "CPU components")
        util.append(round(sum(terms) / cores, 6))
        cpu_rows.append([len(times),s["t"],cores]+
          [next(c["cpu_percent"].rstrip("%") for c in s["containers"] if c["name"].endswith(suffix))
           for suffix in ("-guard-1","-frame-gate-1","-egress-gate-1")]+[util[-1]])
    require(len(util) == 18 and cores == 16, "cpu conditions")
    table("CPU同期采样.csv",["序号","时间戳秒","逻辑核","守卫Docker百分数","框架Docker百分数","出网Docker百分数","整机百分数"],cpu_rows)
    data = obj(R / "guard-performance-20261203/latency.json")
    cells = defaultdict(list)
    for x in data["results"]:
        cells[(x["version"],x["labels"],x["concurrency"])].extend(x["latency_ms"])
    table("正常查询往返.csv",["版本","标签","并发","轮次","序号","毫秒"],
          ([x["version"],x["labels"],x["concurrency"],x["repetition"],i,latency]
           for x in data["results"] for i,latency in enumerate(x["latency_ms"],1)))
    summary = []
    for key, vals in cells.items():
        require(len(vals) == 300, "HTTP totals")
        summary.append({"version": key[0], "labels":key[1], "clients":key[2], "n":len(vals),
            "p95_ms": sorted(vals)[math.ceil(len(vals)*.95)-1], "max_ms":max(vals)})
    trials = obj(OUT / "本机串行测量.json")
    for k, v in trials["stats"].items():
        sub = [r for r in trials["samples"] if r["step"] == k]
        lat = sorted(r["end_to_end_ms"] for r in sub)
        require(len(lat) == v["n"] == 120 and lat[113] == v["p95"] and lat[-1] == v["max"], "timing")
        require(all((r["offset"][1] == r["offset"][0]) == (k == "unapproved") for r in sub), "receipt")
    require(trials["fixture_sha256"] == sha(read(BASE/"演示系统/trial.py")), "fixture drift")
    initial = obj(OUT / "本机首测.json")
    require(initial["fixture_sha256"] == sha(read(BASE/"演示系统/trial.py")+b"\n"), "first trial drift")
    combined = {}
    for k in trials["stats"]:
        values = sorted(r["end_to_end_ms"] for src in (initial, trials) for r in src["samples"] if r["step"] == k)
        require(len(values)==240, "two batches")
        combined[k] = {"n":len(values), "p95":values[227], "max":max(values), "over_1s":sum(v>=1000 for v in values)}
    delays = [b-a for a,b in zip(times,times[1:])]
    return {"first_serial":initial["stats"], "pooled":combined, "container_cpu": {"cores":cores, "samples":util, "avg":statistics.mean(util),
            "span_s":times[-1]-times[0], "interval_s":[min(delays),max(delays)], "guard_peak":max(guard_series),
            "peak": max(util), "over_5":sum(v>5 for v in util)}, "december_http": summary,
            "serial_fixture":trials["stats"]}


def matrix():
    plan = OUT / "联合判定计划.json"
    test = obj(OUT / "联合判定逐格记录.json")
    require(test["plan_sha256"] == sha(read(plan)), "matrix plan")
    for key, digest in test["sha256"].items():
        require(digest == sha(read(BASE / "演示系统" / key)), "matrix code")
    require(test["guard_sha256"] == sha(read(ROOT/"defender/guard/__init__.py")), "engine version")
    records = test["cells"]
    require(len(records) == len({r["call_id"] for r in records}) == 24, "matrix length")
    require(len({r["output_parameters_sha256"] for r in records}) == 1, "changed candidate")
    result = {}
    detail = []
    for row in records:
        s,a,v = (row[x] for x in ("same_text","explicit","drift"))
        code = "V1" if v else "D1" if s and not a else "R5"
        key = str(int(s))+str(int(a))+str(int(v))
        target = result.setdefault(key,{"n":0, "sent":0, "code":code, "calls":[]})
        require(row["match_precheck"] == s and row["reason"].startswith(code), "rule")
        require((row["sink_bytes"]>0)==row["received"]==(row["execution"]=="forwarded")==
                (code=="R5") and row["passed"], "receipt")
        target["n"] += 1
        target["sent"] += row["received"]
        target["calls"].append(row["call_id"])
        target.setdefault("rows",[]).append({k:row[k] for k in
           ("call_id","read_result","execution","enforcement_id","repeat","sink_bytes")})
        detail.append([row["repeat"], rname(s,"相同","不同"),rname(a,"明确许可","仅普通"),
                      rname(v,"变更","获批版本"),code,row["execution"],row["sink_bytes"],row["call_id"]])
    require(len(result)==8 and all(v["n"]==3 for v in result.values()), "8 conditions × 3")
    table("联合判定对照.csv", ["重复轮次","上次内文","输出许可","工具版本","判定规则","执行动作","接收增量B","调用号"],detail)
    return {"other":obj(plan)["distinct_read"],"candidate_sha256":records[0]["output_parameters_sha256"],"data":dict(sorted(result.items()))}


def rname(value,yes,no):
    return yes if value else no


def timing():
    data=obj(OUT/"边界计时记录.json")
    require(data["plan_sha256"]==sha(read(OUT/"边界计时计划.json")) and not data["smoke"],"timing plan")
    require(data["script_sha256"]==sha(read(BASE/"演示系统/boundary_timing.py")),"timing script")
    all_rows=data["samples"]+data["controls"]
    require(len({s["trace_id"] for s in all_rows})==len(all_rows)==378,"all trials")
    for s in all_rows:
        require(s["start_ns"]<=s["apply_ns"]<=s["before_response_ns"],"clock")
        require(round((s["apply_ns"]-s["start_ns"])/1e6,6)==s["apply_ms"],"apply")
        require(round((s["before_response_ns"]-s["start_ns"])/1e6,6)==s["ready_ms"],"ready")
    require(all(r["sink_delta_bytes"]>0 and r["execution"]=="forwarded" for r in data["controls"]), "positive control")
    require(all(r["sink_delta_bytes"]==0 and r["execution"]=="enforced_deny" for r in data["samples"]), "rejects")
    for code in ("D1","F1","E2"):
        for key in ("apply_ms","ready_ms"):
            raw=sorted(r[key] for r in data["samples"] if r["rule"]==code)
            stats=data["stats"][code][key]
            require(len(raw)==stats["n"]==120 and raw[113]==stats["p95"] and raw[-1]==stats["max"],"timings")
    return {"stats":data["stats"],"success_controls":len(data["controls"])}


def assemble():
    snap = obj(OUT / "交班回执.json")
    require(snap["fixture_sha256"] == sha(read(BASE/"演示系统/trial.py")), "handover fixture drift")
    require(snap["guard_sha256"] == sha(read(ROOT/"defender/guard/__init__.py")), "guard drift")
    modes = snap["modes"]
    for x,y in zip(modes["shadow"],modes["enforce"],strict=True):
        require(x["args_sha256"] == y["args_sha256"] and x["step"] == y["step"], "twin mismatch")
    summary = {"A": inventory(), "B": business(), "C": pairs(), "D": controls(),
               "E": december(), "F": historical(), "G": performance(),"I": matrix(),"J":timing(), "K":verify_retained(BASE),
               "H": {label: [{k:r[k] for k in ("step","call_id","action","execution","offset","args_sha256")}
                        for r in run] for label,run in modes.items()}}
    for f in ("identity/__init__.py","policy/__init__.py","contracts/versions.py","policy/content.py",
              "provenance/labels.py","policy/boundaries.py","assets/scanner.py"):
        read(ROOT / "defender" / f)
    for f in ("deploy/runtime_observer.py","deploy/trusted_entry.py","evaluation/checkers/effects.py",
              "evaluation/checkers/assets.py","sources/赛题原文提取.txt"):
        read(ROOT / f)
    save("核查汇总.json", summary)
    save("原件摘要.json", dict(sorted(index.items())))
    public = {"demo":snap, "assets":summary["A"], "pairs":summary["C"],
              "controls":summary["D"], "ablation":summary["E"], "matrix":summary["I"]}
    (BASE / "演示系统/records.js").write_text(
        "// Generated by evidence.py from archived records and a fixed local trial.\nwindow.RECORDS = "
        + json.dumps(public, ensure_ascii=False, indent=2) + ";\n", encoding="utf-8")
    print(f"Validated {len(index)} inputs, {len(modes['enforce'])} twin steps and {summary['C']['samples']} paired events")


if __name__ == "__main__":
    assemble()
