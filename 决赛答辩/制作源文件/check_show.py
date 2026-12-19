"""Exercise the real Impress presenter in a dedicated virtual display.

Invoke only inside a fresh private Xvfb at 1440x810. Captures only the test
area of that isolated virtual display. The delivered report contains hashes,
never a screen recording. LibreOffice and Python UNO are required.
"""
import hashlib
import json
import os
from pathlib import Path
import time
import uno
import render

def trial_links(ctrl,report):
    """Exercise only the isolated Xvfb slide window. Source positions are in points."""
    import ctypes as C
    report["clicks"]=[]
    lib=C.CDLL('libX11.so.6')
    test=C.CDLL('libXtst.so.6')
    lib.XOpenDisplay.restype=C.c_void_p
    display=C.c_void_p(lib.XOpenDisplay(None))
    def click(x,y,number):
        start=ctrl.getCurrentSlideIndex()+1
        test.XTestFakeMotionEvent(display,0,round(x/960*1119),115+round(y/540*629),0)
        lib.XFlush(display)
        time.sleep(.18)
        for down in [1,0]:
            test.XTestFakeButtonEvent(display,1,down,0)
            lib.XFlush(display)
            time.sleep(.13)
        time.sleep(.7)
        actual=ctrl.getCurrentSlideIndex()+1
        report["clicks"].append({"from":start,"at_pt":[x,y],"target":number,"actual":actual})
        if actual!=number: raise ValueError(('navigation',number,actual))
    ctrl.gotoSlideIndex(12)
    time.sleep(1)
    click(772,518,16)
    ctrl.gotoSlideIndex(21)
    time.sleep(1)
    click(760,518,23)
    for column in (168,422):
        for n in range(10):
            click(column+n//5*455,180+n%5*65,n+24)
            click(763,518,23)
    click(764,518,22)
    lib.XCloseDisplay(display)


def play(args,desktop):
    if not os.environ.get("DISPLAY","").startswith(":") or "xvfb-run" not in os.environ.get("XAUTHORITY",""):
        raise RuntimeError("Dedicated xvfb-run required")
    from PIL import ImageGrab
    src=Path(args.input).resolve()
    meta=json.loads((src.parent/"制作源文件/页面索引.json").read_text())
    doc=desktop.loadComponentFromURL(src.as_uri(),"_blank",0,
            (render.prop("Hidden",False),render.prop("ReadOnly",True),
             render.prop("MacroExecutionMode",0),render.prop("UpdateDocMode",0)))
    player=doc.Presentation
    report=dict(sha256=hashlib.sha256(src.read_bytes()).hexdigest(),viewer="LibreOffice Impress · Xvfb 1440×810",
                method="Manual advance commands via XSlideShowController; visual change hashes cover the virtual test window only",
                steps=[],success=False)
    out=Path(args.output)
    def checkpoint():
        tmp=out.with_suffix(".partial.json")
        tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        tmp.replace(out)
    try:
        player.IsFullScreen=False
        player.IsAutomatic=False
        player.start()
        for i in range(90):
            if player.isRunning():break
            time.sleep(.1)
        ctrl=player.getController()
        assert ctrl is not None
        time.sleep(4)
        expected=[(i,j) for i,p in enumerate(meta[:22],1) for j in range(len(p["timeline"])+1)]
        paced=os.getenv("ZJ_PACED")=="1"
        report["paced"]=paced
        report["human_narration"]=False
        if paced and os.getenv("ZJ_TEST_LINKS")=="1":
            raise ValueError("Use separate runs for real-time delivery and hyperlink checks")
        start=time.monotonic()
        for k,(i,j) in enumerate(expected):
            m=meta[i-1]
            target_time=int(m['time'].split("–")[0][-2:])+int(m['time'].split("–")[0][-5:-3])*60
            if j:target_time+=m['timeline'][j-1]['time']
            if paced: time.sleep(max(0,start+target_time-time.monotonic()))
            trigger=round(time.monotonic()-start,3)
            if k:
                ctrl.gotoNextEffect()
                time.sleep(.90)
            actual=ctrl.getCurrentSlideIndex()+1
            assert actual==i,(i,j,actual)
            screen=ImageGrab.grab(bbox=(0,115,1119,744),xdisplay=os.environ["DISPLAY"])
            digest=hashlib.sha256(screen.tobytes()).hexdigest()
            if k:
                assert digest!=report["steps"][-1]["pixels_sha256"],("unchanged display",i,j)
            report["steps"].append({"slide":actual,"build":j,"plan_s":target_time,"command_s":trigger,"pixels_sha256":digest})
            checkpoint()
            if j==0:print("Slide",actual,flush=True)
        report["next_after_main"]=ctrl.getNextSlideIndex()
        if paced:time.sleep(max(0,start+870-time.monotonic()))
        report["main_end_s"]=round(time.monotonic()-start,3)
        report["main_complete"]=len(report["steps"])==67
        checkpoint()
        assert report["next_after_main"]==-1
        assert len({item["pixels_sha256"] for item in report["steps"]})==67
        if paced:
            assert 870<=report["main_end_s"]<872
            assert max(abs(q["command_s"]-q["plan_s"]) for q in report["steps"])<2
        physical=ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
        if physical.size!=(1440,810): raise ValueError("Use isolated Xvfb at 1440x810")
        if os.getenv("ZJ_TEST_LINKS")=="1":
            trial_links(ctrl,report)
            assert len(report["clicks"])==43
        report["success"]=len(report["steps"])==67
    finally:
        checkpoint()
        if player.isRunning():player.end()
        doc.close(True)

if __name__=="__main__":
    render.load=play
    render.main()
