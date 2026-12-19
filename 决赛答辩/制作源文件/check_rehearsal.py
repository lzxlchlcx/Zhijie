"""Run all speech cues and check offline assets, navigation, clocks and print fallback."""
from pathlib import Path
import argparse
import csv
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser()
p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
p.add_argument("--out",type=Path,required=True)
args=p.parse_args()
args.out.mkdir(exist_ok=True,parents=True)
with sync_playwright() as run:
    b=run.chromium.launch()
    page=b.new_page(viewport={"width":1366,"height":768})
    page.set_default_timeout(6000)
    errors=[]
    page.on("pageerror",lambda ex:errors.append(str(ex)))
    page.goto((args.root/"答辩手册/计时排练.html").resolve().as_uri())
    page.click("#start")
    page.wait_for_timeout(1150)
    page.keyboard.press("Space")
    assert page.inner_text("#time").strip()=="00:01"
    page.click("#reset")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowLeft")
    assert page.evaluate("pos")==0
    n=page.evaluate("plan.length")
    for i in range(n):
        assert page.evaluate("pos")==i
        page.locator("#slide").evaluate("img=>img.decode()")
        assert page.evaluate("document.querySelector('#slide').naturalWidth>=1280")
        if i in (0,29,42):
            page.screenshot(path=str(args.out / f"rehearse-{i}.png"),full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),("width",i)
        assert page.locator("#next").bounding_box()["y"]+50<768,("height",i)
        page.keyboard.press("ArrowRight")
    assert page.evaluate("ended") and n==67
    page.click("#reset")
    page.select_option("#page","13")
    assert page.inner_text("#time").strip()=="08:30"
    page.click("#switch")
    page.frame_locator("#demoFrame").locator("#mode").wait_for()
    page.click("#leave")
    assert page.input_value("#page")=="13"
    page.click("#switch")
    page.frame_locator("#demoFrame").locator("#mode").wait_for()
    page.click("#skip")
    assert page.inner_text("#time").strip()=="10:30"
    page.set_viewport_size({"width":1280,"height":720})
    page.select_option("#page","13")
    page.click("#start")
    page.click("#switch")
    f=page.frame_locator("#demoFrame")
    f.locator("#mode").wait_for()
    assert "归档回放" in f.locator("#mode").inner_text()
    page.wait_for_timeout(180)
    page.keyboard.press("r")
    page.keyboard.press("Space")
    assert "暂停" in f.locator("#play").inner_text()
    f.locator('[data-step="6"]').click()
    assert "拒绝派发" in f.locator("#compare").inner_text()
    page.screenshot(path=str(args.out/"rehearse-route-b.png"))
    f.locator("#evidence").click()
    assert "调用号" in f.locator("#panel").inner_text()
    page.keyboard.press("Escape")
    f.locator("#panel").wait_for(state="hidden")
    for i in (2,3,4,5,1):
        page.keyboard.press(str(i))
        text=f.locator("#compare").inner_text()
        assert ("拒绝派发" in text)==(i in (1,4)),(i,text)
    page.click("#skip")
    assert page.input_value("#page")=="16"
    assert page.evaluate("clock()<540 && since!==null")
    while not page.evaluate("ended"):
        page.keyboard.press("ArrowRight")
    assert "路线 B" in page.inner_text("#result")
    with page.expect_download() as info:
        page.click("#save")
    with open(info.value.path(),encoding="utf-8-sig") as raw:
        rows=list(csv.DictReader(raw))
        assert rows[1]["事件"]=="进入工作台" and rows[2]["事件"]=="演示结束"
        assert rows[-1]["计划秒"]=="870"
    assert not errors,errors
    assert not page.evaluate('performance.getEntriesByType("resource").filter(x=>!x.name.startsWith("data:")).length')
    print("Timing rehearsal passed",n,"states",b.version)
    b.close()
