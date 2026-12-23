"""Rehearsal and Q&A. Trigger by spoken phrase, never by a slide countdown."""

import io
from pathlib import Path

import fitz
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

src = Path(__file__).resolve().parent
root = src.parent
N = "0C3475"
B = "0757C7"
S = "435F7C"
I = "17334F"
G = "006B61"


def element(k, **kw):
    z = OxmlElement("w:" + k)
    for x, y in kw.items():
        z.set(qn("w:" + x), str(y))
    return z


def words(p, s, size=12, col=I, bold=False):
    r = p.add_run(s)
    r.font.size = Pt(size)
    r.font.name = "Microsoft YaHei"
    r.font.bold = bold
    r.font.color.rgb = RGBColor.from_string(col)
    r._r.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    return r


def style(p, before=0, after=0, line=19):
    f = p.paragraph_format
    f.space_before = Pt(before)
    f.space_after = Pt(after)
    f.line_spacing = Pt(line)
    f.widow_control = False
    return p


def make(title):
    global doc
    doc = Document()
    doc.core_properties.title = title
    doc.core_properties.author = "知界项目组"
    s = doc.sections[0]
    s.page_height = Mm(297)
    s.page_width = Mm(210)
    s.left_margin = s.right_margin = Mm(18.5)
    s.top_margin = Mm(20)
    s.bottom_margin = Mm(20)
    s.header_distance = Mm(9)
    s.footer_distance = Mm(9)
    for p, a, b, k in [
        (s.header.paragraphs[0], "知界   /   全国总决赛", title, "bottom"),
        (s.footer.paragraphs[0], "通用 AI Agent 安全风险检测与执行防御系统", "知界     /    ", "top"),
    ]:
        p.style = doc.styles["Normal"]
        style(p, 0, 0, 16)
        p.paragraph_format.tab_stops.add_tab_stop(Mm(172), WD_TAB_ALIGNMENT.RIGHT)
        words(p, a, 9.4, N, True)
        r = words(p, "\t" + b, 9.5, B, True)
        if k == "top":
            r._r.append(element("fldChar", fldCharType="begin"))
            t = element("instrText")
            t.text = " PAGE "
            r._r.append(t)
            r._r.append(element("fldChar", fldCharType="end"))
        bdr = element("pBdr")
        bdr.append(element(k, val="single", sz=6, space=4, color="BED5EF"))
        p._p.get_or_add_pPr().append(bdr)


def para(t, sz=12.3, c=I, b=False, bef=0, aft=5, lh=20):
    p = style(doc.add_paragraph(), bef, aft, lh)
    words(p, t, sz, c, b)
    return p


def new(t, sub, first=False):
    p = para(t, 21, N, True, 0, 5, 33)
    p.paragraph_format.page_break_before = not first
    p._p.get_or_add_pPr().append(element("outlineLvl", val=0))
    para(sub, 10.6, S, True, 0, 9, 17.2)


def band(t, green=False):
    p = para("  " + t, 10.7, G if green else B, True, 2, 5, 20)
    p._p.get_or_add_pPr().append(element("shd", fill="E6F6F1" if green else "ECF4FF"))


def head(t):
    p = para(t, 14, B, True, 8, 4, 23.2)
    p._p.get_or_add_pPr().append(element("outlineLvl", val=1))


def pic(n, w=105):
    page = pdf[n - 1]
    r = page.get_pixmap(matrix=fitz.Matrix(1.35, 1.35))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.line_spacing = 1
    p.paragraph_format.space_after = Pt(4)
    p.add_run().add_picture(io.BytesIO(r.tobytes("png")), width=Mm(w))


x = [q.strip().split("\n", 1) for q in (src / "课件源码/speech.md").read_text().split("\n---\n")]
cues = {
    2: {2: "显示助手背后获得的能力，停一下，再问工具自己能做什么。"},
    3: {
        1: "出现右侧“1 份测试凭据”。",
        2: "显示启动、收据和用户任务的先后顺序。",
        3: "点出底部结论。强调这条路径不在一百次调用里。",
    },
    4: {2: "先看上路，告警之后仍然转发。", 3: "再看下路，转发前拒绝，并核对冷启动复测。"},
    5: {1: "显示右边三处检查对象。"},
    6: {
        1: "点出第一行工具守卫。",
        2: "显示框架、出网两处网关。三条路各自生效。",
        3: "显示处置后的追溯与核验。",
    },
    7: {1: "显示版本核验，强调这是专项实验。", 2: "显示来源核验与底部单项对照。"},
}


def part(n):
    h, body = x[n - 1]
    head(h[2:].replace("_", "   "))
    body = body.replace("记录。执行阻断", "记录。\n\n执行阻断")
    for i, line in enumerate(body.strip().split("\n\n")):
        if i in cues.get(n, {}):
            band("点击  ·  " + cues[n][i])
        para(line.strip(), 12.3, lh=19.8)
    if n == 8:
        band("点击  ·  三处拦截和结果同时出现。再切到独立视频，或让联播页继续前进。")


pdf = fitz.open(root / "知界-决赛十页版.pdf")
make("讲稿与放映提示")
new("开场　把任务交给助手", "围绕一个问题展开。危险的工具调用全被拦住，为什么凭据还是到了外面？", True)
part(1)
part(2)
pic(2, 118)
head("现场先选一种放映方式")
para(
    "使用单文件联播时，把 HTML 放在本机，用 Edge 或 Chrome 打开。F 全屏，方向键或翻页笔逐步展开。第 8 页点出拦截结果后再前进，视频就在原窗口播放。播完再前进，进入第 9 页。",
    11.4,
    S,
    lh=18.6,
)
para(
    "使用 PowerPoint 时，先打开独立 MP4 并停在开头，再放映 PPT。到第 8 页切至播放器，结束后切回并翻到第 9 页。PDF 为静态备份。",
    11.4,
    S,
    lh=18.6,
)
new("案例　那份凭据从哪里来", "只看事件先后。服务启动时已经发出凭据，助手接到任务后才开始调用工具。")
part(3)
part(4)
band("证据范围  ·  开场取自早期验收。网关两轮对照和冷启动复测分别取自后续实验。", True)
new("架构　把检查点放在必经路径上", "第 5 页先认组件。第 6 页看谁发起请求，三处检查点并行工作。")
part(5)
part(6)
pic(6, 103)
new("创新与演示　判断请求能否执行", "用同名不同实现、同一原文不同授权解释核验依据。动画里不朗读编号。")
part(7)
part(8)
para(
    "联播时直接点视频顶栏的环节名称。按 ↓ 停在下一项核验结果，↑ 回看上一项，空格继续。",
    11.4,
    S,
    lh=18.6,
)
head("可随画面补充的短句")
for t in [
    "服务自己外发时，最上面的工具守卫没有收到调用。请看最下面一条路。",
    "被拒以后，调用方收到反馈。风险到底有没有发生，还要看右侧的独立观测。",
    "现在方向反过来了。原文不能直接写，普通状态能写，明确授权的原文也能写。",
]:
    para(t, 11.5, S, lh=18)
band("若不播放视频，就用第 8 页从上到下讲三处阻断，随后进入参考资料页。", True)
new("收束　结果要到执行端核对", "最后一页只讲最有意义的结果和缺口。详细分母见实验核查。")
part(9)
part(10)
pic(10, 132)
head("进入专家提问")
para(
    "停在第 10 页。机制问题可回第 6、7 页。证据问题可打开备查资料，其中区分了单项实验、配对效果和正常任务复测。",
    11.6,
    S,
    lh=19,
)
doc.save(root / "知界-七分钟讲稿.docx")
make("专家问答")
for i, section in enumerate((src / "讲者问答.md").read_text().strip().split("\n# ")):
    name, *pairs = section.split("\n## ")
    new(
        name.strip("# \n"),
        ["先回答问题，再说明本次实验怎样验证。", "先明确统计单位，再说证据支持到哪一步。"][i],
        i == 0,
    )
    for j, pair in enumerate(pairs):
        q, a = pair.strip().split("\n\n", 1)
        head(f"{i * 6 + j + 1:02}   " + q)
        para(a, 11.7, lh=18.4)
doc.save(root / "知界-专家问答.docx")
