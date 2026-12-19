"""End-to-end check of the deliverable files. Optional --tree: imported Impress timing tree."""
import argparse
import hashlib
import io
import json
import math
import re
import zipfile
from pathlib import Path
import fitz
from lxml import etree as E

parser=argparse.ArgumentParser()
parser.add_argument("--tree",type=Path)
parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
parser.add_argument("--write",action="store_true")
args=parser.parse_args()
base=args.root
pages=json.loads((base/"制作源文件/页面索引.json").read_text())
ppt=base/"知界-全国总决赛答辩.pptx"
stats={"slides":0,"main":0,"manual_builds":0,"all_notes":0,"pdf_pages":0,"internal_links":0,
    "presentation_media":[],"external_targets":0,"live_shapes":0,"chart_workbooks":0,
    "speaker_seconds":0,"narration_characters":0,"timing_imported":0}
trees=json.loads(args.tree.read_text()) if args.tree else None

def need(x,detail):
    if not x:raise AssertionError(detail)

def names(node):
    if node.get("AttributeName")=="Visibility":
        return [node["shape"]]
    return [s for child in node.get("children",[]) for s in names(child)]

def clean(x):
    return re.sub(r"\s","",x)

def parts(z,depth=0):
    need(z.testzip() is None,"corrupt zip")
    for f in z.namelist():
        data=z.read(f)
        need(not re.search(r'\.(mp4|avi|webm|mov|mkv|wmv|mpg|m4[av]|mp3|wav|aac|gif|vba|bin)$',f,re.I)
             or f=="ppt/printerSettings/printerSettings1.bin",f)
        if f.endswith(".xlsx"):
            stats["chart_workbooks"]+=1
            with zipfile.ZipFile(io.BytesIO(data)) as z2:parts(z2,depth+1)
        if "/media/" in f:
            stats["presentation_media"].append(f)
            need(data.startswith(b"\x89PNG\r\n\x1a\n"),f)
        if f.endswith((".xml",".rels")):
            root=E.fromstring(data)
            if f.endswith(".rels"):
                for rel in root:
                    need(rel.get("TargetMode")!="External","unexpected external link "+f)
                    need(not rel.get("Type","").endswith(("/video","/audio","/media","/oleObject")),f)
            forbidden={"video","audio","videoFile","audioFile","quickTimeFile","media","wavAudioFile"}
            need(not any(E.QName(el).localname in forbidden for el in root.iter() if isinstance(el.tag,str)),f)

def mmss(n):
    return f"{n//60:02d}:{n%60:02d}"

def inspect_cpu(z):
    books=[n for n in z.namelist() if n.endswith(".xlsx")]
    need(len(books)==1,"CPU workbook count")
    data=json.loads((base/"实验核查/核查汇总.json").read_bytes())["G"]["container_cpu"]["samples"]
    with zipfile.ZipFile(io.BytesIO(z.read(books[0]))) as book:
        sheet=E.fromstring(book.read("xl/worksheets/sheet1.xml"))
        rows=sheet.findall(".//{*}row")[1:]
        need(len(rows)==len(data)==18,"CPU sample count")
        for n,(row,val) in enumerate(zip(rows,data,strict=True),2):
            cell={c.get("r"):float(c.find("{*}v").text) for c in row if c.get("t")!="s"}
            need(abs(cell["B"+str(n)]-val)<1e-7 and cell["C"+str(n)]==5,("CPU chart row",n))
    return len(rows)

def inspect_ppt():
    with zipfile.ZipFile(ppt) as z, fitz.open(ppt.with_suffix(".pdf")) as pdf:
        parts(z)
        pre=E.fromstring(z.read("ppt/presentation.xml"))
        size=pre.find("{*}sldSz")
        need(int(size.get("cx"))*9==int(size.get("cy"))*16,"screen ratio")
        count=len(pre.find("{*}sldIdLst"))
        need(count==len(pages)==len(pdf)==33,"page count")
        need(len(pdf.get_toc())==35,"bookmarks")
        stats["slides"]=count
        stats["pdf_pages"]=len(pdf)
        for i,(m,rendered) in enumerate(zip(pages,pdf,strict=True),1):
            root=E.fromstring(z.read(f"ppt/slides/slide{i}.xml"))
            note=E.fromstring(z.read(f"ppt/notesSlides/notesSlide{i}.xml"))
            plain=clean("".join(t.text or "" for t in note.iterfind(".//{*}t")))
            need(all(clean(s) in plain for s in m["notes"]),("note",i))
            stats["all_notes"]+=1
            need((root.get("show","1")!="0")== (i<=22),("visibility",i))
            ids={s.get("id"):s.get("name") for s in root.iterfind(".//{*}cNvPr")}
            need(len(ids)==len(root.findall(".//{*}cNvPr")),("shape id",i))
            stats["live_shapes"]+=len([s for s in root.iterfind(".//{*}sp")])
            clicks=[e for e in root.iterfind(".//{*}cTn") if e.get("nodeType")=="clickEffect"]
            need(len(clicks)==len(m["timeline"]),("click count",i))
            need(not root.findall(".//{*}transition[@advTm]"),"timed advance")
            for k,(step,e) in enumerate(zip(m["timeline"],clicks,strict=True)):
                targets={q.get("spid") for q in e.iterfind(".//{*}spTgt")}
                need(targets == {str(step["shape_id"])} and ids[str(step["shape_id"])]==step["name"],("broken sequence",i,k))
                need(e.get("presetClass")=="entr" and e.find(".//{*}animEffect").get("transition")=="in",("missing entrance",i))
                need(e.find(".//{*}strVal").get("val")=="visible",("show",i))
                stats["manual_builds"]+=1
            if trees:
                need(trees[i-1]["visible"]==(i<=22),("import visibility",i))
                actual=names(trees[i-1]["animation"])
                need(actual==[step["name"] for step in m["timeline"]],("unexpected imported groups",i,actual))
                stats["timing_imported"]+=len(actual)
            if i<=22:
                stats["main"]+=1
                s=stats["speaker_seconds"]
                duration=int(re.search(r"共 (\d+) 秒",m["time"])[1])
                need(mmss(s)+"–"+mmss(s+duration) in m["time"],("time",i))
                times=[0]+[x["time"] for x in m["timeline"]]+[duration]
                need(times==sorted(set(times)),("click times",i))
                stats["speaker_seconds"]+=duration
                words=m["intro"]+"".join(a for _,a in m["cues"])+m["next"]
                stats["narration_characters"]+=len(re.sub(r"[^0-9a-zA-Z\u4e00-\u9fa5]","",words))
            rtxt=clean(rendered.get_text())
            need(clean(m["title"]) in rtxt,("missing rendered title",i))
            need("\ufffd" not in rtxt and "\x00" not in rtxt,("glyph",i))
            for part in root.iterfind(".//{*}t"):
                if part.text and len(clean(part.text))>=3:
                    need(clean(part.text) in rtxt or clean(part.text) in clean(rendered.get_text(sort=True)),("render text",i,part.text))
            for x0,y0,x1,y1,*_ in rendered.get_text("words"):
                need(x0>-1 and x1<=962 and y0>=-1 and y1<=541,("outside",i,x0,x1,y0,y1))
            links=rendered.get_links()
            expected=({16} if i==13 else {23} if i==22 or i>23 else {22,*range(24,34)} if i==23 else set())
            actual={int(d["page"])+(0 if isinstance(d["page"],str) else 1) for d in links}
            need(actual==expected,("navigation",i,actual))
            stats["internal_links"]+=len(links)
        need(stats["speaker_seconds"]==870 and stats["manual_builds"]==45,stats)
        need(len(stats["presentation_media"])==3,stats)
        need(stats["chart_workbooks"]==1,"chart data")
        stats["verified_cpu_points"]=inspect_cpu(z)
    with zipfile.ZipFile(base/"图示素材/技术图解-可编辑.pptx") as album:
        n=len(E.fromstring(album.read("ppt/presentation.xml")).find("{*}sldIdLst"))
        need(n==20 and inspect_cpu(album)==18,"figure deck")
        stats["diagram_slides"]=n


def inspect_docs():
    which=base/"答辩手册"
    for title,page_count in (("15分钟答辩讲稿",14),("评委问答",5),("报告指标补充说明",2)):
        docx=which/(title+".docx")
        with zipfile.ZipFile(docx) as z:
            need(z.testzip() is None,title)
            raw=E.fromstring(z.read("word/document.xml"))
            words=[x.text for x in raw.iterfind(".//{*}t") if x.text]
        with fitz.open(docx.with_suffix(".pdf")) as pdf:
            stats[title+"页数"]=len(pdf)
            combined=clean("".join(p.get_text() for p in pdf))
            need(all(clean(t) in combined for t in words if len(clean(t))>1),("handout text",title,
                [t[:35] for t in words if len(clean(t))>1 and clean(t) not in combined][:3]))
            need(len(pdf)==page_count,("pagination",title,len(pdf)))
            if title.startswith("15"):
                need(combined.count("/点击")==45,("instructions",combined.count("/点击")))
                for i,m in enumerate(pages[:MAIN]):
                    text=clean(pdf[1+i//2].get_text())
                    need(clean(m["intro"]) in text and clean(m["next"]) in text,("pair",i+1))

MAIN=22
inspect_ppt()
inspect_docs()
stats["sha256"]={str(f.relative_to(base)):hashlib.sha256(f.read_bytes()).hexdigest()
                 for f in sorted(base.rglob("*")) if f.suffix in (".docx",".pptx",".html",".pdf")}
print(json.dumps({k:v for k,v in stats.items() if k!="sha256"},ensure_ascii=False))
if args.write:
    (base/"审阅与验收/结构验收.json").write_text(json.dumps(stats,indent=2,ensure_ascii=False)+"\n")
