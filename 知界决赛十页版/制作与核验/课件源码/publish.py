"""Refresh document properties, index titles and the embedded thumbnail."""

import json
import os
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import fitz
from lxml import etree as E

here = Path(__file__).resolve().parent
w = Path(os.environ["ZW"])
out = here.parents[1]
names = json.loads((here / "titles.json").read_text())
with ZipFile(w / "exports/final.pptx") as z:
    files = {k: z.read(k) for k in z.namelist()}


def write(key, x):
    files[key] = E.tostring(x, encoding="utf-8", xml_declaration=True, standalone=True)


for i, title in enumerate(names, 1):
    key = f"ppt/slides/slide{i}.xml"
    s = E.fromstring(files[key])
    s.attrib.pop("show", None)
    s.find("{*}cSld").set("name", title)
    write(key, s)
k = "docProps/app.xml"
x = E.fromstring(files[k])
for n, num in [("Slides", 10), ("Notes", 10), ("HiddenSlides", 0)]:
    x.find("{*}" + n).text = str(num)
x.findall("./{*}HeadingPairs/{*}vector/{*}variant/{*}i4")[-1].text = "10"
v = x.find("./{*}TitlesOfParts/{*}vector")
for el in list(v)[1:]:
    v.remove(el)
for t in names:
    E.SubElement(v, v[0].tag).text = t
v.set("size", str(len(v)))
write(k, x)
k = "docProps/core.xml"
x = E.fromstring(files[k])
x.find("{*}keywords").text = "智能体安全, 多边界防御, 组件出网, 任务授权, 执行核验"
write(k, x)
if len(sys.argv) > 1:
    pdf = fitz.open(sys.argv[1])
    s = pdf[0].get_pixmap(matrix=fitz.Matrix(479.99 / pdf[0].rect.width, 270 / pdf[0].rect.height))
    files["docProps/thumbnail.jpeg"] = s.tobytes("jpeg", jpg_quality=91)
with ZipFile(out / "知界-决赛十页版.pptx", "w", ZIP_DEFLATED) as z:
    for k, b in files.items():
        z.writestr(k, b)
