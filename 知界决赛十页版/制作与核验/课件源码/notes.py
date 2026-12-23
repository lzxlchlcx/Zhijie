import json
import os
import re
from pathlib import Path

here = Path(__file__).resolve().parent
ws = Path(os.environ.get("ZW", here.parent / "模板工作区"))
txt = (here / "speech.md").read_text()
p = txt.strip().split("\n---\n")
assert len(p) == 10
titles = json.loads((here / "titles.json").read_text())
ws.joinpath("notes").mkdir(exist_ok=True)
ws.joinpath("notes", "total.md").write_text(txt)
for i, ch in enumerate(p, 1):
    t, body = ch.strip().split("\n", 1)
    assert t.split("_", 1)[1] == titles[i - 1], t
    (ws / "notes" / f"slide_{i:02}.md").write_text(body.strip() + "\n")
    print(i, len(re.findall("[一-鿿]", body)), end=" / ")
print()
