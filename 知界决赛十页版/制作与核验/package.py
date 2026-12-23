"""Assemble only portable, reviewed outputs and verify each archive entry."""

import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
stamp = root / "SHA256SUMS.txt"
archive = root / "知界-十页现场包.zip"


def digest(f):
    return sha256(f.read_bytes()).hexdigest()


tests = json.loads((root / "核查/交付验证.json").read_text())
assert tests["status"] == "passed"
for path, expected in tests["files"].items():
    assert digest(root / path) == expected, path
files = [root / "README.md"] + [root / rel for rel in tests["files"]]
for folder, extensions in [("图示", [".svg"]), ("预览", [".jpg"]), ("核查", [".md", ".json"])]:
    files.extend(p for p in (root / folder).iterdir() if p.is_file() and p.suffix in extensions)
items = {p.relative_to(root).as_posix(): p for p in sorted(files)}
assert len(items) == len(files)
sums = {rel: digest(p) for rel, p in items.items()}
stamp.write_text("".join(f"{h}  {rel}\n" for rel, h in sums.items()))
items[stamp.name] = stamp
with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=6) as z:
    for rel, p in items.items():
        z.write(p, root.name + "/" + rel)
with ZipFile(archive) as z:
    assert not z.testzip() and len(z.namelist()) == len(items)
    for rel, path in items.items():
        assert z.read(root.name + "/" + rel) == path.read_bytes()
print(archive.name, len(items), "verified files", archive.stat().st_size, "bytes")
