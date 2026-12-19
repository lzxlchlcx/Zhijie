"""Rebuild all in-document destinations directly from slide shape hyperlinks.

Some Impress exports omit backward links carried by hidden slides. The PDF
must be self-contained and usable even when only the PDF viewer is available.
"""
import sys
import fitz
import json
import zipfile
from lxml import etree as ET
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
src=ROOT/"知界-全国总决赛答辩.pptx"
pdf=src.with_suffix(".pdf")
target=pdf.with_suffix(".tmp.pdf")
meta=json.loads((ROOT/"制作源文件/页面索引.json").read_text())
with fitz.open(pdf) as doc,zipfile.ZipFile(src) as package:
    toc=[]
    annotations=0
    for i,page in enumerate(doc,1):
        if i in (1,23):
            toc.append([1,"主讲  ·  14 分 30 秒" if i==1 else "备答  ·  索引与十个问题",i])
        toc.append([2,f"{i:02d}   "+meta[i-1]["title"],i])
        for old in page.get_links():
            page.delete_link(old)
        rels=ET.fromstring(package.read(f"ppt/slides/_rels/slide{i}.xml.rels"))
        urls={el.get("Id"):el.get("Target") for el in rels if el.get("Type","").endswith("/slide")}
        root=ET.fromstring(package.read(f"ppt/slides/slide{i}.xml"))
        for element in root.iterfind(".//{*}hlinkClick"):
            rid=element.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            number=int(Path(urls[rid]).stem.removeprefix("slide"))
            shape=element.getparent().getparent().getparent()
            assert shape.getparent().tag.endswith("}spTree")
            tr=shape.find("{*}spPr/{*}xfrm")
            def coord(tag,k):
                return int(tr.find("{*}"+tag).get(k))/12700
            x=coord("off","x");y=coord("off","y")
            rect=fitz.Rect(x,y,x+coord("ext","cx"),y+coord("ext","cy"))
            page.insert_link({"kind":fitz.LINK_GOTO, "page":number-1,"from":rect,"to":fitz.Point(0,0)})
            annotations+=1
    doc.set_toc(toc,collapse=1)
    props=doc.metadata
    props.update(title="知界 · 全国总决赛答辩",author="知界",subject="AI 智能体安全风险检测与执行防御")
    doc.set_metadata(props)
    doc.save(target,garbage=4,deflate=True)
target.replace(pdf)
print("PDF",annotations,"internal links")
