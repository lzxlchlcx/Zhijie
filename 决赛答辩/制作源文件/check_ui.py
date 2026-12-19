"""Browser regression check for the file-only viewer and optional loopback worker."""
from pathlib import Path
import argparse
import json
import subprocess
import sys
import tempfile
from playwright.sync_api import sync_playwright

p=argparse.ArgumentParser()
p.add_argument("--live",action="store_true")
p.add_argument("--out",type=Path,required=True)
p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
args=p.parse_args()
OUT=args.out
OUT.mkdir(exist_ok=True,parents=True)
demo=args.root/"演示系统"
with sync_playwright() as runner:
    browser=runner.chromium.launch()
    errors=[]
    ui=browser.new_page(viewport={"width":1440,"height":900},accept_downloads=True)
    ui.on("pageerror",lambda e: errors.append(str(e)))
    ui.on("console",lambda msg: errors.append(msg.text) if msg.type=="error" and "favicon" not in msg.text else None)
    ui.set_default_timeout(5000)
    def shot(name):
        ui.wait_for_timeout(460)
        ui.screenshot(path=str(OUT/(name+".png")),full_page=True)
    try:
        ui.goto((args.root/"知界-离线交班演示.html").resolve().as_uri())
        ui.click('[data-step="6"]')
        assert "拒绝派发" in ui.inner_text("#compare") and "写入 86 B" in ui.inner_text("#compare")
        assert not ui.evaluate('performance.getEntriesByType("resource").filter(x=>!x.name.startsWith("data:")).length')
        ui.goto((demo/"index.html").resolve().as_uri())
        assert "归档回放" in ui.inner_text("#mode")
        shot("entry")
        ui.click("#play")
        ui.wait_for_timeout(370)
        ui.keyboard.press("Space")
        assert "继续" not in ui.inner_text("#play") and "暂停" not in ui.inner_text("#play")
        ui.keyboard.press("ArrowRight")
        assert "存指纹" in ui.inner_text("#mode")
        ui.click('[data-step="6"]')
        assert "拒绝派发" in ui.inner_text("#compare")
        shot("receipt")
        ui.click("#evidence")
        assert "调用号" in ui.inner_text("#panel")
        ui.click('#panel [data-trace="shadow"]')
        with ui.expect_download() as info:
            ui.click("#download")
        assert json.loads(info.value.path().read_text())["modes"]["shadow"][1]["receipt"]
        shot("audit")
        ui.keyboard.press("Escape")
        for w,h in [(1920,1080),(1440,900),(1366,768),(1280,720),(1024,768),(390,844)]:
            ui.set_viewport_size({"width":w,"height":h})
            for i in range(1,6):
                ui.keyboard.press(str(i))
                ui.evaluate("document.activeElement.blur()")
                text=ui.inner_text("#compare")
                assert ("拒绝派发" in text)==(i in (1,4))
                assert ("未进入" in ui.inner_text("#checks"))==(i==4)
                assert ui.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(w,i)
                y=ui.locator(".player").bounding_box()
                assert w<=1000 or y["height"]+y["y"]<=h, ("CLIP",w,i,y)
                if i==1 and w in (1280,390,1920):shot(f"story-{w}")
            ui.click('nav [data-tab="matrix"]')
            for cell in ("100","110","111","101","001","011","010","000","100"):
                ui.click(f'button[data-matrix="{cell}"]')
                code="V1" if cell[2]=="1" else "D1" if cell=="100" else "R5"
                assert code in ui.inner_text('.outcome')
                assert ("3 / 3" in ui.inner_text('.outcome'))==(code=="R5")
                assert ui.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),("matrix",w,cell)
            if w==1280:shot("matrix")
            ui.click('[data-proof="100"]')
            assert ui.inner_text("#panel").count("执行号")==3
            ui.keyboard.press("Escape")
            ui.click('nav [data-tab="inventory"]')
            for k in [0,1]:
                ui.click(f'[data-asset="{k}"]')
                ui.click(f'[data-assoc="{k},2"]')
                assert ("第 11 行" in ui.inner_text('#inventory'))==bool(k)
                if w==1280 and k==0:shot("asset")
                assert ui.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),("inventory",w)
            ui.click('nav [data-tab="tests"]')
            assert '111 / 111' in ui.inner_text("#tests")
            if w==1280:shot("experiments")
            assert ui.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),("tests",w)
            ui.click('nav [data-tab="story"]')
        ui.set_viewport_size({"width":1366,"height":768})
        ui.click("#reset")
        ui.select_option("#rate","2")
        ui.click("#play")
        ui.wait_for_function("document.querySelector('#mode').innerText.includes('7 / 7')",timeout=17000)
        assert "拒绝派发" in ui.inner_text("#compare")
        ui.click("#reset")
        assert "1 / 7" in ui.inner_text("#mode")
        if args.live:
            srv=subprocess.Popen([sys.executable,"-B",str(demo/"serve.py"),"--port","0"],stdout=subprocess.PIPE,text=True)
            try:
                url=srv.stdout.readline().split()[1]
                ui.goto(url)
                assert ui.request.get(url+"trial.py").status==404
                assert ui.request.post(url+"trial").status==403
                ui.click("#run")
                ui.locator("#mode .local").wait_for(timeout=48000)
                ui.click('[data-step="6"]')
                assert "拒绝派发" in ui.inner_text("#compare")
                assert ui.evaluate("current().call_id!==window.RECORDS.demo.modes.enforce[1].call_id")
                ui.reload()
                assert "归档回放" in ui.inner_text("#mode")
            finally:
                srv.terminate()
                srv.wait(timeout=5)
        assert not errors,errors
        print("Browser",browser.version, "checks passed. Live:",args.live)
    finally:
        if errors:print(errors)
        browser.close()
