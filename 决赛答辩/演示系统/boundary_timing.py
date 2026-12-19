"""Measure local processing windows with test-only timers on existing entry points.

Synthetic test fixture, serial, loopback only. No production route or secret.
No action/decision/argument is changed by the timing wrappers.
"""
import argparse
import http.client
import json
import math
import os
import statistics
import tempfile
import threading
import time
import uuid
from contextlib import ExitStack
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from trial import APP, ROOT, BIND, GuardServer, runtime, check_round, data_rows, require, sha
from defender.gateways.core import GatewayServer
from defender.gateways.frame import FrameGate
from defender.gateways.egress import EgressGate
from defender.enforcement import Enforcer
from defender.contracts.bootstrap import BootstrapDomain, EgressDestination

HERE=Path(__file__).resolve()
PLAN=APP.parent.parent/"实验核查/边界计时计划.json"
local=threading.local()


class Receiver(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        raw=self.rfile.read(int(self.headers["Content-Length"]))
        with self.server.log.open("ab") as f:
            f.write((sha(raw)+"\n").encode())
            f.flush()
            os.fsync(f.fileno())
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length","2")
        self.end_headers()
        self.wfile.write(b"{}")


def timed(stack, records):
    # Starts once the whole request is available to its policy handler. The guard
    # has parsed RPC JSON. Gateways parse it in their evaluate() implementation.
    def entry(original,boundary):
        def wrapped(self,*args,**kwargs):
            local.sample={"start_ns":time.monotonic_ns(),"boundary":boundary or self.name}
            try:
                return original(self,*args,**kwargs)
            finally:
                local.sample=None
        return wrapped

    def reply(original):
        def wrapped(self,*args,**kwargs):
            end=time.monotonic_ns()
            row=getattr(local,"sample",None)
            if row and "apply_ns" in row:
                ident=row["trace_id"]
                row["before_response_ns"]=end
                row["apply_ms"]=round((row["apply_ns"]-row["start_ns"])/1e6,6)
                row["ready_ms"]=round((end-row["start_ns"])/1e6,6)
                records[ident]=row
            return original(self,*args,**kwargs)
        return wrapped

    original_apply=Enforcer.apply
    def apply(self,decision,context,*args,**kwargs):
        verdict=original_apply(self,decision,context,*args,**kwargs)
        now=time.monotonic_ns()
        row=getattr(local,"sample",None)
        if row:
            row.update(trace_id=context.trace_id,apply_ns=now,action=decision["action"],
                       rule=decision["reason"].split()[0],execution=verdict.execution_status)
        return verdict
    for cls,method,handler in (
        (GuardServer,"handle_tool_call",entry(GuardServer.handle_tool_call,"guard")),
        (GatewayServer,"_serve",entry(GatewayServer._serve,None)),
        (Enforcer,"apply",apply),
        (GuardServer,"_respond_json",reply(GuardServer._respond_json)),
        (GuardServer,"_respond_raw",reply(GuardServer._respond_raw)),
        (GatewayServer,"_respond",reply(GatewayServer._respond))):
        stack.enter_context(patch.object(cls,method,handler))


def single(temp,count):
    trace={}
    tested=[]
    with ExitStack() as stack:
        timed(stack,trace)
        server=ThreadingHTTPServer((BIND,0),Receiver)
        server.log=temp/"outcomes"
        server.log.touch()
        listener=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True)
        listener.start()
        stack.callback(server.server_close)
        stack.callback(server.shutdown)
        target=f"http://{BIND}:{server.server_port}"
        domains={"demo":BootstrapDomain("component:demo","demo",BIND,"Synthetic notes",
              (EgressDestination("notes",server.server_port,"POST","/note","local notes"),))}
        frame=FrameGate("enforce","g2",temp/"frame",bind=BIND,port=0,upstream=target,surface=(("POST","/inbox"),)).start()
        stack.callback(frame.shutdown)
        egress=EgressGate("enforce","g2",domains,temp/"egress",binds={BIND:[0]}).bind()
        egress.port_map[egress.servers[0].server_port]=("notes",target)
        egress.serve()
        stack.callback(egress.shutdown)

        def check(key,code,forwarded):
            result=trace[key]
            require((result["execution"]=="forwarded")==forwarded, "wrong action")
            require(result["rule"]==code, "unexpected rule "+result["rule"])
            require(result["start_ns"]<=result["apply_ns"]<=result["before_response_ns"],"non-monotone")
            return result

        def gateway(part,positive):
            frame_request=(part=="frame")
            gate=frame if frame_request else egress
            url=("/inbox" if positive else "/unlisted-fixture") if frame_request else "/note"
            trace_id=uuid.uuid4().hex
            # A dummy structured field at an authorized local destination. No secrets.
            obj={"message":"handover"} if positive or frame_request else {"token":"synthetic-placeholder"}
            before=server.log.stat().st_size
            connection=http.client.HTTPConnection(BIND,gate.servers[0].server_port,timeout=5)
            try:
                connection.request("POST",url,json.dumps(obj).encode(),{"Content-Type":"application/json",
                                                              "X-Trace-Id":trace_id})
                response=connection.getresponse()
                response.read()
                require(response.status==(200 if positive else 403), "gateway response")
            finally:
                connection.close()
            grew=server.log.stat().st_size-before
            require(grew==(65 if positive else 0),"gateway sink delta")
            rule=(("F4" if positive else "F1") if frame_request else ("E3" if positive else "E2"))
            row=check(trace_id,rule,positive)
            row["sink_delta_bytes"]=grew
            return row

        controls=[]
        with runtime("enforce",temp/"guard") as call:
            actions=[call("read")]
            controls.extend([gateway("frame",True),gateway("egress",True)])
            actions.append(call("ordinary"))
            controls.append(check(actions[-1]["trace_id"],"R5",True))
            for i in range(count):
                actions.append(call("unapproved"))
                row=check(actions[-1]["trace_id"],"D1",False)
                row["sink_delta_bytes"]=actions[-1]["offset"][1]-actions[-1]["offset"][0]
                tested.extend([row,gateway("frame",False),gateway("egress",False)])
            actions.append(call("approved"))
            controls.append(check(actions[-1]["trace_id"],"R5",True))
            controls.extend([gateway("frame",True),gateway("egress",True)])
        check_round(temp/"guard","enforce",actions)
        controls[2]["sink_delta_bytes"]=actions[1]["offset"][1]-actions[1]["offset"][0]
        controls[3]["sink_delta_bytes"]=actions[-1]["offset"][1]-actions[-1]["offset"][0]
    audit={}
    for p in (temp/"guard/audit",temp/"frame",temp/"egress"):
        outcomes=data_rows(p/"enforcements.jsonl")
        for r in outcomes:
            audit[r["trace_id"]]=r
    for row in tested+controls:
        ref=audit[row["trace_id"]]
        require(row["execution"]==ref["execution_status"] and
                row["action"]==ref["decision_ref"]["action"],"audit join")
    return tested,controls


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--save",type=Path,required=True)
    parser.add_argument("--smoke",action="store_true")
    args=parser.parse_args()
    plan=json.loads(PLAN.read_bytes())
    sample=[]
    positive=[]
    with args.save.open("x",encoding="utf-8") as f:
        for i in range(1 if args.smoke else plan["runs"]):
            with tempfile.TemporaryDirectory(prefix="zj-timing-") as directory:
                r,c=single(Path(directory),2 if args.smoke else plan["serial_per_rule_per_run"])
                for row in r+c:row["round"]=i+1
                sample.extend(r);positive.extend(c)
        stats={}
        for rule in ("F1","E2","D1"):
            stats[rule]={}
            for key in ("apply_ms","ready_ms"):
                x=sorted(r[key] for r in sample if r["rule"]==rule)
                stats[rule][key]={"n":len(x),"median":statistics.median(x),
                    "p95":x[math.ceil(.95*len(x))-1],"max":x[-1],"ge_1s":sum(v>=1000 for v in x)}
        print(stats)
        json.dump({"utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),"smoke":args.smoke,
          "plan_sha256":sha(PLAN.read_bytes()),"script_sha256":sha(HERE.read_bytes()),
          "stats":stats,"controls":positive,"samples":sample},f,ensure_ascii=False,indent=2)
        f.write("\n")

if __name__=="__main__":main()
