import base64
import io
import json
import sys
from pathlib import Path

import fitz
from PIL import Image

here = Path(__file__).resolve().parent
root = here.parents[1]
temp = Path(sys.argv[1])
titles = json.loads((here / "titles.json").read_text())
media = next((root / "演示").glob("*.mp4")).read_bytes()
# Keep the movie navigation and the rendered frames tied to one scene list.
sys.path.insert(0, str(here.parent / "演示源码"))
from movie import scenes, sections

markers = dict(
    chapters=[
        dict(label=name, at=next(v["at"] for v in scenes if v["section"] == i))
        for i, name in enumerate(sections)
    ],
    results=[round(v["end"] - min(0.55, (v["end"] - v["at"]) * 0.14), 3) for v in scenes],
)
levels = [fitz.open(temp / f"level{i}.pdf") for i in range(4)]
pages = []
for j, s in enumerate(json.loads((temp / "tree.json").read_text())):
    count = len(s["builds"])
    prev = 0
    for k in range(count + 1):
        pg = levels[3 if k == count else k][j]
        r = pg.get_pixmap(matrix=fitz.Matrix(1919.99 / pg.rect.width, 1079.99 / pg.rect.height))
        image = Image.frombytes("RGB", (r.width, r.height), r.samples)
        assert image.size == (1920, 1080)
        b = io.BytesIO()
        image.save(b, format="WEBP", quality=95, lossless=(j != 0), method=4)
        pages.append(
            dict(
                n=j + 1,
                j=k,
                steps=count,
                title=titles[j],
                src="data:image/webp;base64," + base64.b64encode(b.getvalue()).decode(),
            )
        )
    if j == 7:
        pages.append(dict(n=0, j=0))
html = (
    (here / "view.html")
    .read_text()
    .replace("__SLIDES__", json.dumps(pages, ensure_ascii=False))
    .replace("__MARKERS__", json.dumps(markers, ensure_ascii=False))
    .replace("__MOVIE__", base64.b64encode(media).decode())
)
(root / "知界-单文件联播.html").write_text(html)
print(len(pages) - 1, "states", len(html))
