"""Generate slide states from native editable groups. No video or external viewer needed."""
import argparse
import base64
import json
from pathlib import Path
import fitz
from design import Page,fresh,BASE,SECS,MAIN
import slides

parser=argparse.ArgumentParser()
parser.add_argument("directory",type=Path)
parser.add_argument("--html",action="store_true")
args=parser.parse_args()
folder=args.directory
folder.mkdir(exist_ok=True,parents=True)
source=json.loads((BASE/"制作源文件/页面索引.json").read_text())
def build():
    deck=fresh()
    states=[]
    for n,m in enumerate(source[:MAIN],1):
        pieces=[(0,"翻至本页",m["intro"])]
        pieces += [(s, m["timeline"][j]["name"],text) for j,(s,text) in enumerate(m["cues"])]
        for j,(sec,label,speech) in enumerate(pieces):
            page=Page(deck,n,m)
            slides.__dict__[f"s{n:02d}"](page)
            assert [name for _,name in page.builds]==[q["name"] for q in m["timeline"]]
            remove={i for i,_ in page.builds[j:]}
            for element in list(page.S):
                if element.shape_id in remove:
                    element._element.getparent().remove(element._element)
            final=j==len(pieces)-1
            state={"page":n,"step":j, "count":len(pieces)-1,"at":sum(SECS[:n-1])+sec,"title":m["title"],
                "instruction":label,"speech":speech,"link":m["next"] if final else "",
                "live":m["live"] if n==13 and j==0 else None}
            states.append(state)
    deck.save(folder/"states.pptx")
    (folder/"states.json").write_text(json.dumps(states,ensure_ascii=False,indent=2)+"\n")
    print(len(states),"discrete visible states")

def release():
    states=json.loads((folder/"states.json").read_text())
    with fitz.open(folder/"states.pdf") as proof,fitz.open(BASE/"知界-全国总决赛答辩.pdf") as full:
        assert len(proof)==len(states)==67
        for i,(page,state) in enumerate(zip(proof,states)):
            if state["count"]==state["step"]:
                assert page.get_text()==full[state["page"]-1].get_text(),state["page"]
            image=page.get_pixmap(matrix=fitz.Matrix(1.45,1.45),alpha=False).tobytes("jpeg",jpg_quality=88)
            state["src"]="data:image/jpeg;base64,"+base64.b64encode(image).decode()
    data=json.dumps(states,ensure_ascii=False,separators=(",",":")).replace("</","<\\/")
    demo=json.dumps((BASE/"知界-离线交班演示.html").read_text(),ensure_ascii=False).replace("</","<\\/")
    html=(Path(__file__).parent/"rehearse.html").read_text().replace("__BUILDS__",data).replace("__DEMO__",demo)
    out=BASE/"答辩手册/计时排练.html"
    out.write_text(html,encoding="utf-8")
    print(out,out.stat().st_size)
if args.html:release()
else:build()
