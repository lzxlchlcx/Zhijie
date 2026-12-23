"""Read-only Impress and Writer rendering using a fresh UNO profile."""

import json
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import uno
from com.sun.star.beans import PropertyValue


def prop(name, value):
    p = PropertyValue()
    p.Name = name
    p.Value = value
    return p


here = Path(__file__).resolve().parent
root = here.parents[1]


def read(desk, src, hidden=True):
    d = desk.loadComponentFromURL(
        src.as_uri(),
        "_blank",
        0,
        (
            prop("Hidden", hidden),
            prop("ReadOnly", True),
            prop("MacroExecutionMode", 0),
            prop("UpdateDocMode", 0),
        ),
    )
    if d is None:
        raise RuntimeError(src)
    return d


def dump(d, pdf, what="impress_pdf_Export"):
    xs = [prop("FilterName", what), prop("Overwrite", True)]
    if what == "impress_pdf_Export":
        xs.append(
            prop(
                "FilterData",
                uno.Any(
                    "[]com.sun.star.beans.PropertyValue",
                    (
                        prop("ExportNotesPages", False),
                        prop("ReduceImageResolution", False),
                        prop("Quality", 98),
                    ),
                ),
            )
        )
    d.storeToURL(pdf.as_uri(), tuple(xs))


def main(fn, headless=True):
    with tempfile.TemporaryDirectory() as path:
        pipe = "pipe,name=zj" + uuid.uuid4().hex + ";urp;"
        proc = subprocess.Popen(
            [
                "soffice",
                "-env:UserInstallation=" + Path(path).as_uri(),
                *(["--headless"] if headless else []),
                "--nologo",
                "--norestore",
                "--accept=" + pipe + "StarOffice.ComponentContext",
            ]
        )
        desk = None
        try:
            u = uno.getComponentContext()
            resolver = u.ServiceManager.createInstanceWithContext(
                "com.sun.star.bridge.UnoUrlResolver", u
            )
            for x in range(120):
                try:
                    ctx = resolver.resolve("uno:" + pipe + "StarOffice.ComponentContext")
                    break
                except Exception:
                    time.sleep(0.15)
            else:
                raise RuntimeError("Impress did not start")
            desk = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
            fn(desk)
        finally:
            if desk:
                desk.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.terminate()


def clicks(o):
    r = []
    if getattr(o, "AttributeName", None) == "Visibility":
        r.append(o.Target.Name)
    if hasattr(o, "createEnumeration"):
        c = o.createEnumeration()
        while c.hasMoreElements():
            r.extend(clicks(c.nextElement()))
    return r


def render(desk):
    src = root / "知界-决赛十页版.pptx"
    out = Path(sys.argv[1]).resolve()
    if "--docs" in sys.argv:
        for f in root.glob("*.docx"):
            if f.name.startswith("~"):
                continue
            doc = read(desk, f)
            dump(doc, f.with_suffix(".pdf"), "writer_pdf_Export")
            doc.close(True)
        return
    seq = json.loads((here / "animations.json").read_text())["slides"]
    data = []
    for level in (3, 0, 1, 2):
        doc = read(desk, src)
        try:
            assert len(doc.DrawPages) == 10
            for i, pg in enumerate(doc.DrawPages, 1):
                desired = list(seq[f"slide_{i:02}"].get("groups", {}))
                if level == 3:
                    got = clicks(pg.getAnimationNode())
                    assert pg.Visible and desired == got, (i, desired, got)
                    data.append({"page": i, "builds": got, "visible": pg.Visible})
                pending = set(desired[level:])
                for shape in list(pg):
                    if shape.Name in pending:
                        pending.remove(shape.Name)
                        pg.remove(shape)
                assert not pending, pending
            dump(doc, out / f"level{level}.pdf")
            print("level", level, flush=True)
        finally:
            doc.close(True)
    (out / "tree.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main(render)
