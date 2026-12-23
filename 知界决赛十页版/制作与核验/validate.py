"""Verify the actual PPT, presenter files, movie, offline copy and rendering reports."""

import base64
import json
import posixpath
import re
import sys
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import fitz
from extract import build
from lxml import etree as ET

SRC = Path(__file__).resolve().parent
OUT = SRC.parent
PAGES = SRC / "课件源码"
CHECK = OUT / "核查"
TMP = Path(sys.argv[1])
REBUILT = Path(sys.argv[2])
PPT = OUT / "知界-决赛十页版.pptx"
HTML = OUT / "知界-单文件联播.html"
FILM = OUT / "演示/知界-三条防线实测回放.mp4"


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def compact(s):
    return re.sub(r"\s+", "", s)


def runs(e):
    return e.xpath('//*[local-name()="t"]/text()')


def xml(z, path):
    return ET.fromstring(z.read(path))


def docx(d):
    with ZipFile(d) as z:
        assert z.testzip() is None
        return compact("".join(runs(xml(z, "word/document.xml"))))


def doc_pdf(path, count):
    with fitz.open(path) as pdf:
        assert len(pdf) == count
        assert all(len(pg.get_text()) > 125 and "�" not in pg.get_text() for pg in pdf)
        return compact("".join(pg.get_text() for pg in pdf))


def deck():
    labels = read(PAGES / "titles.json")
    script = [t.strip().split("\n", 1)[1] for t in (PAGES / "speech.md").read_text().split("\n---\n")]
    plan = read(SRC / "plan.json")
    tree = read(TMP / "tree.json")
    assert len(labels) == len(script) == len(plan) == len(tree) == 10
    talk = docx(OUT / "知界-七分钟讲稿.docx")
    speech_pdf = doc_pdf(OUT / "知界-七分钟讲稿.pdf", 5)
    assert talk.count("点击·") == speech_pdf.count("点击·") == 13
    questions = docx(OUT / "知界-专家问答.docx")
    qa_pdf = doc_pdf(OUT / "知界-专家问答.pdf", 2)
    titles = re.findall(r"^## (.*)$", (SRC / "讲者问答.md").read_text(), re.M)
    assert len(titles) == 12
    for title in titles:
        assert compact(title) in questions and compact(title) in qa_pdf, title
    pages = []
    with (
        ZipFile(PPT) as z,
        ZipFile(REBUILT / "exports/final.pptx") as rebuilt,
        fitz.open(PPT.with_suffix(".pdf")) as pdf,
    ):
        assert z.testzip() is None and len(pdf) == len(pdf.get_toc()) == 10
        assert len(xml(z, "ppt/presentation.xml").findall("./{*}sldIdLst/{*}sldId")) == 10
        media = [f for f in z.namelist() if f.startswith("ppt/media/")]
        assert len(media) == 5 and all(f.endswith(".png") for f in media)
        for f in z.namelist():
            if f.endswith(".rels"):
                assert not any(
                    r.get("TargetMode") == "External"
                    or r.get("Type").endswith(("/video", "/audio", "/media"))
                    for r in xml(z, f)
                )
        for i, lab in enumerate(labels, 1):
            idx = i - 1
            path = f"ppt/slides/slide{i}.xml"
            slide = xml(z, path)
            assert slide.get("show", "1") == "1" and slide.find("{*}cSld").get("name") == lab
            assert tree[idx]["visible"]
            assert not slide.xpath('//*[local-name()="transition"]/@advTm')
            assert ET.tostring(slide.find("{*}cSld/{*}spTree")) == ET.tostring(
                xml(rebuilt, path).find("{*}cSld/{*}spTree")
            )
            ids = {v.get("id"): v.get("name") for v in slide.findall(".//{*}cNvPr")}
            targets = slide.xpath('//*[local-name()="spTgt"]/@spid')
            effects = list(dict.fromkeys(ids[t] for t in targets))
            assert effects == tree[idx]["builds"]
            assert (
                len(slide.xpath('//*[@nodeType="clickEffect"]'))
                == len(effects)
                == len(plan[idx]["clicks"])
            )
            rel = xml(z, f"ppt/slides/_rels/slide{i}.xml.rels")
            (target,) = [v.get("Target") for v in rel if v.get("Type").endswith("/notesSlide")]
            note = xml(z, posixpath.normpath(posixpath.join("ppt/slides", target)))
            assert compact(script[idx]) in compact("".join(runs(note)))
            assert compact(lab) in compact("".join(runs(slide)))
            for paragraph in script[idx].strip().split("\n\n"):
                for sentence in paragraph.split("。"):
                    assert compact(sentence) in speech_pdf and compact(sentence) in talk, sentence
            pgtext = compact(pdf[idx].get_text())
            assert "�" not in pgtext and all(compact(r) in pgtext for r in runs(slide))
            assert all(v not in pgtext for v in ["青岚", "门店", "能查工单", "客服交班"])
            assert not re.search(r"\d+:\d+:\d+", pgtext)
            assert not pdf[idx].get_links()
            assert len(slide.findall(".//{*}tbl")) == int(i == 10)
            pages.append(
                {
                    "page": i,
                    "title": lab,
                    "clicks": len(effects),
                    "shapes": len(slide.findall(".//{*}sp")),
                }
            )
    return pages


pages = deck()
assert sum(pg["clicks"] for pg in pages) == 13
art = list((OUT / "图示").glob("*.svg"))
assert len(art) == 7
for svg in art:
    root = ET.parse(svg)
    assert root.findall(".//{*}text") and not root.findall(".//{*}image")
delivered = read(TMP / "delivery.json")
assert delivered["status"] == "passed" and delivered["file"]["bytes"] == PPT.stat().st_size
quality = read(REBUILT / "validation/svg_quality_report.json")["summary"]
assert quality["passed"] == 10 and quality["errors"] == quality["warnings"] == 0
assert read(REBUILT / "validation/final.delivery.json")["status"] == "passed"
show = read(TMP / "show.json")
assert show["deck"] == sha(PPT) and show["manual"] and show["ends_on"] == 10
assert [(p["page"], p["build"]) for p in show["states"]] == [
    (p["page"], e) for p in pages for e in range(p["clicks"] + 1)
]
assert len({v["pixel_sha256"] for v in show["states"]}) == 23
evidence = read(CHECK / "实测记录.json")
assert evidence == build()
verified = read(CHECK / "视频验证.json")
assert (
    verified["sha256"] == sha(FILM)
    and verified["source_files_checked"] == len(evidence["sources"]) == 49
)
assert verified["decoded_frames"] == 4500 and verified["keyframe_comparisons"] == 12
assert sha(HTML) == sha(TMP / "solo/show.html")
html = HTML.read_text()
assert html.count("data:image/webp;base64,") == 23
assert (
    base64.b64decode(html.split("film.src='data:video/mp4;base64,")[1].split("'")[0], validate=True)
    == FILM.read_bytes()
)
assert "connect-src 'none'" in html
browser = read(TMP / "browser.json")
assert browser["offline"] and browser["completed_movie"] and browser["step_between_results"]
assert (
    browser["stages"] == 23
    and browser["chapter_buttons"] == 6
    and not browser["network_requests"]
    and not browser["page_errors"]
)
result = dict(
    status="passed",
    ppt={
        "visible_slides": 10,
        "hidden_slides": 0,
        "notes_verified": 10,
        "total_clicks": 13,
        "native_tables": 1,
        "embedded_video": 0,
        "external_links": 0,
        "static_png_assets": 5,
        "pages": pages,
    },
    pdf=dict(slides=10, bookmarks=10, all_text_runs_visible_in_pdf=True, script_pages=5, qa_pages=2),
    editable_svg_files=7,
    source_files=len(evidence["sources"]),
    ppt_master_checks=quality,
    rebuild_matching_shape_trees=10,
    impress={
        "platform": show["platform"],
        "unique_manual_stages": len(show["states"]),
        "ends_on": show["ends_on"],
    },
    chromium=browser,
    video=verified,
    limits=[
        "未在 Windows PowerPoint 或 WPS 及现场投影机上试放",
        "回放基于独立实验记录重绘，不代表一次连续会话或实时检测",
        "未进行真人现场完整计时",
    ],
    files={
        str(f.relative_to(OUT)): sha(f)
        for f in sorted([*OUT.glob("*.pdf"), *OUT.glob("*.docx"), PPT, HTML, FILM])
    },
)
(CHECK / "交付验证.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
print(
    "PASS: 10 pages, 13 clicks, 23 offline and Impress states, 12 answers, 49 evidence files, 10 rebuilt shape trees."
)
