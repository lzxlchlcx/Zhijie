"""Shared original icons, coordinates and colour tokens for the slides and trace replay."""

import html

INK = "#112D4F"
NAVY = "#0B3474"
BLUE = "#0957CF"
BRIGHT = "#167AFF"
SKY = "#67CCFB"
TEAL = "#007160"
RED = "#BF253F"
ORANGE = "#985106"
S = "#44617C"
EDGE = "#CCDEF2"
ICE = "#F2F7FF"
PALE = "#E3EFFF"
MINT = "#E1F6EF"
ROSE = "#FDEBEF"
WHITE = "#FFFFFF"
FACE = "Microsoft YaHei"


def rect(x, y, w, h, c=WHITE, r=0, stroke="none", sw=1):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{c}" rx="{r}" ry="{r}" stroke="{stroke}" stroke-width="{sw}"/>'


def circle(x, y, r, c=BLUE, ed="none", sw=1):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}" stroke="{ed}" stroke-width="{sw}"/>'


def path(d, c=BLUE, w=2.5, fill="none", dash=""):
    a = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<path d="{d}" fill="{fill}" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"{a}/>'


def line(x, y, xx, yy, c=EDGE, w=2, dash=""):
    return path(f"M{x} {y}L{xx} {yy}", c, w, "none", dash)


def arrow(x, y, xx, c=BLUE, w=2.5, dash=""):
    d = 1 if xx > x else -1
    return line(x, y, xx - 9 * d, y, c, w, dash) + path(
        f"M{xx - 12 * d} {y - 7}L{xx} {y}L{xx - 12 * d} {y + 7}Z", "none", 0, c
    )


def text(x, y, s, fs=25, col=INK, b=False, align="start", face=FACE):
    return f'<text x="{x}" y="{y}" font-family="{face}" font-size="{fs}" fill="{col}" font-weight="{"bold" if b else "normal"}" text-anchor="{align}">{html.escape(str(s))}</text>'


def mid(x, y, s, fs=25, col=INK, b=False, face=FACE):
    return text(x, y, s, fs, col, b, "middle", face)


def centerxy(x, y, txt, sz, cl=BLUE, b=True):
    return mid(x, y + sz * 0.36, txt, sz, cl, b)


def capsule(x, y, w, h, txt, col=BLUE, bg=PALE, sz=20):
    return rect(x, y, w, h, bg, h / 2) + centerxy(x + w / 2, y + h / 2, txt, sz, col)


def icon(kind, x=0, y=0, size=48, col=BLUE, paper=WHITE, deep=NAVY):
    # 64-pixel grid. Both outputs use this single definition.
    s = size / 64

    def p(d, c=col, w=3, fill="none"):
        return path(d, c, w, fill)

    a = ""
    if kind == "robot":
        a += (
            rect(-26, -7, 52, 19, col, 5)
            + rect(-17, 12, 34, 11, PALE, 6, col, 2.8)
            + line(0, -22, 0, -13, col, 3)
            + circle(0, -24, 3.7, col)
        )
        a += rect(-22, -17, 44, 35, paper, 10, col, 3) + rect(-17, -11, 34, 22, deep, 7)
        for x1 in [-7, 7]:
            a += rect(x1 - 2.3, -5, 4.6, 9, SKY, 2)
    elif kind == "skill":
        a += rect(-18, -23, 37, 46, paper, 5, col, 3)
        a += p("M-24 -12H-13M-24 0H-13M-24 12H-13M-5 -10H9M-5 -1H9M-5 8H3")
        a += p("M15 13L22 6L28 12L17 23L10 24L11 17Z", col, 2.5, paper)
    elif kind == "gate":
        a += p(
            "M0 -26Q11 -19 22 -17L21 2C19 15 11 22 0 27C-12 21 -20 14 -21 2L-22 -17Q-12 -18 0 -26Z",
            col,
            2,
            col,
        )
        a += p(
            "M0 -21Q10 -16 17 -14L16 1C15 11 10 17 0 22C-10 17 -14 12 -16 1L-17 -14Q-10 -16 0 -21Z",
            WHITE,
            1.2,
        )
        a += p("M-9 0L-3 7L10 -7", WHITE, 4)
    elif kind == "api":
        a += rect(-25, -21, 50, 42, paper, 5, col, 3)
        a += p(
            "M-25 -9H25M-13 -15H-13M-19 -15H-19M-10 -1L-17 5L-10 12M10 -1L17 5L10 12M3 -3L-2 14",
            col,
            2.8,
        )
    elif kind == "cloud":
        a += p("M-14 11C-28 11 -31 -9 -17 -11C-10 -32 17 -28 19 -9C31 -7 31 12 17 12H14", col, 3, paper)
        a += p("M-24 18H7M-3 9L7 18L-3 27")
    elif kind == "server":
        for top in [-22, -6, 10]:
            a += (
                rect(-22, top, 44, 13, paper, 3, col, 2.8)
                + circle(-14, top + 6.5, 2.3, col)
                + line(5, top + 6.5, 14, top + 6.5, col, 2.3)
            )
    elif kind == "tools":
        a += rect(-24, -14, 48, 35, paper, 5, col, 3) + p(
            "M-9 -14V-21H9V-14M-24 -3L-5 1H5L24 -3M-5 -2V5H5V-2", col, 3
        )
    elif kind == "inbox":
        a += p("M-23 1L-16 -16H-8M8 -16H16L23 1M-23 1H-9L-6 8H6L9 1H23V20H-23Z", col, 3, paper)
        a += p("M0 -26V-4M-7 -11L0 -4L7 -11")
    elif kind == "file":
        a += p("M-18 -24H5L18 -11V24H-18ZM5 -24V-11H18M-9 -2H8M-9 7H8M-9 16H3", col, 3, paper)
    elif kind == "person":
        a += circle(0, -10, 12, paper, col, 3) + p("M-21 23C-21 -1 21 -1 21 23M-21 23H21")
    elif kind == "net":
        a += circle(0, 0, 23, paper, col, 3) + p(
            "M0 -22C-13 -11 -13 11 0 22C13 11 13 -11 0 -22M-22 0H22M-18 -12H18M-18 12H18", col, 2.5
        )
    elif kind == "key":
        a += p("M-6 2A15 15 0 1 1 2 10L-10 22H-22V12H-16V7H-11Z", col, 3, paper) + circle(
            12, -11, 4, col
        )
    elif kind == "cube":
        a += p(
            "M0 -25L23 -13V13L0 25L-23 13V-13ZM-23 -13L0 0L23 -13M0 0V25M-12 -19L11 -7V2", col, 3, paper
        )
    elif kind == "track":
        a += p(
            "M-20 17V-6Q-18 -30 3 -25Q25 -23 22 -1M-14 22Q-10 16 -12 -2Q-12 -19 3 -17Q18 -15 14 5L11 18M-6 25Q-2 13 -4 0Q-5 -12 3 -9Q11 -7 6 9L2 24M20 8L18 16",
            col,
            3,
        )
    elif kind == "scan":
        a += circle(-4, -4, 17, paper, col, 3.5) + p("M8 8L24 24M-13 -4L-7 2L4 -9", col, 3.5)
    elif kind == "stop":
        a += circle(0, 0, 24, col) + p("M-9 -9L9 9M-9 9L9 -9", WHITE, 4.5)
    elif kind == "check":
        a += circle(0, 0, 24, col) + p("M-12 0L-4 9L13 -9", WHITE, 4.5)
    elif kind == "log":
        a += (
            rect(-21, -21, 42, 43, paper, 4, col, 3)
            + rect(-9, -25, 18, 9, paper, 3, col, 2.5)
            + p("M-12 -6L-9 -3L-4 -9M2 -6H12M-12 7L-9 10L-4 4M2 7H12", col, 2.5)
        )
    else:
        raise KeyError(kind)
    return f'<g transform="translate({x} {y}) scale({s})">' + a + "</g>"


def node(x, y, name, k, c=BLUE, sz=21):
    return icon(k, x, y - 13, 58, c) + mid(x, y + 43, name, sz, INK, True)


def gbox(x, y, name, c=BLUE):
    return (
        rect(x - 86, y - 33, 172, 66, WHITE, 10, c, 2.3)
        + icon("gate", x - 55, y, 44, c)
        + mid(x + 21, y + 8, name, 22, c, True)
    )


# Three parallel paths. Individual requests do not run through all three in series.
LANES = [
    (("skill", "Skill"), ("robot", "Agent"), "工具守卫", ("tools", "MCP 工具")),
    (("cloud", "外部请求"), None, "框架网关", ("api", "运行框架")),
    (("server", "笔记服务"), None, "出网网关", ("inbox", "外部接收端")),
]
YS = [229, 360, 491]
X0, X1, XG, XT = 116, 265, 487, 748


def lane(i, stopped=False):
    (ik, n), alt, g, (tk, tn) = LANES[i]
    y = YS[i]
    v = node(X0, y, n, ik, BLUE)
    if alt:
        v += arrow(169, y, 214, S, 2.5) + node(X1, y, alt[1], alt[0], BLUE)
    v += (
        arrow(326 if alt else 189, y, 388, BLUE, 3)
        + gbox(XG, y, g)
        + (
            line(585, y, 619, y, RED, 3) + line(645, y, 670, y, S, 2, "5 6")
            if stopped
            else arrow(585, y, 662, BLUE, 3)
        )
        + node(XT, y, tn, tk, TEAL)
    )
    return v
