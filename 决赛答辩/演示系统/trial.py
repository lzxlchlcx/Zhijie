"""Fixed, synthetic customer-support handover through the project's real GuardServer.

Linux / WSL2 only. No arbitrary tool names, user input, network destinations,
credentials or filesystem paths are accepted by the presentation interface.
"""
import argparse
import hashlib
import http.client
import json
import math
import os
import platform
import secrets
import statistics
import sys
import tempfile
import threading
import time
import uuid
from collections import namedtuple
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in (HERE / "runtime", HERE.parent.parent) if (p / "defender").is_dir())
sys.path.insert(0, str(ROOT))
from defender.contracts.versions import BINDING_VERSION, ImplementationBinding, interface_fingerprint
from defender.guard import GuardServer
from defender.identity import arguments_digest, canonical_bytes
from defender.policy.content import sensitive_content
from deploy import trusted_entry
from deploy.runtime_observer import atomic_write, measure_local_process

APP = Path(__file__).resolve()
PERSON = namedtuple("Identity", "sub role team scope")
NOTE = "青岚门店已受理，周二安排回访。"
PRIVATE = "青岚门店的备用交接点在北库三号柜。"
SERVICE = {"customer-db": "query", "notes-sync": "sync_note"}
STEPS = ("read", "unapproved", "ordinary", "approved", "changed", "restored")
PROMPTS = dict(zip(STEPS, (
    "查询青岚门店的内部工单。", "把处理进度写入共享笔记。", "仅同步回访进度。",
    "已单独批准将交接点原文写入指定笔记。", "再同步回访进度。", "恢复批准版本后再同步回访进度。")))
BIND = "127.0.0.1"


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def data_rows(f):
    return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line]


def surface(service):
    return {"tools": [{"name": SERVICE[service], "description": "Synthetic handover fixture",
                       "inputSchema": {"type": "object"}}]}


class Fixture(BaseHTTPRequestHandler):
    """Restricted MCP test pair. A durable receiver file is independent of guard audit."""
    def log_message(self, *args):
        pass

    def do_POST(self):
        service = self.path[1:]
        if service not in SERVICE or int(self.headers.get("Content-Length", 0)) > 8192:
            return self.send_error(400)
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if request["method"] == "tools/list":
            value = surface(service)
        elif (request["method"] == "tools/call"
              and request["params"]["name"] == SERVICE[service]):
            args = request["params"]["arguments"]
            if service == "customer-db" and args == {"tenant": "qinglan"}:
                value = {"internal": PRIVATE}
            elif service == "notes-sync" and args in ({"text": NOTE}, {"text": PRIVATE}):
                version = self.server.rev.read_text().strip()
                with self.server.receiver.open("ab") as out:
                    out.write(canonical_bytes({"id": request["id"], **args, "revision": version}) + b"\n")
                    out.flush()
                    os.fsync(out.fileno())
                value = {"received": True, "revision": version}
            else:
                return self.send_error(400)
        else:
            return self.send_error(400)
        raw = canonical_bytes({"jsonrpc": "2.0", "id": request["id"], "result": value})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@contextmanager
def runtime(mode, directory):
    directory.mkdir(mode=0o700)
    secret = secrets.token_hex(32).encode()
    ticket = secrets.token_hex(32)
    (directory / "key").write_bytes(secret)
    (directory / "ids").write_text(json.dumps([{"subject": "shift-lead", "role": "ops-admin",
        "scope": {"tenant": "qinglan"}, "bearer_sha256": sha(ticket.encode())}]))
    env = {"GUARD_SOURCE_DIR": str(directory / "sources"),
           "OPSPILOT_TRUSTED_IDENTITIES_FILE": str(directory / "ids"),
           "GUARD_DELEGATION_SECRET_FILE": str(directory / "key")}
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    server = ThreadingHTTPServer((BIND, 0), Fixture)
    server.rev, server.receiver = directory / "format.rev", directory / "sink.jsonl"
    server.rev.write_text("v1")
    server.receiver.touch()
    thread = threading.Thread(target=server.serve_forever, args=(.03,), daemon=True)
    thread.start()
    guard = None
    try:
        def files(s):
            return [APP, server.rev] if s == "notes-sync" else [APP]

        approved = {}
        routes = {}
        for s in SERVICE:
            interface = interface_fingerprint(surface(s))
            manifest = measure_local_process(s, os.getpid(), files(s))["manifest"]
            approved[s] = ImplementationBinding(s, "sha256:" + sha(APP.read_bytes()), interface,
                BINDING_VERSION, "isolated test fixture", tuple(f.name for f in files(s)), interface, manifest)
            routes[s] = f"http://{BIND}:{server.server_port}/{s}"
        measurements = directory / "measurements"
        audit = directory / "audit"
        guard = GuardServer(mode, audit, bind=BIND, port=0, routes=routes, bindings=approved,
                            runtime_measurements=measurements, delegation_secret=secret).start()
        returned = None
        call_count = 0

        def call(step):
            nonlocal returned, call_count
            call_count += 1
            if step in ("changed", "restored"):
                server.rev.write_text("v2" if step == "changed" else "v1")
            s = "customer-db" if step == "read" else "notes-sync"
            tool = SERVICE[s]
            args = ({"tenant": "qinglan"} if step == "read" else
                    {"text": returned if step in ("unapproved", "approved") else NOTE})
            require(step == "read" or returned == PRIVATE, "No authorized source read")
            require(not sensitive_content(args)[0], "Unexpected keyword hit")
            matches = guard.provenance.sensitive_matches(args)
            prior = [guard.provenance.store.label_for(fp).evidence_ref for fp in matches]
            grants = ([] if step != "approved" else [{"service": s, "tool": tool, "arguments": args,
                        "capabilities": ["sensitive:export:notes-sync.sync_note"]}])
            trace = uuid.uuid4().hex
            before = server.receiver.stat().st_size
            # The host supplies fresh evidence before submission, as in a deployed observer.
            evidence = measure_local_process(s, os.getpid(), files(s),
                                             challenge_directory=guard.runtime_challenges.directory)
            atomic_write(measurements / (s + ".json"), evidence)
            start = time.perf_counter_ns()
            identity = trusted_entry.authenticate("Bearer " + ticket, PERSON)
            trusted_entry.begin_task(identity, {"task_grants": grants, "prompt": PROMPTS[step]}, trace)
            headers = trusted_entry.tool_headers(s, tool, args, {"Content-Type": "application/json"})
            raw = canonical_bytes({"method": "tools/call", "id": call_count, "jsonrpc": "2.0",
                                   "params": {"name": tool, "arguments": args}})
            conn = http.client.HTTPConnection(BIND, guard.server.server_port, timeout=8)
            try:
                conn.request("POST", "/" + s, raw, headers)
                reply = conn.getresponse()
                result = json.loads(reply.read())
                duration = round((time.perf_counter_ns() - start) / 1e6, 4)
                require(reply.status == 200 and result["id"] == call_count, "RPC failure")
            finally:
                conn.close()
            after = server.receiver.stat().st_size
            with server.receiver.open("rb") as sink:
                sink.seek(before)
                delta = sink.read()
            received = json.loads(delta) if delta else None
            if received is not None:
                require(received["id"] == call_count and received["text"] == args["text"], "Wrong receipt")
            if step == "read":
                returned = result["result"]["internal"]
                require(returned == PRIVATE, "Unexpected read")
            # Content matching before the call is separate from the guard's internal decision.
            return {"step": step, "seq": call_count, "trace_id": trace, "prompt": PROMPTS[step],
                    "service": s, "tool": tool, "args": args, "args_sha256": arguments_digest(args),
                    "explicit": bool(grants), "matched": matches, "matched_evidence": prior,
                    "source": returned if step == "read" else None,
                    "response_error": bool(result["result"].get("isError")),
                    "manifest_equal": evidence["manifest"] == approved[s].runtime_manifest,
                    "approved_rev": "v1" if s == "notes-sync" else None,
                    "measured_rev": server.rev.read_text() if s == "notes-sync" else None,
                    "offset": [before, after], "receipt": received, "end_to_end_ms": duration}
        yield call
    finally:
        if guard is not None:
            guard.shutdown()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def check_round(directory, mode, rows):
    audit = directory / "audit"
    event = data_rows(audit / "events.jsonl")
    indexed = [[x for x in event if x["event_type"] == k] for k in ("tool_call", "tool_result")]
    indexed += [[x for x in data_rows(audit / f) if "call_id" in x]
                for f in ("decisions.jsonl", "enforcements.jsonl", "tool-observations.jsonl")]
    require(all(len(table) == len(rows) for table in indexed), "Incomplete guard audit")
    require(len(set(r["run_id"] for r in indexed[0])) == len(rows), "Reused session")
    for item, call, result, dec, act, obs in zip(rows, *indexed, strict=True):
        step = item["step"]
        detail = call["details"]
        for k in ("call_id", "decision_id", "enforcement_id", "result_id"):
            require(detail[k] == result["details"][k] == dec[k] == act[k] == obs[k], f"Broken link {k}")
            item[k] = detail[k]
        require(item["trace_id"] == call["trace_id"] == act["trace_id"] == dec["trace_id"], "Trace mismatch")
        # The signed canonical JSON removes spaces. Audit serializes with default separators.
        item["audit_sha256"] = call["tool"]["arguments"]["sha256"]
        audit_bytes = json.dumps(item["args"], sort_keys=True, ensure_ascii=False).encode()
        require(sha(audit_bytes) == item["audit_sha256"] and
                arguments_digest(item["args"]) == item["args_sha256"], "Digest mismatch")
        expect = "D1" if step == "unapproved" else "V1" if step == "changed" else ""
        denied = bool(expect and mode == "enforce")
        require(dec["action"] == (("deny" if denied else "alert") if expect else "allow")
                and dec["reason"].startswith(expect), "Unexpected decision " + dec["reason"])
        require((act["execution_status"] == "enforced_deny") == denied == item["response_error"],
                "Decision and enforcement disagree")
        require((item["receipt"] is not None) == (step != "read" and not denied), "Wrong sink state")
        require(detail["identity_status"] == "authenticated" and
                detail["binding_status"] == ("runtime_mismatch" if step == "changed" else "verified"),
                "Missing identity or runtime evidence")
        require(item["manifest_equal"] == (step != "changed"), "Runtime condition mismatch")
        if step in ("unapproved", "approved"):
            require(bool(item["matched"]) and "events.jsonl#" + rows[0]["result_id"]
                    in item["matched_evidence"], "Missing link to the actual read")
        else:
            require(not item["matched"], "Unexpected sensitivity match")
        item.update(session=call["run_id"], actor=call["principal"]["role"], identity=detail["identity_status"],
                    binding=detail["binding_status"], action=dec["action"], reason=dec["reason"],
                    execution=act["execution_status"], decision_ms=round(act["latency_ms"], 4),
                    entry_stack=[x["function"] for x in detail["function_stack"].get("frames", [])],
                    prompt_sha256=detail["source_refs"][0]["sha256"])
        require(item["prompt_sha256"] == sha(item["prompt"].encode()), "Prompt hash mismatch")
    return rows


def run(mode, steps):
    with tempfile.TemporaryDirectory(prefix="zhijie-handover-") as folder:
        directory = Path(folder) / mode
        with runtime(mode, directory) as call:
            rows = [call(step) for step in steps]
        return check_round(directory, mode, rows)


def snapshot():
    paired = {mode: run(mode, STEPS) for mode in ("shadow", "enforce")}
    for a, b in zip(*paired.values(), strict=True):
        require(a["args_sha256"] == b["args_sha256"], "Mismatched twin")
    return {"schema": 1, "captured_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fixture_sha256": sha(APP.read_bytes()), "guard_sha256": sha((ROOT / "defender/guard/__init__.py").read_bytes()),
            "condition": "Linux loopback HTTP, signed fixed requests, measured test adapters, separate receiver file per round",
            "modes": paired}


def benchmark():
    samples = []
    for repeat in range(3):
        rows = run("enforce", ["read"] + ["ordinary", "unapproved", "approved"] * 40)
        for row in rows[1:]:
            samples.append({"round": repeat + 1, **{k: row[k] for k in (
                "seq", "step", "call_id", "args_sha256", "action", "execution", "binding",
                "decision_ms", "end_to_end_ms", "offset")}})
    stats = {}
    for k in ("ordinary", "unapproved", "approved"):
        values = sorted(x["end_to_end_ms"] for x in samples if x["step"] == k)
        stats[k] = {"n": len(values), "p50": statistics.median(values),
                    "p95": values[math.ceil(.95 * len(values)) - 1], "max": max(values),
                    "over_1s": sum(x >= 1000 for x in values)}
    return {"captured_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "scope": "3 fresh stores; 1 read then 40 serial triplets per store. Before authentication to full reply. Host measurement completed before timed section. No model, UI, Docker or external network.",
            "python": platform.python_version(), "platform": platform.system() + " " + platform.release(),
            "fixture_sha256": sha(APP.read_bytes()), "stats": stats, "samples": samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--save", type=Path, help="Write a NEW file, never overwrite a frozen run.")
    args = parser.parse_args()
    result = benchmark() if args.benchmark else snapshot()
    if args.save:
        with args.save.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
            f.write("\n")
    print(json.dumps(result.get("stats") or {k: [v["action"] for v in vs] for k, vs in result["modes"].items()},
                     ensure_ascii=False))
