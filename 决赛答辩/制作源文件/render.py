"""Reopen in Impress, inspect imported transitions and render fully revealed PDF."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid
import uno
from com.sun.star.beans import PropertyValue


def prop(k, v):
    p=PropertyValue()
    p.Name=k
    p.Value=v
    return p


def children(n):
    if not hasattr(n,"createEnumeration"):
        return
    items=n.createEnumeration()
    while items.hasMoreElements():
        yield items.nextElement()


def native(n):
    details={}
    for entry in getattr(n,"UserData",[]):
        if entry.Name in ("node-type","preset-id","preset-sub-type"):
            details[entry.Name]=str(entry.Value)
    if hasattr(n,"Target") and n.Target:
        target=n.Target
        details["shape"]=getattr(target,"Name","paragraph")
    for field in ("AttributeName","Duration","Transition","Mode"):
        if hasattr(n,field):details[field]=str(getattr(n,field))
    details["children"]=[native(x) for x in children(n)]
    return details


def load(args, desktop):
    src=Path(args.input).resolve()
    pdf=Path(args.output).resolve()
    doc=desktop.loadComponentFromURL(src.as_uri(),"_blank",0,
         (prop("Hidden",True),prop("ReadOnly",True),prop("MacroExecutionMode",0),prop("UpdateDocMode",0)))
    if doc is None:raise RuntimeError("Impress could not read "+str(src))
    try:
        if src.suffix.lower()==".docx":
            doc.storeToURL(pdf.as_uri(),(prop("FilterName","writer_pdf_Export"),prop("Overwrite",True)))
            print(f"Writer opened {src.name}, {pdf}")
            return
        report=[]
        for page in doc.DrawPages:
            tree=native(page.getAnimationNode())
            report.append({"name":page.Name,"visible":page.Visible,"animation":tree})
            if not page.Visible:page.Visible=True  # in-memory PDF view only
        if args.tree:
            Path(args.tree).write_text(json.dumps(report,ensure_ascii=False,indent=2))
        filters=(prop("ExportHiddenSlides", True),prop("UseLosslessCompression", True),
                 prop("ReduceImageResolution", False),prop("ExportNotesPages", False))
        doc.storeToURL(pdf.as_uri(),(prop("FilterName","impress_pdf_Export"),prop("Overwrite", True),
                       prop("FilterData",uno.Any("[]com.sun.star.beans.PropertyValue",filters))))
        print(f"Impress opened {len(report)} slides, {sum(p['visible'] for p in report)} visible. {pdf}")
    finally:
        doc.close(True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--soffice",default="soffice")
    p.add_argument("--tree")
    args=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="zhijie-render-") as tmp:
        pipe="pipe,name=zj"+uuid.uuid4().hex+";urp;"
        display_args=[] if load.__name__=="play" else ["--headless"]
        proc=subprocess.Popen([args.soffice, "-env:UserInstallation="+Path(tmp).as_uri(),
                 *display_args,"--norestore","--nologo","--accept="+pipe+"StarOffice.ComponentContext"])
        desktop=None
        try:
            base=uno.getComponentContext()
            resolver=base.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver",base)
            for _ in range(160):
                try:
                    ctx=resolver.resolve("uno:"+pipe+"StarOffice.ComponentContext")
                    break
                except Exception:
                    time.sleep(.15)
            else: raise TimeoutError("Impress did not start.")
            desktop=ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop",ctx)
            load(args,desktop)
        finally:
            if desktop: desktop.terminate()
            try:proc.wait(timeout=7)
            except subprocess.TimeoutExpired:proc.terminate()

if __name__=="__main__":
    main()
