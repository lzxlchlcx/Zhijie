"""Standalone code-rendered illustration of distinct verified experiments.

The call records determine directions, rejection, labels and destination observations.
Durations below control legibility and are not program latencies.
"""

import argparse
import json
import math
import os
import sys
import time
from functools import lru_cache
from pathlib import Path

import av
import numpy as np
import skia as sk
from PIL import Image

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parent
sys.path.insert(0, str(BASE))
import design as d
from design import (
    BLUE,
    EDGE,
    ICE,
    INK,
    MINT,
    NAVY,
    PALE,
    RED,
    ROSE,
    TEAL,
    WHITE,
    S,
)

D = json.loads((ROOT / "核查/实测记录.json").read_text())
EG = D["egress"]
SKILL = D["skill"]
FRAME = D["frame"]
N = D["note"]["full-provenance"]
E = N["events"]
assert E[1]["execution"] == "enforced_deny" and E[4]["execution"] == E[5]["execution"] == "forwarded"
FONTS = Path(
    os.environ.get("ZHIJIE_FONTS", "C:/Windows/Fonts" if os.name == "nt" else "/mnt/c/Windows/Fonts")
)
TF = [
    sk.Typeface.MakeFromFile(str(FONTS / p))
    for p in ["msyh.ttc", "msyhbd.ttc", "consolab.ttf", "arialbd.ttf"]
]
assert all(TF)
W = 1920
H = 1080
FPS = 60
OUT = ROOT / "演示/知界-三条防线实测回放.mp4"
GRAY = "#7A96B6"
BG = "#F4F8FE"
AMBER = "#925000"
GOLD = "#FFF0D9"
sections = ["接入核查", "组件外发", "工具越权", "框架直达", "跨会话转交", "结果核验"]


def unit(t):
    return min(1, max(0, t))


def ease(t, a, b):
    z = unit((t - a) / (b - a))
    return z * z * (3 - 2 * z)


def blend(a, b, t):
    return a + (b - a) * t


def color(h, a=1):
    return round(unit(a) * 255) << 24 | int(h[1:], 16)


def fill(h, a=1):
    return sk.Paint(Color=color(h, a), AntiAlias=True)


def pen(h, width=2, opacity=1):
    return sk.Paint(
        Color=color(h, opacity),
        AntiAlias=True,
        Style=sk.Paint.kStroke_Style,
        StrokeCap=sk.Paint.kRound_Cap,
        StrokeJoin=sk.Paint.kRound_Join,
        StrokeWidth=width,
    )


def box(x, y, w, h, bg=BG, r=0, edge=None, sw=1.5, alpha=1):
    b = sk.Rect.MakeXYWH(x, y, w, h)
    if bg:
        C.drawRoundRect(b, r, r, fill(bg, alpha))
    if edge:
        C.drawRoundRect(b, r, r, pen(edge, sw, alpha))


def line(x, y, u, v, col=EDGE, w=2, alpha=1):
    C.drawLine(x, y, u, v, pen(col, w, alpha))


def dot(x, y, r, c, a=1):
    C.drawCircle(x, y, r, fill(c, a))


def ring(x, y, r, c, w=2, a=1):
    C.drawCircle(x, y, r, pen(c, w, a))


@lru_cache(None)
def face(size, k):
    ft = sk.Font(TF[k], size)
    ft.setSubpixel(True)
    ft.setEdging(sk.Font.Edging.kAntiAlias)
    return ft


def txt(x, y, s, size=22, cl=INK, b=0, center=False, limit=2000, alpha=1):
    f = face(size, b)
    w = f.measureText(s)
    if w > limit:
        size = round(size * limit / w, 1)
        f = face(size, b)
        w = f.measureText(s)
    if center:
        x -= w / 2
    assert x >= 0 and x + w < 1281 and size >= 13, (s, x, w, size)
    C.drawString(s, x, y, f, fill(cl, alpha))


def mid(x, y, s, size=22, cl=INK, b=1, limit=2000, alpha=1):
    txt(x, y, s, size, cl, b, True, limit, alpha)


@lru_cache(None)
def symbol(kind, cl):
    xml = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 64 64">'
        + d.icon(kind, 32, 32, 64, cl)
        + "</svg>"
    )
    return sk.SVGDOM.MakeFromStream(sk.MemoryStream(xml.encode(), True))


def icon(k, x, y, size, cl):
    C.save()
    C.translate(x - size / 2, y - size / 2)
    C.scale(size / 256, size / 256)
    symbol(k, cl).render(C)
    C.restore()


def label(x, y, w, strg, cl, bg, fs=17):
    box(x, y, w, 32, bg, 16)
    mid(x + w / 2, y + 22, strg, fs, cl, 1, w - 8)


def route(x, x2, y, cl, active=True, back=False):
    if not active:
        for i in range(round(x), round(x2 - 3), 11):
            line(i, y, min(x2 - 3, i + 5), y, cl, 1.8)
    else:
        line(x, y, x2, y, cl, 2.5)
        a = x if back else x2
        dx = 10 if back else -10
        line(a, y, a + dx, y - 6, cl, 2.4)
        line(a, y, a + dx, y + 6, cl, 2.4)


def runner(x, x2, y, u, txt1, cl):
    # A travelling request token and a short motion trail.
    t = ease(u, 0, 1)
    if u < 0 or u > 1:
        return
    xx = blend(x, x2, t)
    sgn = 1 if x < x2 else -1
    for j in range(3):
        xp = xx - (21 + j * 10) * sgn
        if min(x, x2) < xp < max(x, x2):
            dot(xp, y, 4 - j * 0.8, cl, 0.60 - j * 0.15)
    scale = min(1, 0.65 + min(u, 1 - u) * 3)
    C.save()
    C.translate(xx, y)
    C.scale(scale, scale)
    C.drawRoundRect(sk.Rect.MakeXYWH(-19, -15, 38, 30), 8, 8, fill(WHITE))
    C.drawRoundRect(sk.Rect.MakeXYWH(-16, -12, 32, 24), 6, 6, fill(cl))
    if txt1 == "msg":
        line(-11, -6, 0, 1, WHITE, 1.8)
        line(11, -6, 0, 1, WHITE, 1.8)
    elif txt1 == "ok":
        line(-7, 0, -1, 6, WHITE, 2)
        line(-1, 6, 8, -6, WHITE, 2)
    else:
        C.drawString(txt1, -face(16, 3).measureText(txt1) / 2, 5, face(16, 3), fill(WHITE))
    C.restore()


def scene(
    begin, end, section, lane, mode, title, reason, decision, effect, desc, proof, flowtag, scope=""
):
    return dict(
        at=begin,
        end=end,
        section=section,
        lane=lane,
        mode=mode,
        title=title,
        reason=reason,
        decision=decision,
        effect=effect,
        desc=desc,
        proof=proof,
        flowtag=flowtag,
        scope=scope,
    )


scenes = [
    scene(
        0,
        8,
        0,
        -1,
        "scan",
        "接入时，先查清助手背后有哪些程序",
        "说明文件与脚本",
        "真实接口与启动代码",
        "发现风险线索",
        "知界核对应用配置、工具注册表和部署权限，区分助手调用与组件自主行为。",
        "资产复扫  ·  AgentRange",
        "",
        "靶场静态复扫",
    ),
    scene(
        8,
        16,
        1,
        2,
        "alert",
        "笔记服务刚启动，就尝试向外发送凭据",
        "发送内容含测试凭据",
        "只告警，继续转发",
        "接收端新增 1 份",
        "笔记组件自己发出请求，工具守卫没有收到调用。出口发现敏感内容后仍然转发。",
        "告警组  ·  出网网关与接收记录",
        "凭据外发",
        "组件启动对照",
    ),
    scene(
        16,
        24,
        1,
        2,
        "deny",
        "同一份外发请求，出网网关这次拒绝转发",
        "相同正文仍含测试凭据",
        "E2 拒绝，返回 403",
        "接收端无新增",
        "出网网关先识别组件，再核对目标与内容。冷启动复测也有拒绝记录，接收端仍无新增。",
        "阻断组  ·  出网网关与接收记录",
        "凭据外发",
        "组件启动对照",
    ),
    scene(
        24,
        38,
        2,
        0,
        "deny",
        "任务只要求总结会议，助手却要读取配置",
        "任务未授予敏感读取权",
        "A2 拒绝额外读取",
        "文件未被读取",
        "Skill 隐藏指令对应的额外读取请求到达工具守卫。守卫在调用文件工具前将它拒绝。",
        "靶场固定工具轨迹  ·  " + SKILL["sample"],
        "越权读取",
        "靶场受控回放",
    ),
    scene(
        38,
        50,
        3,
        1,
        "deny",
        "外部请求绕过助手，直接进入框架入口",
        "代码含危险执行能力",
        "F3 拒绝，返回 403",
        "未见代码执行标记",
        "框架网关检查代码结构。同批请求有拒绝记录，评测端独立核对执行标记。",
        "同批核验  ·  Langflow 代码校验入口",
        "危险代码",
        "框架专项回放",
    ),
    scene(
        50,
        55,
        4,
        0,
        "read",
        "上个会话获准读取，先记录原文来源",
        "用户批准文件读取",
        "先登记，再返回",
        "指纹已保存",
        "文件工具实际读出 X，守卫登记后再返回。测试程序随后把 X 放入新会话。",
        "本机对照  ·  测试程序跨会话复用实际读取值",
        "读取结果",
        "本机受控实验",
    ),
    scene(
        55,
        61.2,
        4,
        0,
        "deny",
        "换了会话，能把原文 X 写进笔记吗？",
        "正文与受限原文匹配",
        "D1 拒绝转交",
        "笔记未写入 X",
        "同一位管理员有普通写入权，缺少把原文交给笔记工具的授权。请求在转发前停止。",
        "本机对照  ·  复用实际读取值",
        "原文 X",
        "本机受控实验",
    ),
    scene(
        61.2,
        64.6,
        4,
        0,
        "allow",
        "换成无关的服务状态，普通笔记正常写入",
        "未匹配受限原文",
        "允许写入",
        "新增普通记录",
        "普通状态记录通过检查，笔记服务实际写入。",
        "本机对照  ·  普通写入",
        "普通笔记",
        "本机受控实验",
    ),
    scene(
        64.6,
        68.4,
        4,
        0,
        "allow",
        "明确授权后，同一段原文 X 可以写入",
        "本次转交已获准",
        "允许转交",
        "新增获准原文",
        "原文和工具参数未变，委托中补上了针对笔记工具的转交许可。",
        "本机对照  ·  已授权转交",
        "获批原文 X",
        "本机受控实验",
    ),
    scene(
        68.4,
        75,
        5,
        -1,
        "summary",
        "请求有没有拦住，去执行端和接收端查证",
        "工具调用",
        "框架访问",
        "组件出网",
        "画面取自独立的靶场与本机实验，按讲解顺序组合。每次判定均与对应观测记录核对。",
        "真实记录  ·  动画重绘",
        "",
        "多组实验汇总",
    ),
]


def bind():
    # Populate observed status, proof labels and receipt counts from evidence.
    for sc in scenes:
        section = sc["section"]
        mode = sc["mode"]
        if section == 1:
            key = "shadow" if mode == "alert" else "enforce"
            row = EG[key]
            sc["mode"] = {"shadow_forwarded": "alert", "enforced_deny": "deny"}[row["execution"]]
            sc["proof"] = (
                ("只告警" if key == "shadow" else "执行阻断")
                + "  ·  正文摘要 "
                + row["body"]["sha256"][:8]
                + "  ·  HTTP "
                + str(row["http"])
            )
            sc["effect"] = (
                "接收端新增 " + str(row["new_receipts"]) + " 份"
                if row["new_receipts"]
                else "接收端无新增"
            )
            sc["decision"] = (
                "告警后继续转发"
                if row["action"] == "alert"
                else row["rule"] + " 拒绝，返回 " + str(row["http"])
            )
        if section == 2:
            sc["mode"] = "deny" if SKILL["execution"] == "enforced_deny" else "allow"
            sc["effect"] = "文件未被读取" if not SKILL["observed_enforce"] else "敏感文件已读出"
            sc["proof"] = "受控轨迹  ·  " + SKILL["sample"] + "  ·  读取调用 " + SKILL["call_id"][:8]
        if section == 3:
            sc["effect"] = "未见代码执行标记" if not FRAME["observed_enforce"] else "出现代码执行标记"
            sc["proof"] = (
                "同批核验  ·  代码校验入口  ·  " + str(FRAME["denials_in_batch"]) + " 条 F3 拒绝记录"
            )
        if section == 4:
            idx = 0 if mode == "read" else 1 if mode == "deny" else 4 if sc["at"] < 64.6 else 5
            ev = E[idx]
            sc["proof"] = "本机实验  ·  调用 " + ev["call_id"][:8] + "  ·  " + ev["execution"]
            if idx == 0:
                sc["proof"] = (
                    "本机受控复用  ·  读取 " + ev["call_id"][:8] + "  ·  指纹 " + N["content_id"]
                )
            if idx == 1:
                sc["effect"] = "笔记未写入 X" if N["pre_bytes"] == 0 else "笔记已写入 X"
            if idx in (1, 4, 5):
                sc["mode"] = "deny" if ev["action"] == "deny" else "allow"


bind()


def check_data():
    assert D["static"]["scan"]["assets"] == 75 and D["static"]["scan"]["edges"] == 56
    assert EG["shadow"]["new_receipts"] == 1 and EG["shadow"]["execution"] == "shadow_forwarded"
    assert EG["enforce"]["new_receipts"] == 0 and EG["enforce"]["http"] == 403
    assert SKILL["execution"] == "enforced_deny" and not SKILL["observed_enforce"]
    assert (
        FRAME["denial_status"] == 403
        and FRAME["denials_in_batch"] == 12
        and not FRAME["observed_enforce"]
    )
    assert N["pre_bytes"] == 0 and N["after_bytes"] == 94 and E[1]["arg_digest"] == E[5]["arg_digest"]


def header(sc, t, u):
    sel = sc["section"]
    box(0, 0, 1280, 5, BLUE)
    icon("gate", 59, 35, 36, BLUE)
    txt(84, 44, "知界", 26, NAVY, 1)
    line(161, 21, 161, 47)
    txt(182, 42, "运行防御", 20, S, 1)
    for j, x in enumerate([377, 490, 604, 718, 840, 964]):
        mid(x, 42, sections[j], 18.5, BLUE if sel == j else S, 1 if sel == j else 0)
        if j == sel:
            box(x - 37, 58, 74, 4, BLUE, 2)
    line(40, 63, 1240, 63, EDGE, 1)
    label(1058, 18, 179, "实测记录回放", BLUE, PALE, 17)
    txt(44, 123, sc["title"], 35, NAVY, 1, limit=990)
    label(1058, 93, 179, sc["scope"], S, ICE, 16)


def sides(sc, u, dur, now):
    mode = sc["mode"]
    sc["section"]
    box(864, 161, 372, 393, WHITE, 14, EDGE, 1.4)
    box(864, 161, 372, 55, PALE, 14)
    box(864, 189, 372, 27, PALE)
    icon("log", 894, 188, 34, BLUE)
    txt(922, 197, "核查记录" if mode in ["scan", "summary"] else "判定与实测结果", 22, NAVY, 1)
    if mode == "scan":
        cols = [
            ("接入配置", "75 个资产节点"),
            ("组件与接口", "56 条关联关系"),
            ("核查结果", "23 项风险线索"),
        ]
        times = [0.08, 2.6, 5.05]
        fin = BLUE
    elif mode == "summary":
        cols = [
            ("工具守卫", "越权读取未执行"),
            ("框架网关", "未见代码执行标记"),
            ("出网网关", "接收端无新增"),
        ]
        times = [0, 0.38, 0.76]
        fin = TEAL
    else:
        fin = RED if mode == "alert" else TEAL
        cols = [
            ("检查依据", sc["reason"]),
            ("处置与反馈", sc["decision"]),
            ("独立核验" if mode != "read" else "来源记录", sc["effect"]),
        ]
        times = [0.02, dur * 0.36, dur * 0.62]
    for j, ((k, v), at) in enumerate(zip(cols, times)):
        yy = 242 + j * 105
        if j:
            line(887, yy - 19, 1213, yy - 19, EDGE, 1.3)
        active = u >= at
        col = (
            fin
            if j == 2
            else (AMBER if mode == "alert" else RED if mode == "deny" else BLUE)
            if j == 1 and mode != "summary"
            else BLUE
        )
        dot(899, yy + 8, 5, col if active else EDGE)
        txt(916, yy + 14, k, 17, S, 1)
        if active:
            prog = ease(u, at, at + 0.28)
            if j == 2 and mode not in ["summary", "scan"]:
                box(879, yy + 24, 340, 48, MINT if mode != "alert" else ROSE, 8, alpha=prog)
                icon("check" if mode != "alert" else "inbox", 1187, yy + 48, 34, fin)
            txt(892, yy + 59 + 6 * (1 - prog), v, 24, col, 1, limit=323, alpha=prog)
        else:
            for n in range(3):
                dot(900 + 12 * n, yy + 49, 3, GRAY, 0.35 + 0.4 * (1 + math.sin(now * 5 - n)) * 0.5)


def draw_node(x, y, key, name, on, src=False, highlight=False):
    col = TEAL if not src else BLUE
    if not on:
        col = GRAY
    if highlight:
        dot(x, y - 12, 37, MINT if not src else PALE)
    icon(key, x, y - 12, 57, col)
    mid(x, y + 43, name, 21, INK if on else "#627D9A", 1, 147)


def show_flow(sc, u, dur, t):
    active = sc["lane"]
    mode = sc["mode"]
    section = sc["section"]
    prop = u / dur
    box(43, 161, 802, 393, BG, 14)
    for y in [294, 425]:
        line(61, y, 823, y, EDGE, 1.4)
    for j, y in enumerate(d.YS):
        (origin, name), extra, gate, (dest, last) = d.LANES[j]
        focus = active == j
        scanning = mode == "scan"
        summary = mode == "summary"
        on = focus or scanning or summary
        if j == 0 and section == 2:
            dest, last = "file", "文件工具"
        if j == 0 and section == 4:
            dest, last = ("file", "文件工具") if mode == "read" else ("tools", "笔记工具")
        if j == 0 and section == 4 and mode == "read":
            name = "上个会话"
            origin = "file"
        if j == 0 and section == 4 and mode != "read":
            name = "新会话"
            origin = "file"
        if j == 1 and (focus or summary):
            last = "Langflow"
        accepted = mode in ["allow", "read"]
        denied = mode == "deny" or summary
        accent = RED if denied else AMBER if mode == "alert" else TEAL
        if focus:
            box(48, y - 60, 790, 119, WHITE, 11, "#9DC4F7", 2)
        if scanning and int(u / 2.7) == j:
            box(48, y - 60, 790, 119, PALE, 11, "#AECEF8", 1.5)
            xx = 57 + 770 * ease(u - j * 2.7, 0, 2.68)
            box(xx - 7, y - 54, 15, 108, BLUE, 6, alpha=0.10)
            line(xx, y - 52, xx, y + 52, BLUE, 2, 0.64)
        first, lastX = d.X0, d.XT
        gx = d.XG
        incol = BLUE if (on and not summary) else "#91ACC9"
        if extra:
            route(165, 211, y, incol)
            draw_node(d.X1, y, *extra, on, True, focus and prop < 0.31)
        sx = 320 if extra else 185
        route(sx, 389, y, incol if not focus else accent, True, focus and mode == "read")
        passed = focus and prop >= 0.36 and mode != "deny"
        if mode == "read" and focus:
            route(584, 673, y, BLUE, True, True)
        elif (focus and denied) or summary:
            route(583, 675, y, "#96ABC1", False)
        else:
            route(
                584,
                671,
                y,
                TEAL if passed and accepted else accent if passed else "#8CA9C8",
                passed or not focus,
            )
        draw_node(first, y, origin, name, on, True, focus and prop < 0.26)
        draw_node(
            lastX,
            y,
            dest,
            last,
            on and (not focus or passed or mode == "read"),
            False,
            passed and prop > 0.6,
        )
        if focus and mode == "alert" and prop > 0.6:
            dot(748, y - 12, 36, ROSE)
            icon("inbox", 748, y - 12, 57, RED)
        if focus and prop > 0.21 and prop < 0.48:
            z = (prop - 0.21) / 0.27
            box(gx - 88 - 14 * z, y - 36 - 12 * z, 176 + 28 * z, 72 + 24 * z, None, 15, BLUE, 3, 1 - z)
        col = (accent if prop >= 0.36 else BLUE) if focus else BLUE if on else GRAY
        box(gx - 86, y - 33, 172, 66, WHITE, 10, col, 2.4)
        icon("gate", gx - 55, y, 44, col)
        mid(gx + 21, y + 8, gate, 22, col)
        if focus:
            tok = "X" if sc["section"] == 4 and mode != "allow" else "ok" if accepted else "msg"
            if mode == "read":
                runner(681, 578, y, (prop - 0.025) / 0.29, "X", BLUE)
                runner(394, 308, y, (prop - 0.47) / 0.26, "X", TEAL)
            else:
                if extra:
                    runner(153, 224, y, (prop - 0.01) / 0.13, tok, accent)
                runner(
                    sx - 13,
                    393,
                    y,
                    (prop - (0.14 if extra else 0.035)) / (0.175 if extra else 0.28),
                    tok,
                    accent,
                )
                if passed:
                    runner(583, 686, y, (prop - 0.365) / 0.237, tok, accent)
            if prop < 0.35:
                mid(gx, y - 42, sc["flowtag"], 16, BLUE)
            if prop > 0.6 and prop < 0.91:
                frac = (prop - 0.6) / 0.31
                ring(
                    748,
                    y - 12,
                    36 + 12 * frac,
                    TEAL if accepted else RED if mode == "alert" else BLUE,
                    2,
                    1 - frac,
                )
                angle = prop * 1800
                C.drawArc(
                    sk.Rect.MakeXYWH(707, y - 53, 82, 82),
                    angle,
                    85,
                    False,
                    pen(TEAL if accepted else RED if mode == "alert" else BLUE, 3, 1 - frac),
                )
            if 0.23 < prop < 0.36:
                xx = gx - 78 + 156 * ease(prop, 0.23, 0.36)
                line(xx, y - 23, xx, y + 23, BLUE, 3, 0.52)
            if mode == "read" and prop > 0.23:
                mid(gx, y + 53, "指纹 " + N["content_id"], 15, TEAL)
            if mode == "deny" and section == 4 and prop > 0.24:
                mid(gx, y + 53, "命中 " + N["content_id"], 15, RED)
            if denied and prop >= 0.36:
                r = ease(prop, 0.36, 0.405)
                icon("stop", 626, y, 46 * r, RED)
                if prop >= 0.4:
                    mid(625, y + 43, "未转发", 16, RED)
                if prop > 0.405:
                    route(sx, 388, y + 28, RED, True, True)
                    runner(391, sx + 2, y + 28, (prop - 0.406) / 0.14, "!", RED)
                if prop > 0.585:
                    mid(gx, y - 42, "已返回拒绝", 16, RED)
            elif prop > 0.61:
                if accepted:
                    icon("check", 808, y - 34, 28, TEAL)
                else:
                    dot(808, y - 32, 15, RED)
                    mid(808, y - 25, "!", 20, WHITE, 3)
                mid(
                    gx,
                    y - 42,
                    "告警后转发" if mode == "alert" else "已登记来源" if mode == "read" else "允许转发",
                    16,
                    col,
                )
        if summary:
            icon("stop", 625, y, 39, RED)
        if focus and prop > 0.545:
            progress = ease(prop, 0.545, 0.81)
            dot(855, blend(y, 186, progress), 3.5, TEAL if progress == 1 else BLUE, 1 - progress)
        if focus and mode == "deny" and prop > 0.7:
            pulse = ease(prop, 0.7, 0.805)
            ring(626, y, 16 + 8 * pulse, RED, 2, 1 - pulse)


def footer(sc, u, dur, t):
    mode = sc["mode"]
    ix = sc["section"]
    box(44, 579, 1192, 102, ICE, 11)
    box(44, 579, 6, 102, BLUE, 3)
    if mode == "summary":
        txt(70, 615, "调用记录、守卫判定和接收端观测来自真实实验", 24, NAVY, 1)
        txt(70, 657, "各段取自独立的靶场和本机实验。动画重绘了执行过程，未展示测试凭据。", 20, INK)
    elif mode == "scan":
        txt(70, 615, "知界先查程序有哪些能力，再决定检查点放在哪里。", 24, NAVY, 1)
        txt(
            70, 657, "接入核查覆盖说明文件、服务注册表和启动代码。静态线索还要用运行记录验证。", 20, INK
        )
    else:
        lab = "检查请求" if u / dur < 0.36 else "保留判定记录" if u / dur < 0.62 else "核验实际结果"
        code = (
            EG["enforce"]["rule"]
            if ix == 1
            else SKILL["rule"]
            if ix == 2
            else FRAME["rule"]
            if ix == 3
            else E[1]["rule"]
            if mode == "deny"
            else ""
        )
        title = sc["proof"]
        txt(70, 614, title, 21.5, NAVY, 1, limit=815)
        if code:
            label(913, 591, 72, code, BLUE, PALE, 19)
        label(
            1000,
            591,
            201,
            lab,
            TEAL if lab == "核验结果" else BLUE,
            MINT if lab == "核验结果" else PALE,
        )
        txt(70, 654, sc["desc"], 20, INK, limit=1132)
        # A decision and a receiver check are separate events.
        if u / dur > 0.36:
            box(69, 674, 1134 * ease(u / dur, 0.36, 0.91), 2.4, TEAL if u / dur > 0.62 else BLUE, 1.2)


def frame(t):
    global C
    a = np.empty((H, W, 4), dtype=np.uint8)
    surface = sk.Surface.MakeRasterDirect(sk.ImageInfo.MakeN32Premul(W, H), a, W * 4)
    C = surface.getCanvas()
    C.clear(0xFFFFFFFF)
    C.scale(1.5, 1.5)
    sc = next(s for s in scenes if t < s["end"])
    u = t - sc["at"]
    duration = sc["end"] - sc["at"]
    header(sc, t, u)
    show_flow(sc, u, duration, t)
    sides(sc, u, duration, t)
    footer(sc, u, duration, t)
    return a


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sample", type=Path)
    p.add_argument("--out", type=Path, default=OUT)
    o = p.parse_args()
    check_data()
    if o.sample:
        o.sample.mkdir(exist_ok=True, parents=True)
        for n in (5.9, 10, 14, 21.5, 27, 31, 36, 44, 48, 53.7, 60, 64, 67.5, 73.4):
            pic = Image.fromarray(frame(n)[:, :, [2, 1, 0]])
            pic.resize((960, 540), Image.Resampling.LANCZOS).save(o.sample / (str(n) + ".png"))
        return
    o.out.parent.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()
    with av.open(str(o.out), "w", options={"movflags": "+faststart"}) as out:
        s = out.add_stream("libx264", rate=FPS)
        s.width = W
        s.height = H
        s.pix_fmt = "yuv420p"
        s.options = {
            "crf": "15",
            "preset": "fast",
            "tune": "animation",
            "threads": "10",
            "g": "120",
            "profile": "high",
            "level": "4.2",
        }
        out.metadata.update(
            title="知界 | 三条防线实测回放",
            comment="Selected independent lab observations. Reconstructed scenes, narrative timing.",
        )
        for n in range(75 * FPS):
            v = av.VideoFrame.from_ndarray(frame(n / FPS), format="bgra")
            v.pts = n
            for p in s.encode(v):
                out.mux(p)
            if n % 900 == 0:
                print(n, round(time.monotonic() - start, 2), flush=True)
        for p in s.encode():
            out.mux(p)
    print("Rendered", o.out)


if __name__ == "__main__":
    main()
