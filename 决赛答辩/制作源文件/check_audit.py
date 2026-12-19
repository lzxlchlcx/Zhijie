"""Exercise offline evidence exploration and confirm no HTTP(S) fetches."""
from pathlib import Path
import argparse
from playwright.sync_api import sync_playwright

cmd=argparse.ArgumentParser()
cmd.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
cmd.add_argument("--out",type=Path,required=True)
args=cmd.parse_args()
args.out.mkdir(parents=True,exist_ok=True)
with sync_playwright() as runner:
    browser=runner.chromium.launch()
    ui=browser.new_page(viewport={"width":1366,"height":768})
    errors=[]
    ui.on("pageerror",lambda e:errors.append(str(e)))
    ui.on("request",lambda r:errors.append(r.url[:110]) if r.url.startswith(("http:","https:")) else None)
    ui.set_default_timeout(5000)
    ui.goto((args.root/"实验核查/逐项查证.html").resolve().as_uri())
    def shot(name,save=True):
        if save:ui.screenshot(path=str(args.out/("lookup-"+name+".png")),full_page=True)
        assert ui.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),name
    try:
        assert ui.locator("[data-pair]").count()==80
        assert ui.locator(".absent").count()==11
        assert ui.evaluate("pairs.every((r,i)=>{openPair(i);return document.querySelector('#detail').innerText.includes(r.id)})")
        assert ui.evaluate("data.traces.every(r=>{openTrace(r);return document.querySelector('#detail').innerText.includes(r.execution.row.trace_id)})")
        for w,h in [(1366,768),(1280,720),(390,844),(1920,1080),(1024,768)]:
            ui.set_viewport_size({"width":w,"height":h})
            ui.click('[data-tab="pair"]')
            ui.click("#counter")
            assert "不能" in ui.inner_text("#detail") or "无法证明" in ui.inner_text("#detail")
            shot(f"pair-{w}",w in (390,1366))
            ui.click('[data-tab="business"]')
            assert "5,120" in ui.inner_text("#total") and "6,376" in ui.inner_text("#detail")
            ui.select_option("#filter","B-OPS")
            assert "1,282" in ui.inner_text("#total")
            ui.click("#next")
            ui.click("[data-k='10'] button")
            ident=ui.evaluate("list[10][0]")
            assert ident in ui.inner_text("#detail")
            ui.fill("#search",ident)
            assert ui.evaluate("list.length")==1
            shot(f"biz-{w}",w==1366)
            ui.fill("#search","zzzz")
            assert "没有匹配记录" in ui.inner_text("#rows")
            ui.click('[data-tab="timing"]')
            assert "6.56%" in ui.inner_text("main")
            ui.click('[data-cpu="0"]')
            assert "1.620625%" in ui.inner_text("#sample")
            ui.click("#apply")
            assert "778.09" in ui.inner_text('#latency')
            ui.click("#reply")
            assert "809.20" in ui.inner_text('#latency')
            ui.click('[data-cpu="10"]')
            ui.click('[data-peak="1"]')
            assert "576.85" in ui.inner_text("#latency")
            ui.click('[data-peak="3"]')
            shot(f"time-{w}",w in (1366,390))
            ui.click("#gotoTrace")
            assert "809.20" in ui.inner_text("#detail")
            assert ui.evaluate("list.length")==1
            ui.locator("#detail details summary").first.click()
            assert "line_sha256" in ui.inner_text("#detail")
            ui.locator("#detail details summary").first.click()
            shot(f"trace-{w}",w in (1366,390))
            ui.fill("#search","")
            assert ui.evaluate("list.length")==429
            for k,n in [("V1",12),("D1",123),("F1",120),("E2",120),("I",48),("J",381),("guard",177)]:
                ui.select_option("#filter",k)
                assert ui.evaluate("list.length")==n,k
            ui.click("#sources")
            assert ui.locator("#sourceList td code").count()==11
            ui.keyboard.press("Escape")
        assert not errors,errors
        print("Offline lookup OK",browser.version,"80 pairs, 429 traces, 18 CPU points, 5 sizes")
    finally:
        if errors:print(errors[:5])
        browser.close()
