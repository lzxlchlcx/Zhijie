"""Build the editable deck, editable diagram selection, and speaker metadata."""
import argparse
import json
from pathlib import Path
import slides
from content import PAGES
from design import BASE, fresh, Page

parser=argparse.ArgumentParser()
parser.add_argument("--out",type=Path,default=BASE)
parser.add_argument("--limit",type=int,default=33)
args=parser.parse_args()
out=args.out
out.mkdir(exist_ok=True,parents=True)
DECK="知界-全国总决赛答辩"
pages=[]
deck=fresh()
for i,meta in enumerate(PAGES[:args.limit],1):
    page=Page(deck,i,meta)
    getattr(slides,f"s{i:02d}")(page)
    page.finish()
    pages.append(page)
for page in pages:
    for shape,target in page.links:
        if target<=len(pages):
            shape.click_action.target_slide=pages[target-1].slide
if args.limit==33:
    deck.save(out/(DECK+".pptx"))
else:
    deck.save(out/"test.pptx")
(out/("制作源文件/页面索引.json" if out==BASE else "页面索引.json")).write_text(
    json.dumps([p.meta for p in pages],ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
if args.limit==33:
    album=fresh()
    for n in (2,3,5,6,7,8,9,10,11,12,14,15,16,17,18,19,20,21,27,28):
        page=Page(album,n,PAGES[n-1],album=True)
        getattr(slides,f"s{n:02d}")(page)
        page.slide.notes_slide.notes_text_frame.text=PAGES[n-1]["source"]
    (out/"图示素材").mkdir(exist_ok=True)
    album.save(out/"图示素材/技术图解-可编辑.pptx")
print(len(pages),"pages",sum(len(p.builds) for p in pages),"clicks")
