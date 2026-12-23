"""Exercise actual manual transitions inside a private Xvfb only."""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import render
from PIL import ImageChops, ImageGrab


def test(desk):
    assert os.environ["DISPLAY"].startswith(":") and "xvfb-run." in os.environ.get("XAUTHORITY", "")
    temp = Path(sys.argv[1])
    report = []
    deck = render.root / "知界-决赛十页版.pptx"
    doc = render.read(desk, deck, False)
    play = doc.Presentation
    try:
        play.IsFullScreen = False
        play.IsAutomatic = False
        time.sleep(1)
        play.start()
        for i in range(90):
            if play.isRunning():
                break
            time.sleep(0.1)
        time.sleep(3)
        ctrl = play.getController()
        last = None
        builds = json.loads((temp / "tree.json").read_text())
        for i, data in enumerate(builds, 1):
            for n, name in enumerate(["initial"] + data["builds"]):
                if last:
                    ctrl.gotoNextEffect()
                    time.sleep(0.89)
                actual = ctrl.getCurrentSlideIndex() + 1
                image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
                assert image.size == (1920, 1080)
                screen = image.crop((0, 116, 1595, 1012))
                screen.save(temp / f"show-{i}-{n}.png")
                bounds = ImageChops.difference(last, screen).getbbox() if last else None
                assert actual == i and (last is None or bounds), (i, actual, name)
                report.append(
                    dict(
                        page=i,
                        build=n,
                        group=name,
                        diff_box=bounds,
                        pixel_sha256=hashlib.sha256(screen.tobytes()).hexdigest(),
                    )
                )
                last = screen
        assert len(report) == len({v["pixel_sha256"] for v in report}) == 23
        assert ctrl.getNextSlideIndex() == -1
        (temp / "show.json").write_text(
            json.dumps(
                dict(
                    platform="Impress / isolated Xvfb",
                    manual=True,
                    deck=hashlib.sha256(deck.read_bytes()).hexdigest(),
                    states=report,
                    ends_on=10,
                ),
                indent=2,
            )
            + "\n"
        )
        print("manual steps passed", len(report))
    finally:
        if play.isRunning():
            play.end()
        doc.close(True)


render.main(test, False)
