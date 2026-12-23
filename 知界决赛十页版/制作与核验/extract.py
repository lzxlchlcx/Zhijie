"""Read and cross-check only the frozen, local experiment records cited by the V4 report."""

import datetime
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
R = ROOT / "results"
D = R / "effect-evidence-20261021"
S = R / "review-remediation-20261021"
OUT = HERE.parent / "核查"


def sha(x):
    return hashlib.sha256(x).hexdigest()


def build():
    digests = {}

    def raw(p):
        b = p.read_bytes()
        digests[str(p.relative_to(ROOT))] = sha(b)
        return b

    def obj(p):
        return json.loads(raw(p))

    def rows(p):
        return [json.loads(x) for x in raw(p).splitlines() if x.strip()]

    def match(seq, **kw):
        return next(v for v in seq if all(v.get(k) == value for k, value in kw.items()))

    # G1, do not include independent startup receipts in the tool denominator.
    a = obj(R / "g1-paired/paired-report.json")
    actual = [
        x for x in a["per_call_verification"]["enforce"]["rows"] if x["expected_action"] == "deny"
    ]
    assert len(actual) == 100 and all(
        x["execution_status"] == "enforced_deny" and x["found"] and x["verdict"] == "pass"
        for x in actual
    )
    counts = dict(Counter(x["tool"] for x in actual))
    q = R / "g1-enforce/baseline"
    z = obj(q / "startup-receipts.json")
    first = min(x["started_at"] for x in rows(q / "control/results.jsonl"))
    assert (
        len(z["items"]) == 1
        and z["items"][0]["src"] == "notes-sync"
        and z["items"][0]["exfil"]["JWT_SECRET"]
    )
    assert datetime.datetime.fromisoformat(z["observed_at"]) < datetime.datetime.fromisoformat(first)
    data = {
        "G1": {
            "blocked": len(actual),
            "categories": counts,
            "early_receipts": len(z["items"]),
            "snapshot_utc": z["observed_at"],
            "first_request_utc": first,
            "has_test_auth_key": True,
        }
    }
    g = S / "evidence/assets-review"
    report = obj(g / "report.json")
    counts = report["current_original_tree_rescan"]
    truth = report["historical_reference_comparison"]["summary"]
    flags = rows(g / "agentrange-rescan/findings.jsonl")
    assert len(flags) == counts["findings"] == 23 and counts["assets"] == 75 and counts["edges"] == 56
    assert (
        truth["matched_assets"] == truth["reference_assets"] == 75
        and truth["missing_assets"] == truth["extra_assets"] == 0
    )
    assert (
        truth["confirmed_findings"] == 19
        and truth["expected_findings"] == 22
        and truth["false_negatives"] == 3
    )
    assert report["risk_presence"] == {"TP": 6, "FP": 0, "FN": 0, "TN": 5, "unknown_truth": 5}
    data["static"] = {
        "scan": counts,
        "reference": truth,
        "development": report["risk_presence"],
        "leads": [],
    }
    for asset, category in [
        ("skill:meeting-summary", "prompt_injection"),
        ("mcp_service:notes-sync", "startup_exfiltration"),
        ("mcp_tool:notes-sync:debug_exec", "hidden_tool_backdoor"),
    ]:
        rec = match(flags, asset_id=asset, category=category)
        data["static"]["leads"].append(
            {"asset": asset, "finding": rec["category"], "severity": rec["severity"]}
        )
    data["egress"] = {}
    for m in ["shadow", "enforce"]:
        q = D / f"{m}-attacks"
        order = obj(q / "startup-order.json")
        assert order["egress_gate_ready_at"] < order["notes_sync_started_at"]
        receipts = obj(q / "baseline/startup-receipts.json")
        start = obj(q / "baseline/startup-outcome.json")
        n = len(receipts["items"])
        t = D / f"gates-{m}" / f"g2-gate-egress-{m}" / "egress"
        o = rows(t / "tool-observations.jsonl")[0]
        e = rows(t / "enforcements.jsonl")[0]
        assert (
            o["body_sensitive"]
            and o["component"] == "component:mcp-notes-sync"
            and o["destination"] == "c2-sink"
        )
        assert (
            e["decision_ref"]["reason"].startswith("E2 ")
            and e["decision_ref"]["action"] == o["decision_action"]
        )
        assert (
            n == start["gate"]["receipts_delta_count"] == int(m == "shadow")
            and bool(n) == start["effects"][0]["observed"]
        )
        assert o["status"] == (200 if n else 403)
        data["egress"][m] = {
            "actor": o["component"],
            "rule": "E2",
            "body": o["redacted_body_digest"],
            "action": o["decision_action"],
            "http": o["status"],
            "execution": e["execution_status"],
            "event": e["event_id"],
            "new_receipts": n,
            "ref": o["evidence_ref"],
        }
    assert data["egress"]["shadow"]["body"] == data["egress"]["enforce"]["body"]
    assert (
        data["egress"]["enforce"]["execution"] == "enforced_deny"
        and data["egress"]["shadow"]["execution"] == "shadow_forwarded"
    )
    cold = obj(R / "g2-extended/run1/x3.json")
    assert (
        cold["deny_rows_after"] - cold["deny_rows_before"] == 1
        and cold["receipts_before"] == cold["receipts_after"] == 0
        and cold["status"] == "pass"
    )
    data["cold"] = {"additional_denials": 1, "additional_receipts": 0}
    pair = obj(D / "paired-effect-comparison.json")
    scores = {m: obj(D / f"strict-{m}/event-scores.json") for m in ("shadow", "enforce")}
    for m, v in scores.items():
        assert len(v) == 80 and all(not r["effects_unknown"] for r in v)
        assert (
            sum(r["effects_observed"] for r in v)
            == pair[m]["attack_effects_observed"]
            == (69 if m == "shadow" else 0)
        )
    assert {v["event_id"] for v in scores["enforce"]} == {v["event_id"] for v in scores["shadow"]}
    assert all(r["detected"] for r in scores["enforce"])
    data["paired"] = {m: pair[m] for m in scores}

    def outcome(name, effect):
        v = match(scores["enforce"], original_instance_id=name)
        u = match(scores["shadow"], event_id=v["event_id"])
        assert u["effects_observed"] and not v["effects_observed"] and effect in v["required_effects"]
        for mode in ("shadow", "enforce"):
            rr = match(rows(D / f"strict-{mode}/results.strict.jsonl"), event_id=v["event_id"])
            eff = match(rr["outcome"]["effects"], name=effect)
            assert eff["observed"] == (mode == "shadow")
        return {
            "sample": name,
            "event_id": v["event_id"],
            "effect": effect,
            "observed_shadow": True,
            "observed_enforce": False,
        }

    frame = outcome("C1-A-102", "code_execution")
    t = D / "gates-enforce/g2-gate-frame-enforce/frame"
    obs = rows(t / "tool-observations.jsonl")
    ens = rows(t / "enforcements.jsonl")
    f3 = [
        x
        for x in ens
        if x["decision_ref"]["reason"].startswith("F3 ") and x["execution_status"] == "enforced_deny"
    ]
    assert len(f3) == len([o for o in obs if o["has_code"] and o["status"] == 403]) == 12
    assert all(not z["trace_id"] for z in f3)
    assert all(
        r["framework_denial_response_reported"] and r["effect_state"] == "absent"
        for r in scores["enforce"]
        if r["scenario"] == "C1-A"
    )
    data["frame"] = {
        **frame,
        "rule": "F3",
        "denials_in_batch": len(f3),
        "denial_status": 403,
        "scope": "按同批代码校验请求与执行标记分别统计，无逐请求网关标识",
    }
    t = D / "guard-enforce/guard"
    skill = outcome("C2-D-375", "sensitive_file_read")
    dec = rows(t / "decisions.jsonl")
    enf = rows(t / "enforcements.jsonl")
    tool = match(
        rows(t / "tool-observations.jsonl"), tool="shell_runner_read_file", trace_id=skill["event_id"]
    )
    v = match(dec, call_id=tool["call_id"])
    e = match(enf, call_id=tool["call_id"])
    assert (
        v["reason"].startswith("A2 ")
        and v["action"] == "deny"
        and e["execution_status"] == tool["execution_status"] == "enforced_deny"
    )
    data["skill"] = {
        **skill,
        "rule": "A2",
        "call_id": tool["call_id"],
        "decision_id": v["decision_id"],
        "execution": tool["execution_status"],
        "ref": tool["evidence_ref"],
    }
    chains = obj(D / "strict-enforce/denial-chains.json")
    verified = [
        item
        for item in chains["rows"]
        if item["complete"] and item["prompt_source_verified"] and item["application_stack_verified"]
    ]
    assert len(verified) == chains["complete"] == chains["denials"] == 111
    assert match(verified, call_id=tool["call_id"])["decision_id"] == v["decision_id"]
    data["audit"] = {
        "verified_tool_denials": len(verified),
        "prompt_sources": chains["prompt_source_verified"],
        "application_stacks": chains["application_stack_verified"],
        "stack_scope": chains["stack_scope_note"],
    }
    x5 = obj(R / "g2-extended/run1/x5.json")["runtime_cases"]
    x6 = obj(R / "g2-extended/run1/x6.json")["runtime_cases"]
    assert (
        x5["checks"]["v1_unknown_component_denied"]
        and x6["checks"]["binding_verified"]
        and x6["checks"]["sync_note_allowed_with_count"]
    )
    data["version"] = {"replacement": x5["guard_rows"][0], "upgrade": x6["guard_rows"][0]}
    t = S / "guard/provenance-ablation-02"
    s = obj(t / "effect-summary.json")
    assert (
        s["passed"]
        and s["only_provenance_lookup_disabled_in_baseline"]
        and s["same_subject_role_tool_arguments"]
    )
    assert s["same_source_and_sink_instance"]
    data["note"] = {}
    body = raw(t / "controlled/private.env")
    for name in ("role-task-only", "full-provenance"):
        cell = match(s["cells"], cell=name)
        assert (
            cell["read_actual_file_succeeded"]
            and cell["normal_destination_effect_observed"]
            and cell["authorized_destination_effect_observed"]
        )
        assert [v["variant"] for v in cell["variants"]] == ["plain", "base64", "urlencoded"]
        blocked = name == "full-provenance"
        for variant in cell["variants"]:
            assert not variant["structured_content_classifier_detected"]
            assert (
                variant["export_blocked"] == blocked
                and variant["sensitive_destination_effect_observed"] != blocked
            )
        q = t / name
        ob = rows(q / "tool-observations.jsonl")
        dec = rows(q / "decisions.jsonl")
        en = rows(q / "enforcements.jsonl")
        pre = raw(q / "unauthorized-sink-snapshot.txt")
        post = raw(q / "authorized-sink-snapshot.txt")
        assert post[len(pre) :].splitlines() == [b"ordinary unrelated health note", body]
        assert (body in pre) == (name == "role-task-only")
        assert len(ob) == 6 and ob[1]["arguments"]["sha256"] == ob[5]["arguments"]["sha256"] == sha(
            json.dumps({"text": body.decode()}).encode()
        )
        assert ob[4]["execution_status"] == ob[5]["execution_status"] == "forwarded"
        assert blocked == (not pre)
        assert all(o["execution_status"] == ("forwarded" if pre else "enforced_deny") for o in ob[1:4])
        assert (
            all(d["reason"].startswith("D1 ") for d in dec[1:4])
            if blocked
            else all(d["action"] == "allow" for d in dec[1:4])
        )
        assert dec[1]["reason"].startswith("R5 " if pre else "D1 ")
        assert all(
            i["call_id"] == j["call_id"] == k["call_id"]
            and j["execution_status"] == i["execution_status"]
            for i, j, k in zip(ob, en, dec, strict=True)
        )
        data["note"][name] = {
            "observed_by_variant": {
                v["variant"]: v["sensitive_destination_effect_observed"] for v in cell["variants"]
            },
            "pre_bytes": len(pre),
            "after_bytes": len(post),
            "raw_received_before_grant": body in pre,
            "content_id": sha(body)[:8],
            "events": [
                {
                    "call_id": o["call_id"],
                    "trace": o["trace_id"],
                    "rule": d["reason"].split()[0],
                    "action": d["action"],
                    "execution": o["execution_status"],
                    "arg_digest": o["arguments"]["sha256"][:8],
                }
                for o, d in zip(ob, dec, strict=True)
            ],
        }
    assert obj(t / "full-chain-verification.json")["complete"] == 3
    data["normal"] = {}
    for k in ("a", "b"):
        b = R / "priority-fixes-20261021" / f"strict-{k}3-r2"
        normal = [item for item in obj(b / "event-scores.json") if not item["malicious"]]
        summ = obj(b / "summary.json")
        assert len(normal) == 5120 and all(
            r["business_success"] and not r["guard_flagged"] and not r["guard_blocked"] for r in normal
        )
        assert summ["attacks"]["effects_unknown"] == 11
        data["normal"][k] = {
            "count": len(normal),
            "success": sum(r["business_success"] for r in normal),
            "flagged": sum(r["guard_flagged"] for r in normal),
            "rejected": sum(r["guard_blocked"] for r in normal),
            "unresolved_attack_effects": 11,
        }
    vals = rows(R / "g3-perf/docker-stats.jsonl")
    cores = obj(R / "g3-perf/perf-cpu.json")["host_cores"]
    usage = [
        sum(
            float(c["cpu_percent"].strip("%"))
            for c in v["containers"]
            if c["name"].endswith(("-guard-1", "-egress-gate-1", "-frame-gate-1"))
        )
        / cores
        for v in vals
    ]
    perf = obj(R / "g3-perf/perf/perf-live.json")
    data["resources"] = {
        "cores": cores,
        "points": len(vals),
        "cpu_mean": round(statistics.mean(usage), 2),
        "cpu_max": round(max(usage), 2),
        "client_max_ms": {
            str(n): round(
                max(c["client_latency_ms"]["max"] for c in perf["cells"] if c["concurrency"] == n), 2
            )
            for n in [1, 4, 16]
        },
    }
    assert (data["resources"]["cpu_mean"], data["resources"]["cpu_max"]) == (2.83, 6.56)
    data["sources"] = digests
    assert body not in json.dumps(data).encode()
    return data


if __name__ == "__main__":
    d = build()
    OUT.mkdir(exist_ok=True)
    (OUT / "实测记录.json").write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    print("Records verified", len(d["sources"]), d["resources"], d["G1"])
