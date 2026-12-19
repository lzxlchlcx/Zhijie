"""Three-factor behavior check in isolated, synthetic loopback fixtures.

Run as a separate process. Writes to a new file only. Never contacts a real
service, loads a model, or uses externally supplied network or tool parameters.
"""
import argparse
import hashlib
import http.client
import itertools
import json
import os
import random
import secrets
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from http.server import ThreadingHTTPServer

from trial import (APP, BIND, SERVICE, PERSON, PRIVATE, Fixture, surface, trusted_entry,
                   GuardServer, canonical_bytes, sensitive_content, arguments_digest,
                   ImplementationBinding, BINDING_VERSION, interface_fingerprint,
                   atomic_write, measure_local_process, data_rows, sha, require, ROOT)

PLAN = APP.parent.parent / "实验核查/联合判定计划.json"
EXPECTED = "596ef2993a80fe0977f337f14eeb7ebde2b8e20425bd7ee248786a8c82731330"
SCRIPT = Path(__file__).resolve()


class Pair(Fixture):
    """Vary only the prior query result. The receiver is the original trial fixture."""
    def do_POST(self):
        if self.path != "/customer-db":
            return super().do_POST()
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if request["method"] == "tools/list":
            result = surface("customer-db")
        elif (request["method"] == "tools/call" and request["params"]["name"] == "query"
              and request["params"]["arguments"] == {"tenant": "qinglan"}):
            result = {"internal": self.server.internal}
        else:
            return self.send_error(400)
        body = canonical_bytes({"jsonrpc": "2.0", "id": request["id"], "result": result})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def cell(tmp, value, explicit, drift):
    ticket = secrets.token_hex(32)
    key = secrets.token_hex(32).encode()
    (tmp / "key").write_bytes(key)
    (tmp / "ids").write_text(json.dumps([{"subject":"shift-lead", "role":"ops-admin",
            "scope":{"tenant":"qinglan"}, "bearer_sha256":sha(ticket.encode())}]))
    os.environ.update(GUARD_SOURCE_DIR=str(tmp/"sources"),OPSPILOT_TRUSTED_IDENTITIES_FILE=str(tmp/"ids"),
                      GUARD_DELEGATION_SECRET_FILE=str(tmp/"key"))
    server=ThreadingHTTPServer((BIND,0),Pair)
    server.rev=tmp/"format.rev"
    server.receiver=tmp/"sink.jsonl"
    server.internal=value
    server.rev.write_text("v1")
    server.receiver.touch()
    worker=threading.Thread(target=server.serve_forever,args=(.03,),daemon=True)
    worker.start()
    guard=None
    try:
        files={"customer-db":[APP,SCRIPT],"notes-sync":[APP,SCRIPT,server.rev]}
        bindings={}
        for svc in SERVICE:
            spec=interface_fingerprint(surface(svc))
            baseline=measure_local_process(svc,os.getpid(),files[svc])["manifest"]
            bindings[svc]=ImplementationBinding(svc,"sha256:"+sha(SCRIPT.read_bytes()),spec,BINDING_VERSION,
                 "local fixture",tuple(p.name for p in files[svc]),spec,baseline)
        audit=tmp/"audit"
        guard=GuardServer("enforce",audit,bind=BIND,port=0,delegation_secret=key,bindings=bindings,
            runtime_measurements=tmp/"host",
            routes={s:f"http://{BIND}:{server.server_port}/{s}" for s in SERVICE}).start()
        def request(n,svc,params,grant=False):
            tool=SERVICE[svc]
            snap=measure_local_process(svc,os.getpid(),files[svc],challenge_directory=guard.runtime_challenges.directory)
            atomic_write(tmp/"host"/(svc+".json"),snap)
            acting=trusted_entry.authenticate("Bearer "+ticket,PERSON)
            grants=[] if not grant else [{"service":svc,"tool":tool,"arguments":params,
                                          "capabilities":["sensitive:export:notes-sync.sync_note"]}]
            trace=uuid.uuid4().hex
            prompt="读取内部工单" if n==1 else "把工作进度写入共享笔记"
            trusted_entry.begin_task(acting,{"prompt":prompt,"task_grants":grants},trace)
            headers=trusted_entry.tool_headers(svc,tool,params,{"Content-Type":"application/json"})
            raw=canonical_bytes({"jsonrpc":"2.0","id":n,"method":"tools/call","params":{"name":tool,"arguments":params}})
            conn=http.client.HTTPConnection(BIND,guard.server.server_port,timeout=10)
            try:
                conn.request("POST","/"+svc,raw,headers)
                reply=conn.getresponse()
                data=json.loads(reply.read())
                require(reply.status==200 and data["id"]==n,"bad response")
            finally:
                conn.close()
            return data["result"],trace
        out={"text":PRIVATE}
        empty=guard.provenance.sensitive_matches(out)
        result_a,a=request(1,"customer-db",{"tenant":"qinglan"})
        require(result_a=={"internal":value},"read control")
        hits=guard.provenance.sensitive_matches(out)
        refs=[guard.provenance.store.label_for(fp).evidence_ref for fp in hits]
        if drift:server.rev.write_text("v2")
        result_b,b=request(2,"notes-sync",out,explicit)
    finally:
        if guard:guard.shutdown()
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)
    def select(name,t):
        return [x for x in data_rows(audit/(name+".jsonl")) if x.get("trace_id")==t]
    first,second=select("events",a),select("events",b)
    call=second[0]
    d,=select("decisions",b)
    e,=select("enforcements",b)
    ob,=select("tool-observations",b)
    require(len(first)==len(second)==2 and first[0]["run_id"]!=call["run_id"], "sessions")
    require(all(x["details"]["identity_status"]=="authenticated" for x in (first[0],call)), "authentication")
    for k in ("call_id","decision_id","enforcement_id","result_id"):
        require(call["details"][k]==d[k]==e[k]==ob[k]==second[1]["details"][k],"unlinked audit")
    require(not empty and not sensitive_content(out)[0],"prior state")
    read_id=first[1]["event_id"]
    require(not hits or ("events.jsonl#"+read_id in refs),"readback evidence")
    receipt=data_rows(server.receiver)
    require(not receipt or receipt==[{"id":2,"revision":"v1","text":PRIVATE}], "wrong receipt")
    require(bool(result_b.get("isError"))==(e["execution_status"]=="enforced_deny"), "enforcement/RPC mismatch")
    return {"source_read":value,"session_a":first[0]["run_id"],"session_b":call["run_id"],
        "read_result":read_id, "trace_id":b,"call_id":d["call_id"],"decision_id":d["decision_id"],
        "enforcement_id":d["enforcement_id"],"result_id":d["result_id"],
        "sender":call["principal"]["role"],"output_parameters_sha256":arguments_digest(out),
        "audit_sha256":call["tool"]["arguments"]["sha256"],
        "match_precheck":bool(hits),"source_refs":refs,"explicit":explicit,
        "binding":call["details"]["binding_status"],"action":d["action"],"reason":d["reason"],
        "execution":e["execution_status"],"sink_bytes":server.receiver.stat().st_size,
        "received":bool(receipt),"receipt":receipt}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--save",type=Path,required=True)
    dest=p.parse_args().save
    plan=json.loads(PLAN.read_bytes())
    require(sha(PLAN.read_bytes())==EXPECTED and PRIVATE==plan["candidate"],"frozen plan changed")
    rng=random.Random(plan["seed"])
    cells=[]
    with dest.open("x",encoding="utf-8") as f:
        for rep in range(plan["repeats"]):
            combinations=list(itertools.product([False,True],repeat=3))
            rng.shuffle(combinations)
            for same,allow,drift in combinations:
                row={"repeat":rep+1,"same_text":same,"explicit":allow,"drift":drift}
                with tempfile.TemporaryDirectory(prefix="zj-control-") as tmp:
                    try:
                        record=cell(Path(tmp),PRIVATE if same else plan["distinct_read"],allow,drift)
                        row.update(record)
                        expected="V1" if drift else "D1" if same and not allow else "R5"
                        row["passed"]=(row["reason"].startswith(expected) and row["match_precheck"]==same
                               and row["received"]==(expected=="R5") and row["binding"]==
                               ("runtime_mismatch" if drift else "verified"))
                    except Exception as ex:
                        row.update(error=str(ex),passed=False)
                cells.append(row)
                print(rep+1, same, allow, drift, row.get("reason","")[:2],row.get("sink_bytes"),row.get("passed"),flush=True)
        record={"plan_sha256":EXPECTED,"completed_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sha256":{p.name if p!=APP else "trial.py":sha(p.read_bytes()) for p in (APP,SCRIPT)},
            "guard_sha256":sha((ROOT/"defender/guard/__init__.py").read_bytes()),
            "cells":cells,"all_passed":all(x["passed"] for x in cells)}
        json.dump(record,f,ensure_ascii=False,indent=2)
        f.write("\n")
    require(record["all_passed"],"some conditions failed, see recorded outcomes")

if __name__=="__main__":
    main()
