"""Build the confirmed 10-slide sequence on blanked slide-local canvases."""

import html
import json
import os
import shutil
import sys
from pathlib import Path

import fitz
from lxml import etree as ET

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
ROOT = SRC.parent
sys.path.insert(0, str(SRC))
from design import (
    BLUE,
    EDGE,
    FACE,
    ICE,
    INK,
    LANES,
    MINT,
    NAVY,
    ORANGE,
    PALE,
    RED,
    ROSE,
    TEAL,
    WHITE,
    X0,
    X1,
    XG,
    XT,
    YS,
    S,
    arrow,
    circle,
    gbox,
    icon,
    lane,
    line,
    mid,
    node,
    path,
    rect,
    text,
)

WS = Path(os.environ.get("ZW", SRC / "模板工作区"))
SVG = WS / "authoring-svg-flat"
ILL = WS / "images"
OUT = ROOT / "图示"
D = json.loads((ROOT / "核查/实测记录.json").read_text())
plan = json.loads((SRC / "plan.json").read_text())
SECTIONS = ["应用与风险", "系统设计", "核心创新", "防御演示", "实验验证"]
TITLES = [
    "知界",
    "一句“帮我整理会议纪要”，助手做了什么？",
    "危险调用全部拦住，凭据怎么还会泄露？",
    "笔记服务自己外发，防线就要放到网络出口",
    "一项笔记任务，背后有哪些程序在运行？",
    "谁发起操作，决定知界在哪里拦截",
    "能调用这个工具，就能执行这次操作吗？",
    "三条防线拦住了什么？",
    "研究参考与技术依据",
    "从拦住请求，到验证危害是否消失",
]


def picture(name, x, y, w, h):
    if name == "competition.png":
        return f'<svg x="{x}" y="{y - 3}" width="{w}" height="{w / 3:.3f}" viewBox="0.012 0.085 0.276 0.42" preserveAspectRatio="none" overflow="hidden"><image href="../images/competition.png" x="0" y="0" width="1" height="1" preserveAspectRatio="none"/></svg>'
    return f'<image href="../images/{name}" x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid meet"/>'


bounds = {
    "masthead": (38, 10, 1212, 56),
    "headline": (40, 69, 1198, 70),
    "product": (39, 138, 530, 223),
    "illustration": (596, 23, 671, 680),
    "competition": (54, 32, 615, 66),
    "title": (50, 370, 563, 131),
    "track": (50, 587, 505, 77),
    "request": (44, 150, 1168, 135),
    "task": (43, 286, 1190, 277),
    "registered": (41, 144, 575, 241),
    "receipt": (651, 139, 580, 241),
    "sequence": (42, 392, 1198, 177),
    "network": (43, 136, 1190, 65),
    "egress": (43, 214, 1195, 283),
    "shadow": (641, 282, 588, 139),
    "enforce": (40, 383, 1190, 198),
    "report-figure": (42, 152, 901, 533),
    "read-code": (955, 153, 285, 509),
    "base": (42, 154, 1200, 419),
    "tool-row": (43, 163, 808, 129),
    "parallel": (41, 296, 1200, 263),
    "after": (869, 425, 375, 145),
    "columns": (42, 135, 1196, 137),
    "map": (42, 152, 813, 411),
    "stop-points": (576, 151, 666, 408),
    "why": (41, 140, 1197, 66),
    "scores": (41, 141, 1195, 160),
    "close": (45, 664, 1198, 52),
}
for j, label in enumerate(["task", "version", "origin"]):
    bounds["i-" + label] = (42, 264 + 112 * j, 1203, 111)
bounds["i-origin"] = (42, 488, 1203, 208)
for j in range(3):
    bounds["paper-" + str(j)] = (40 + 405 * j, 213, 393, 363)


def grp(key, body, click=False):
    if click:
        builds.append(key)
    bbox = " ".join(map(str, bounds.get(key, (41, 593, 1199, 99))))
    pieces.append(f'<g id="{key}" data-pptx-bounds="{bbox}">' + body + "</g>")


def start(n):
    global pieces, page, builds
    pieces = []
    page = n
    builds = []
    if n == 1:
        return
    cat = [0, 0, 0, 1, 1, 2, 2, 3, 4, 4][n - 1]
    h = picture("competition.png", 42, 19, 84, 21) + line(139, 20, 139, 41, EDGE, 1.7)
    h += text(152, 37, "“华为杯”第五届中国研究生网络安全创新大赛", 16.1, NAVY, True)
    h += line(44, 61, 1236, 61, EDGE, 1.6)
    for i, x in enumerate([660, 787, 903, 1020, 1136]):
        h += mid(x, 39, SECTIONS[i], 19, BLUE if i == cat else S, i == cat)
        if i == cat:
            h += rect(x - 40, 58, 80, 4, BLUE, 2)
    h += line(1199, 20, 1199, 41, EDGE, 1.8) + mid(1225, 39, f"{n:02}", 20, NAVY, True, "Arial")
    grp("masthead", h)
    grp("headline", text(44, 124, TITLES[n - 1], 39, NAVY, True))


def foot(s, cl=BLUE, bg=ICE, key="conclusion", click=False):
    grp(
        key,
        rect(45, 602, 1190, 79, bg, 8) + rect(45, 602, 6, 79, cl, 2) + text(70, 651, s, 25, cl, True),
        click,
    )


def done():
    name = f"slide_{page:02}"
    target = SVG / (name + ".svg")
    root = ET.parse(target).getroot()
    for e in list(root):
        if e.tag.endswith("}rect") and e.get("width") == "1280":
            continue
        root.remove(e)
    nodes = ET.fromstring(
        ('<svg xmlns="http://www.w3.org/2000/svg">' + "".join(pieces) + "</svg>").encode()
    )
    for child in list(nodes):
        root.append(child)
    target.write_bytes(ET.tostring(root, encoding="UTF-8", xml_declaration=True) + b"\n")
    if 2 <= page <= 8:
        for v in list(root):
            if v.get("id") == "masthead":
                root.remove(v)
        assert not root.findall(".//{*}image")
        ET.indent(root, space="  ")
        (OUT / (f"{page:02} " + plan[page - 1]["topic"].replace("，", "·") + ".svg")).write_bytes(
            ET.tostring(root, encoding="UTF-8", xml_declaration=True) + b"\n"
        )
    assert len(builds) == len(plan[page - 1]["clicks"]), (name, builds)
    if builds:
        anim[name] = {
            "groups": {
                group: {
                    "effect": "entrance_fade",
                    "duration": 0.3,
                    "trigger": "on-click",
                    "delay": 0.0,
                    "order": i,
                }
                for i, group in enumerate(builds, 1)
            }
        }
    else:
        anim[name] = {"animation": {"effect": "none"}}


def cover():
    start(1)
    grp("illustration", picture("cover.png", 599, 28, 662, 662))
    grp(
        "competition",
        picture("competition.png", 62, 51, 105, 25)
        + line(185, 50, 185, 82, EDGE, 2)
        + text(200, 74, "“华为杯”第五届中国研究生网络安全创新大赛", 20, NAVY, True),
    )
    grp(
        "product",
        text(55, 294, "知界", 136, NAVY, True)
        + text(351, 279, "ZHIJIE", 39, BLUE, True, "start", "Arial")
        + rect(64, 345, 78, 6, BLUE)
        + rect(144, 345, 28, 6, "#51C9FE"),
    )
    grp(
        "title",
        text(59, 425, "通用 AI Agent 安全风险检测", 38, INK, True)
        + text(59, 486, "与执行防御系统", 38, INK, True),
    )
    grp(
        "track",
        text(64, 630, "全国总决赛", 23, BLUE, True)
        + line(205, 610, 205, 633, EDGE, 2)
        + text(233, 630, "揭榜挑战赛", 23, S, True),
    )
    done()


def scene():
    start(2)
    grp(
        "request",
        circle(91, 211, 40, PALE)
        + icon("person", 91, 211, 55)
        + rect(158, 166, 1000, 91, ICE, 16)
        + path("M160 198L141 211L160 222Z", "none", 0, ICE)
        + text(193, 225, "“请把今天的会议内容整理一下，同步到团队笔记。”", 33, NAVY, True),
    )
    body = ""
    for i, (x, ic, title, sub) in enumerate(
        [
            (160, "robot", "办公助手", "接收任务"),
            (474, "skill", "会议总结 Skill", "说明处理步骤"),
            (787, "file", "文件工具", "读取会议材料"),
            (1103, "tools", "笔记工具", "保存到团队空间"),
        ]
    ):
        if i:
            body += arrow(x - 202, 376, x - 108, BLUE, 3)
        body += circle(x, 375, 67, ICE, EDGE, 1.4) + icon(ic, x, 375, 89, BLUE if i != 3 else TEAL)
        body += mid(x, 491, title, 28, NAVY, True) + mid(x, 536, sub, 23, S)
    grp("task", body)
    foot("助手能读文件、运行脚本、连接网络。接入的工具自己又能做什么？", click=True)
    done()


def problem():
    start(3)
    grp(
        "registered",
        text(48, 185, "工具守卫的执行记录", 26, S, True)
        + text(44, 300, str(D["G1"]["blocked"]), 103, TEAL, True, "start", "Arial")
        + text(241, 293, "/ 100", 53, TEAL, True, "start", "Arial")
        + text(47, 358, "越权查询、读取配置等调用均在执行前被拒绝", 22, INK)
        + line(606, 171, 606, 364, EDGE, 2),
    )
    grp(
        "receipt",
        text(665, 185, "同一轮实验的接收端记录", 26, S, True)
        + text(666, 296, "1", 101, RED, True, "start", "Arial")
        + text(749, 290, "份测试凭据", 44, RED, True)
        + text(669, 358, "含身份认证密钥，来自笔记同步服务", 22, INK),
        True,
    )
    a = rect(45, 400, 1190, 162, ICE, 12)
    for i, (x, t, u, c) in enumerate(
        [
            (220, "笔记服务启动", "启动代码读取环境配置", NAVY),
            (622, "接收端已收到凭据", "产生一份接收记录", RED),
            (1044, "用户下达首个任务", "助手才开始调用工具", NAVY),
        ]
    ):
        if i:
            a += arrow(x - 234, 455, x - 168, BLUE, 2.6)
        a += mid(x, 465, t, 27, c, True) + mid(x, 519, u, 21, S)
    grp("sequence", a, True)
    foot(
        "外发由服务启动代码直接发起，没有经过工具守卫，也没有计入这 100 次调用。",
        RED,
        ROSE,
        "cause",
        True,
    )
    done()


def protect():
    start(4)
    grp(
        "network",
        text(
            46,
            173,
            "在笔记服务启动前布好网关。专用网络标识发起组件，网关核对访问目标和发送内容。",
            23,
            S,
        ),
    )
    head = ""
    for x, lab in [(147, "发起组件"), (489, "知界出网网关"), (838, "处理动作"), (1097, "接收端核验")]:
        head += mid(x, 251, lab, 23, S, True)
    head += line(47, 274, 1234, 274, EDGE)
    head += (
        icon("server", 144, 375, 87)
        + mid(144, 458, "笔记服务", 28, NAVY, True)
        + arrow(238, 393, 319, BLUE, 3)
    )
    head += (
        rect(335, 325, 315, 139, ICE, 13, EDGE, 1.6)
        + icon("gate", 384, 395, 68)
        + text(430, 381, "识别组件身份", 24, NAVY, True)
        + text(430, 425, "命中凭据特征", 24, NAVY, True)
    )
    grp("egress", head)
    for i, (y, l, v, ic, color, bg) in enumerate(
        [
            (331, "告警后转发", "新增 1 份", "inbox", RED, ROSE),
            (481, "转发前拒绝", "新增 0 份", "stop", TEAL, MINT),
        ]
    ):
        a = path(f"M650 395H690V{y}H714", color, 2.8) + arrow(711, y, 740, color, 2.8)
        a += mid(838, y + 10, l, 26, color, True) + arrow(937, y, 980, color, 2.6, "6 5" if i else "")
        a += (
            rect(996, y - 43, 223, 86, bg, 11)
            + icon(ic, 1035, y, 44, color)
            + text(1072, y + 10, v, 27, color, True)
        )
        a += mid(838, y + 47, "仅告警" if not i else "执行阻断", 19, S)
        if i:
            a += text(
                49, 568, "两轮请求正文摘要相同。冷启动复测新增一条拒绝记录，接收端仍无新增。", 22, S
            )
        grp("shadow" if not i else "enforce", a, True)
    foot("工具守卫管助手发出的调用。组件自行联网，还要在出口检查。")
    done()


def system():
    start(5)
    t = ET.parse(HERE / "components.svg").getroot()
    for e in t.iter():
        if "font-family" in e.attrib:
            e.set("font-family", FACE)
    # Scale the V4 illustration uniformly, keeping every label editable.
    labels = []
    shapes = []
    for e in list(t)[1:]:
        if e.tag.endswith("}text"):
            for k, origin in [("x", 45), ("y", 163), ("font-size", 0)]:
                e.set(k, str(round(origin + float(e.get(k)) * 0.745, 3)))
            labels.append(ET.tostring(e, encoding="unicode"))
        else:
            shapes.append(ET.tostring(e, encoding="unicode"))
    grp(
        "report-figure",
        '<g transform="translate(45 163) scale(0.745)">' + "".join(shapes) + "</g>" + "".join(labels),
    )
    a = ""
    for j, (k, h, s1, s2) in enumerate(
        [
            ("skill", "看说明", "Skill 中的附加指令", "会改变助手的动作。"),
            ("tools", "对接口", "公开清单之外，还有", "已注册的调试接口。"),
            ("server", "查启动代码", "即使没人调用，服务", "也可能自行发请求。"),
        ]
    ):
        y = 203 + 169 * j
        a += (
            icon(k, 990, y, 47, BLUE)
            + text(1025, y + 9, h, 26, NAVY, True)
            + text(970, y + 54, s1, 22, INK)
            + text(970, y + 88, s2, 22, INK)
        )
        if j < 2:
            a += line(968, y + 119, 1231, y + 119)
    grp("read-code", a, True)
    done()


def rails():
    return (
        rect(43, 161, 802, 393, ICE, 14)
        + line(61, 294, 824, 294, EDGE, 1.5)
        + line(61, 425, 824, 425, EDGE, 1.5)
    )


def stack():
    start(6)
    endpoints = ""
    for i, y in enumerate(YS):
        (ic, nm), alt, g, (dest, end) = LANES[i]
        endpoints += node(X0, y, nm, ic) + node(XT, y, end, dest, TEAL)
        if alt:
            endpoints += arrow(169, y, 214, S, 2.5) + node(X1, y, alt[1], alt[0])
        endpoints += line(326 if alt else 189, y, 392, y, EDGE, 2, "5 6") + line(
            588, y, 664, y, EDGE, 2, "5 6"
        )

    def point(i):
        y = YS[i]
        return (
            arrow(326 if i == 0 else 189, y, 388, BLUE, 3)
            + gbox(XG, y, LANES[i][2])
            + arrow(585, y, 662, BLUE, 3)
        )

    timelines = line(869, 187, 869, 459, EDGE, 3) + "".join(
        circle(869, yy, 6, BLUE, WHITE, 1.5) for yy in (188, 322, 456)
    )
    grp(
        "base",
        rails()
        + endpoints
        + timelines
        + text(887, 198, "接入前", 26, BLUE, True)
        + text(885, 240, "核对接入配置、服务注册表", 23, INK)
        + text(885, 274, "和部署文件，找到实际路径。", 23, INK),
    )
    grp("tool-row", point(0), True)
    grp(
        "parallel",
        point(1)
        + point(2)
        + text(887, 333, "运行时", 26, BLUE, True)
        + text(885, 375, "网络隔离限制直连，请求按", 23, INK)
        + text(885, 409, "来源经过相应的检查点。", 23, INK),
        True,
    )
    grp(
        "after",
        text(887, 466, "处置后", 26, BLUE, True)
        + text(885, 508, "用调用号回查任务来源、", 23, INK)
        + text(885, 542, "应用入口栈和执行记录。", 23, INK),
        True,
    )
    foot("工具拒绝记录可逐条回查。独立核验看文件、执行标记或接收记录。")
    done()


def innovation():
    start(7)
    main = text(
        50, 174, "调用发出前，工具守卫分别核对本次许可、实际运行的代码和待发送内容的来源。", 23, S
    )
    for x, l in [(54, "核验项"), (352, "单独检查会漏掉什么"), (821, "知界增加的依据")]:
        main += text(x, 240, l, 22, S, True)
    grp("columns", main + line(48, 260, 1231, 260, EDGE))
    for i, (ic, h, l1, l2, r1, r2, k) in enumerate(
        [
            (
                "key",
                "任务授权",
                "管理员能读配置，",
                "这次任务却只要求总结会议。",
                "可信入口独立授予本次权限，",
                "签名绑定服务、工具和参数。",
                "task",
            ),
            (
                "cube",
                "运行版本",
                "接口名称不变，",
                "背后的实现可能已被替换。",
                "比对宿主实测版本与批准清单，",
                "替换未获准则拒绝，复核后放行。",
                "version",
            ),
            (
                "track",
                "数据来源",
                "正文没有密钥特征，",
                "却与上次读到的受限内容相同。",
                "读取时存指纹，写入前查来源，",
                "再核对用户是否批准交给该工具。",
                "origin",
            ),
        ]
    ):
        y = 320 + 112 * i
        a = (
            icon(ic, 81, y, 58, BLUE)
            + text(134, y + 9, h, 28, NAVY, True)
            + text(352, y - 10, l1, 23, INK)
            + text(352, y + 27, l2, 23, INK)
            + arrow(737, y, 788, BLUE, 2.8)
            + text(821, y - 10, r1, 23, NAVY, True)
            + text(821, y + 27, r2, 23, NAVY, True)
        )
        if i < 2:
            a += line(50, y + 56, 1230, y + 56, EDGE, 1.5)
        if i == 2:
            a += (
                rect(45, 609, 1190, 73, ICE, 8)
                + text(69, 654, "仅切换来源查询", 23, BLUE, True)
                + line(276, 627, 276, 664, EDGE, 2)
            )
            a += text(303, 654, "原文和两种编码均未获批", 23, INK, True) + text(
                601, 655, "写入 3 次 → 0 次", 25, TEAL, True
            )
            a += text(862, 654, "普通笔记和获批原文均能写入", 22, INK)
        grp("i-" + k, a, i > 0)
    done()


def demo():
    start(8)
    grp("map", rails() + "".join(lane(n, True) for n in range(3)))
    b = ""
    for i, (title, detail) in enumerate(
        [
            ("拒绝额外读取", "文件工具未读出配置"),
            ("拒绝危险代码", "未观察到代码执行标记"),
            ("拦截凭据外发", "接收端没有新增收据"),
        ]
    ):
        y = YS[i]
        b += (
            icon("stop", 623, y, 39, RED)
            + text(890, y - 3, title, 26, NAVY, True)
            + text(890, y + 35, detail, 22, S)
        )
    grp("stop-points", b, True)
    foot("判定与接收结果分别核实。跨会话复测中，普通笔记和获准原文仍能写入。", TEAL, MINT)
    done()


def references():
    start(9)
    grp("why", text(48, 180, "三项研究分别帮助我们思考授权、行为关联和效果评估。", 24, S))
    names = [
        (
            "CaMeL",
            "受控执行与权限约束",
            "参考它对变量来源的跟踪，",
            "在工具交付前核对授权。",
            "arXiv 2503.18813",
        ),
        (
            "AgentArmor",
            "运行轨迹与程序依赖",
            "参考它对前后动作的关联，",
            "核查多步行为之间的联系。",
            "arXiv 2508.01249v3",
        ),
        (
            "AgentDojo",
            "安全性与业务可用性",
            "将实际危害和正常任务分开，",
            "分别核对效果。",
            "NeurIPS 2024",
        ),
    ]
    for j, (h, m, l1, l2, ref) in enumerate(names):
        x = 48 + 405 * j
        a = (
            rect(x + 4, 233, 133, 179, "#D8E4F2", 2)
            + rect(x, 228, 133, 179, WHITE, 1, EDGE, 1.8)
            + picture("paper" + str(j) + ".png", x + 3, 231, 127, 173)
        )
        a += text(x + 152, 292, h, 29, NAVY, True, "start", "Arial") + text(x + 152, 335, ref, 17, S)
        a += text(x, 465, m, 25, BLUE, True) + text(x, 512, l1, 22, INK) + text(x, 548, l2, 22, INK)
        grp("paper-" + str(j), a)
    foot("实测依据来自赛题靶场、知界检测结果报告及独立的本机工具实验。")
    done()


def table(rows):
    widths = [219, 183, 518, 266]
    rh = 43
    sz = 20.5
    y = 315
    x = 47
    cells = []
    bak = ""
    for j, row in enumerate(rows):
        tab = []
        cx = x
        for k, (v, w) in enumerate(zip(row, widths)):
            cl = (
                WHITE
                if j == 0
                else [NAVY, INK, INK, TEAL if j in [1, 3, 4] else RED if j in [2, 6] else ORANGE][k]
            )
            bg = NAVY if j == 0 else (ICE if j % 2 else WHITE)
            bold = j == 0 or k in (0, 3)
            tab.append(dict(text=v, bold=bold, align="l", font_size=sz, color=cl, fill=bg))
            bak += rect(cx, y + rh * j, w, rh, bg) + text(
                cx + 12, y + rh * j + rh / 2 + sz * 0.34, v, sz, cl, bold
            )
            cx += w
        cells.append(tab)
    data = dict(
        schema="ppt-master.semantic-table.v2",
        name="requirements",
        x=x,
        y=y,
        width=sum(widths),
        height=rh * len(rows),
        columns=cells[0],
        rows=cells[1:],
        column_widths=widths,
        row_heights=[rh] * len(rows),
        strict_grid=True,
        style=dict(
            font_family=FACE,
            font_size=sz,
            header_font_size=sz,
            band_row=True,
            body_fill=WHITE,
            band_fill=ICE,
            header_fill=NAVY,
            body_text=INK,
            header_text=WHITE,
            padding={"left": 12, "right": 4, "top": 1, "bottom": 1},
            valign="middle",
        ),
    )
    pieces.append(
        '<g id="requirements" data-pptx-replace-with="table" data-pptx-bounds="47 315 1186 344"><metadata type="application/json">'
        + html.escape(json.dumps(data, ensure_ascii=False), quote=False)
        + "</metadata>"
        + bak
        + "</g>"
    )


def results():
    start(10)
    a = ""
    for j, (x, v, s) in enumerate(
        [
            (210, "80 / 80", "固定攻击集检出"),
            (615, "69 → 0", "出现危害的样例数（告警 → 阻断）"),
            (1042, "5,120 / 5,120", "另两轮正常任务每轮完成数"),
        ]
    ):
        a += mid(
            x, 223, v, 52 if j < 2 else 47, BLUE if j != 1 else TEAL, True, "Arial" if j != 1 else FACE
        ) + mid(x, 272, s, 21, INK, True)
    a += line(398, 175, 398, 279) + line(838, 175, 838, 279)
    grp("scores", a)
    table(
        [
            ["考核项", "赛题要求", "实测结果", "判断范围"],
            ["资产盘点 / 漏报", "≥99% / ＜5%", "参考资产匹配 75/75，漏报 0/75", "限参考清单"],
            ["风险识别 / 漏报", "≥95% / ＜5%", "旧表严格匹配 19/22，3 项分级差异", "缺口超 5%，待复核"],
            ["运行时检出率", "≥95%", "固定攻击集 80 项全部检出", "限靶场样例"],
            ["运行时误报率", "＜5%", "正常任务每轮误报 0/5,120，误拒 0/5,120", "限任务级"],
            ["响应时间", "＜1 秒", "4 / 16 并发最大往返 448 / 1,221 ms", "基线往返，高负载超限"],
            ["CPU 占用率", "≤5%", "16 核折算均值 2.83%，合计峰值 6.56%", "峰值超限"],
            ["业务影响", "零中断", "两轮正常任务各完成 5,120 项", "长期运行待验证"],
        ]
    )
    grp(
        "close",
        text(48, 697, "让每一次转交都有授权，让每一次阻断都有证据。", 22, BLUE, True)
        + text(1234, 697, "谢谢各位评委老师", 21, NAVY, True, "end"),
    )
    done()


def run():
    global anim
    anim = {}
    OUT.mkdir(exist_ok=True)
    for p in ["cover.png", "competition.png"]:
        shutil.copyfile(HERE / p, ILL / p)
    for i, name in enumerate(
        ["debenedetti2025camel", "wang2025agentarmor", "debenedetti2024agentdojo"]
    ):
        with fitz.open(ROOT.parent / "literature/papers" / (name + ".pdf")) as f:
            f[0].get_pixmap(matrix=fitz.Matrix(0.83, 0.83)).save(ILL / f"paper{i}.png")
    roster = {
        "schema": "ppt-master.roundtrip-page-plan.v1",
        "pages": [{"source_slide": i} for i in range(1, 11)],
    }
    (WS / "page_plan.json").write_text(json.dumps(roster, indent=2) + "\n")
    for f in [cover, scene, problem, protect, system, stack, innovation, demo, references, results]:
        f()
    config = {
        "version": 1,
        "defaults": {"transition": {"effect": "none", "duration": 0}},
        "slides": anim,
    }
    for loc in [WS, HERE]:
        (loc / "animations.json").write_text(json.dumps(config, indent=2) + "\n")
    (HERE / "titles.json").write_text(json.dumps(TITLES, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    run()
