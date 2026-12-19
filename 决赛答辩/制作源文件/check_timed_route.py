"""Playwright timing check with the offline HTML, by default in real time.
No microphone, recording or playback. This test evaluates the control path only.
"""
import argparse
import csv
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

cli=argparse.ArgumentParser()
cli.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
cli.add_argument("--output",type=Path,required=True)
cli.add_argument("--virtual",action="store_true",help="Use an explicitly simulated browser clock for fast regression only")
args=cli.parse_args()
file=(args.root/"答辩手册/计时排练.html").resolve()
report={"file_sha256":hashlib.sha256(file.read_bytes()).hexdigest(),
        "method":"14:30 automated route B, offline rehearsal HTML in a Chromium tab",
        "start_utc":datetime.now(timezone.utc).isoformat(),"human_narration":False,
        "steps":[],"success":False}
report["clock"]="Playwright virtual" if args.virtual else "real monotonic"
if args.virtual:
    report["method"]="Simulated route B timeline for fast regression, not a wall-time measurement"
def write_progress():
    tmp=args.output.with_suffix(".partial.json")
    tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(args.output)

with sync_playwright() as run:
    browser=run.chromium.launch()
    report["browser"]=browser.version
    page=browser.new_page(viewport={"width":1366,"height":768},accept_downloads=True)
    if args.virtual:
        anchor=datetime.now(timezone.utc)
        page.clock.install(time=anchor)
        page.clock.pause_at(anchor+timedelta(seconds=2))
    page.set_default_timeout(7000)
    errors=[]
    page.on("pageerror",lambda exc:errors.append(str(exc)))
    page.on("request",lambda r:errors.append(r.url[:100]) if r.url.startswith(("http:","https:")) else None)
    def at(second):
        left=second-page.evaluate("clock()")
        if left>0:
            if args.virtual:
                page.clock.run_for(round(left*1000))
            else:page.wait_for_timeout(1000*left)
    def stamp(second,event):
        t=round(page.evaluate("clock()"),3)
        report["steps"].append({"plan_s":second,"actual_s":t,"event":event})
        write_progress()
        print(t,event,flush=True)
    def demo():
        page.click("#switch")
        work=page.frame_locator("#demoFrame")
        work.locator("#mode").wait_for()
        assert "归档回放" in work.locator("#mode").inner_text()
        stamp(510,"enter offline handover")
        at(522)
        page.keyboard.press("r")
        page.keyboard.press("Space")
        assert "暂停" in work.locator("#play").inner_text()
        stamp(522,"reset and play at 1x")
        at(550)
        assert "7 / 7" in work.locator("#mode").inner_text()
        compare=work.locator("#compare").inner_text()
        assert "拒绝派发" in compare and "写入 86 B" in compare
        work.locator("#evidence").click()
        assert "读取结果号" in work.locator("#panel").inner_text()
        stamp(550,"compare receipts and open evidence")
        at(558)
        work.locator("#detail").evaluate("d=>d.scrollTop=d.scrollHeight")
        assert work.locator("#detail").evaluate("d=>d.scrollTop>0")
        stamp(558,"scroll to receiver")
        at(570)
        page.keyboard.press("Escape")
        work.locator("#panel").wait_for(state="hidden")
        for sec,n in [(570,2),(579,3),(590,4),(600,5),(610,1)]:
            at(sec)
            page.keyboard.press(str(n))
            text=work.locator("#compare").inner_text()
            assert ("拒绝派发" in text)==(n in (1,4))
            assert ("未进入" in work.locator("#checks").inner_text())==(n==4)
            stamp(sec,"select scene "+str(n))
        at(630)
        page.click("#skip")
        assert page.input_value("#page")=="16" and page.evaluate("since!==null")
        stamp(630,"skip to slide 16")
    try:
        page.goto(file.as_uri())
        steps=page.evaluate("plan.map(s=>[s.page,s.step,s.at])")
        page.click("#start")
        for i,(n,j,t) in enumerate(steps):
            if 14<=n<=15 or n==13 and j:continue
            at(t)
            if i and (n,j)!=(16,0):page.keyboard.press("ArrowRight")
            assert page.evaluate("pos")==i
            page.locator("#slide").evaluate("x=>x.decode()")
            stamp(t,f"slide {n} build {j}")
            if (n,j)==(13,0):demo()
        at(870)
        page.keyboard.press("ArrowRight")
        assert page.evaluate("ended") and "暂停 0 次" in page.inner_text("#result")
        stamp(870,"stop on slide 22")
        with page.expect_download() as info:page.click("#save")
        with open(info.value.path(),encoding="utf-8-sig") as raw:rows=list(csv.DictReader(raw))
        assert rows[-1]["计划秒"]=="870" and rows[-1]["事件"]=="结束"
        report["elapsed_s"]=float(rows[-1]["累计秒"])
        report["max_event_offset_s"]=round(max(abs(q["actual_s"]-q["plan_s"]) for q in report["steps"]),3)
        report["csv_rows"]=len(rows)
        assert not errors,errors
        assert abs(report["elapsed_s"]-870)<2
        assert report["max_event_offset_s"]<2
        report["success"]=True
    finally:
        write_progress()
        browser.close()
