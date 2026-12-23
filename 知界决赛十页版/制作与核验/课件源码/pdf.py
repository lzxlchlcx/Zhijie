import json
import sys
from pathlib import Path

import fitz
from PIL import Image

here = Path(__file__).resolve().parent
root = here.parents[1]
base = Path(sys.argv[1])
titles = json.loads((here / "titles.json").read_text())
pdf = fitz.open(base / "level3.pdf")
assert len(pdf) == len(titles) == 10
pdf.set_toc([[1, "%02d  %s" % (i, t), i] for i, t in enumerate(titles, 1)])
pdf.set_metadata(
    {
        "title": "知界 · 通用 AI Agent 安全风险检测与执行防御系统",
        "author": "知界项目组",
        "subject": "全国总决赛 · 十页答辩",
    }
)
pdf.save(root / "知界-决赛十页版.pdf", garbage=4, deflate=True)
c = Image.new("RGB", (1620, 5 * 460 + 9), "#D7E4F3")
for j, p in enumerate(pdf):
    r = p.get_pixmap(matrix=fitz.Matrix(796 / p.rect.width, 448 / p.rect.height))
    im = Image.frombytes("RGB", (r.width, r.height), r.samples)
    im.save(base / f"p{j + 1}.png")
    c.paste(im, (9 + 806 * (j % 2), 9 + 460 * (j // 2)))
c.save(root / "预览/全十页.jpg", quality=93, subsampling=0)
print("10 slides and 10 bookmarks")
