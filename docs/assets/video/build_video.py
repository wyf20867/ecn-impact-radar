# -*- coding: utf-8 -*-
"""D7 讲解视频构建脚本 v2（离线可复现，音色可选神经语音）。

相对 v1 的改动：
  画面 1280x720@24fps 静态幻灯片 → 1920x1080@30fps 全程动效
    · 左侧滑入 + 淡入的元素级入场动画，节奏由配音逐词时间戳驱动
    · 大数字滚动、链路脉冲、章节步进器、全程进度条
    · 渐变底 + 网格点 + 柔光、卡片描边与柔和落影、统一 8pt 版式栅格
  配音：edge-tts 神经音色 zh-CN-XiaoxiaoNeural，逐句断句重排停顿 + 气口 + 母带链
    · 针对「AI 味」的三个可测量成因：齿音偏亮 / 句间数字静音 / 节奏等长
    · 同时产出 WordBoundary 时间戳，合并后用于音画同步
    · 断网时自动回退 SAPI（音质下降但产物不中断）

运行：uv run python docs/assets/video/build_video.py
可选：--voice zh-CN-YunxiNeural   换音色
      --sapi                     强制使用本地 SAPI 音色
输出：docs/assets/video/ecn_radar_explainer.mp4（覆盖旧版）
依赖：pillow / numpy / imageio-ffmpeg / edge-tts（本地包，不写入 pyproject）。
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import re
import subprocess
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
AUDIO_DIR = HERE / "audio"
FRAME_DIR = HERE / "frames"
OUT = HERE / "ecn_radar_explainer.mp4"

W, H = 1920, 1080
FPS = 30
GAP = 0.8           # 每段配音尾部留白（秒），同时容纳切页叠化
TRANS = 0.70        # 段落转场时长（秒），须小于 GAP
LEAD = 0.35         # 段落进入后延迟多久开始出元素（秒）

# ── 配色（与 frontend/src/theme.css 同源）──────────────────────────────
BLUE = (22, 119, 255)
BLUE_DK = (13, 84, 194)
STEEL = (47, 107, 157)
INK = (26, 36, 51)
SUB = (96, 112, 133)
MUTE = (150, 163, 180)
BG_TOP = (252, 253, 255)
BG_BOT = (233, 240, 250)
WHITE = (255, 255, 255)
LINE = (223, 232, 245)
AMBER = (176, 106, 18)
AMBER_BG = (255, 249, 236)
AMBER_LN = (241, 214, 162)
GREEN = (16, 134, 88)
GREEN_BG = (238, 250, 245)
RED = (184, 62, 62)
RED_BG = (254, 243, 243)

# ── 版式栅格 ──────────────────────────────────────────────────────────
ML = 120
CONTENT_W = W - ML * 2          # 1680
KICKER_Y = 74
TITLE_Y = 136
TITLE_SIZE = 64
TITLE_LH = 82
CONTENT_MIN_TOP = 330
CONTENT_BOTTOM = 916
STEP_Y = 944
REDLINE_Y = 1006
PROG_Y = 1056

F_REG = r"C:\Windows\Fonts\msyh.ttc"
F_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
F_LIGHT = r"C:\Windows\Fonts\msyhl.ttc"
F_NUM = r"C:\Windows\Fonts\segoeuib.ttf"


# ══════════════════════════════════════════════════════════════════════
# 内容：口播文字与 D7 逐字稿定稿一致（评估口径已按干净库复跑结果更新）
# ══════════════════════════════════════════════════════════════════════
@dataclass
class Scene:
    key: str
    chapter: str          # 章节步进器短名
    kicker: str
    title: str
    narration: str
    kind: str             # title | why | chain | design | stats | feedback
    title_size: int = TITLE_SIZE
    data: dict = field(default_factory=dict)


SCENES: list[Scene] = [
    Scene(
        key="01_title",
        chapter="开场",
        kicker="结课实战项目 · B1 · 7 天交付",
        title="ECN 影响雷达",
        title_size=88,
        kind="title",
        narration="各位老师好，我做的题目是 B1，汽车零部件 Tier1 的 ECN 工艺变更影响范围核对，项目叫 ECN 影响雷达。我用七天交付了一条从录入、影响清单、人工确认、会签到台账发布的完整业务闭环。接下来用三分钟讲三件事：为什么做、怎么做、做得怎么样。",
        data=dict(
            sub="汽车零部件 Tier1 ｜ 工艺变更影响范围核对",
            flow=["录入", "影响清单", "人工确认", "会签", "台账发布"],
            agenda=[
                ("01", "为什么做", "价值在降低漏列风险", "不是省人力"),
                ("02", "怎么做", "五个窄角色智能体", "MCP + RAG + 本地模型"),
                ("03", "做得怎么样", "主指标召回率", "全部实测、可复跑"),
            ],
            meta="7 天交付 · 5 个智能体 · 6 张业务表 · 5 个页面",
        ),
    ),
    Scene(
        key="02_why",
        chapter="为什么做",
        kicker="为什么做 · 价值口径",
        title="价值不在省人力，在降低漏列风险",
        kind="why",
        narration="先说为什么做。工艺员改一张 ECN，难的不是改，而是回答：影响哪些零件、哪些作业指导书、通知哪几个部门会签。去年两次事故都是漏列作业指导书，车间照旧版生产，报废约 11 万。所以这个项目的价值不是省人力，ECN 编制只占工艺部工时百分之四到五；真正的价值是降低漏列风险、有据可查、能追溯。这也决定了验收主指标是召回率：漏列不可接受、误列可以接受。",
        data=dict(
            qlist=["影响哪些零件？", "影响哪些作业指导书？", "要通知哪几个部门会签？"],
            accident=("去年两次事故", "漏列作业指导书 → 车间照旧版生产", "≈ 11 万", "直接报废损失"),
            bar=("ECN 编制占工艺部工时", "4.0% ~ 5.7%", 0.057, "2464 人时 / 月 · 编制 98~140 人时 → 不是人力瓶颈"),
            values=["降低漏列风险", "有据可查", "可追溯"],
            badge=("验收主指标", "召回率"),
        ),
    ),
    Scene(
        key="03_agents",
        chapter="动作链",
        kicker="怎么做 · 动作链",
        title="五个窄角色智能体，钉在同一条链上",
        kind="chain",
        narration="我没有做成平台或问答框，红线禁止升维。我做的是同一条链上的五个窄角色智能体：A1 解析要点，A2 查 BOM 邻域召回候选，A3 用 RAG 补上出自哪份文件第几页，A4 合并清单并停在人工确认闸门，A5 管四方会签和台账。它们共用六张表和同一批 MCP 工具，谁也不各自建页面、不新增业务域。",
        data=dict(
            nodes=[
                ("A1", "ECN 要点解析", "工艺要求 · 涉及零件", BLUE),
                ("A2", "BOM 邻域召回", "候选对象 + 行号", STEEL),
                ("A3", "RAG 补依据出处", "文件 + 页码", STEEL),
                ("A4", "合并 + 人工确认", "唯一不可绕过", AMBER),
                ("A5", "会签与台账", "四方签字留痕", BLUE),
            ],
            notes=["共用 6 张业务表", "同一批 MCP 工具", "不各自建页面 · 不新增业务域"],
        ),
    ),
    Scene(
        key="04_design",
        chapter="三个设计",
        kicker="怎么做 · 三个关键设计",
        title="召回优先 · 权在人对 · 红线进代码",
        kind="design",
        narration="这里有三个关键设计。第一，召回优先，阈值往多列偏，误列由人工删掉。第二，AI 只找影响项、给出处，签字和发布权始终留给人：提交会签前有唯一不可绕过的人工确认，会签 append-only 留痕，登记台账后停在有签无发状态，最后一击必须人点。第三，红线写进代码：安全件必须质量部本人签、管理员不得代签、BOM 只读、不自动发布，都做成可执行校验和工具执行前的钩子。",
        data=dict(
            rows=[
                ("01", "召回优先", ["阈值往多列偏，误列由人工在确认页删掉"], "漏列不可接受 · 误列可接受"),
                ("02", "权在人对", ["提交会签前唯一的确认闸门", "会签 append-only 留痕 · 台账默认停 logged，发布必须人点"], "AI 只找影响项、给出处"),
                ("03", "红线进代码", ["安全件质量本人签 · 管理员不得代签", "PLM BOM 只读 · 不自动发布"], "可执行校验 + 工具前钩子"),
            ],
        ),
    ),
    Scene(
        key="05_eval",
        chapter="实测数据",
        kicker="做得怎么样 · 全部实测可复跑",
        title="召回率主指标：三项 100%，如实讲修复路径",
        kind="stats",
        narration="数据全部实测。组件级检索召回 recall@5 是 13 组全中、百分之百，页码精确率也是百分之百。端到端 BOM 对象召回 4 比 4，依据文档召回 7 比 7，三个边界样本全中。这里有一段值得讲的迭代：早期依据文档召回只有 1 比 7，约百分之十四；瓶颈不在检索器，而在 A3 用一句通用查询逐条检索、只取第一名。修复没有换语义向量，而是在离线约束下做多意图查询建池、融合前五条结果、按文件类型前缀分配依据，并补上边界文档候选槽，复跑后做到 7 比 7。限制仍要如实说：离线哈希无语义泛化，2B 模型只做抽取，语料是模拟文本。",
        data=dict(
            stats=[
                (100, "%", "检索召回 recall@5", "13 组全中 · 页码精确率 100%", "good"),
                (100, "%", "端到端 BOM 对象召回", "4 / 4 · 含替代料边界", "good"),
                (100, "%", "端到端依据文档召回", "7 / 7 · 边界样本全中", "good"),
            ],
            notes=[
                "早期 1 / 7 ≈ 14%：A3 通用 query + 只取 top1",
                "修复：多意图 query 建池 + top_k 融合 + 类型前缀分配",
                "如实说明：离线哈希无语义泛化 · 2B 只抽取 · 模拟语料",
            ],
        ),
    ),
    Scene(
        key="06_feedback",
        chapter="七天回顾",
        kicker="七天回顾 · 七轮反馈循环",
        title="全绿 ≠ 正确 ≠ 覆盖全部业务变体",
        kind="feedback",
        narration="七天里我经历七轮反馈循环：钩子正则尾部词边界漏检、43 项全绿却查出四个严重缺陷、RENAME TABLE 结构变更没被拦、安全件排他实现导致业务链死锁、模型路径全被兜底吃掉。每次都是靠重新审视业务口径发现的，把坑固化进技能规则后同任务复跑通过。体会最深的一句话是：运行期全绿，不等于口径正确；口径正确，也不等于覆盖全部业务变体。我的项目就讲到这里，谢谢各位老师。",
        data=dict(
            items=[
                "钩子正则尾部词边界漏检 → 规则误放行",
                "43/43 全绿，仍查出 4 个严重缺陷",
                "RENAME TABLE 未覆盖（没被拦 ≠ 合规）",
                "安全件排他实现 → 业务链死锁",
                "模型路径全被兜底吃掉（绿灯 ≠ 真跑）",
            ],
            quote="运行期全绿 ≠ 口径正确；口径正确 ≠ 覆盖全部业务变体",
            quote_src="—— 七轮反馈循环的共同结论：先更新技能规则，再复跑同一任务",
        ),
    ),
]

# 每个场景元素的出现时机线索（在这些台词处触发，避免动画与语音脱节）
CUES: dict[str, list[str]] = {
    "01_title": ["汽车零部件", "我用七天交付", "三件事", "三分钟"],
    "02_why": ["难的不是改", "去年两次事故", "编制只占工艺部", "真正的价值", "召回率"],
    "03_agents": ["红线禁止升维", "A1", "A2", "A3", "A4", "A5", "共用六张表"],
    "04_design": ["第一", "第二", "第三"],
    "05_eval": ["recall@5", "BOM 对象召回", "依据文档召回", "早期", "修复", "如实说明"],
    "06_feedback": ["钩子正则", "43 项全绿", "RENAME TABLE", "安全件排他", "模型路径", "体会最深"],
}


# ══════════════════════════════════════════════════════════════════════
# 基础绘制
# ══════════════════════════════════════════════════════════════════════
@lru_cache(maxsize=256)
def font(size: int, weight: str = "reg") -> ImageFont.FreeTypeFont:
    path = {"reg": F_REG, "bold": F_BOLD, "light": F_LIGHT, "num": F_NUM}[weight]
    return ImageFont.truetype(path, size)


def clamp01(v: float) -> float:
    return 0.0 if v < 0 else (1.0 if v > 1 else v)


def ease_out(v: float) -> float:
    v = clamp01(v)
    return 1 - (1 - v) ** 3


def fade(t: float, at: float, dur: float = 0.5) -> float:
    """元素入场进度 0→1（含缓出）。"""
    return ease_out((t - at) / dur)


def rgba(c: tuple[int, int, int], a: float) -> tuple[int, int, int, int]:
    return (c[0], c[1], c[2], int(max(0, min(255, round(a * 255)))))


def measure(s: str, f: ImageFont.FreeTypeFont) -> float:
    return f.getlength(s)


def wrap_w(s: str, f: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    """按像素宽度折行，优先在标点处断。"""
    lines, cur = [], ""
    for ch in s:
        if measure(cur + ch, f) <= max_w or not cur:
            cur += ch
        elif ch in "，。、；：）」％%,.!? ":
            lines.append(cur + ch)
            cur = ""
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


class Lay:
    """内容区 RGBA 图层：用绝对坐标绘制，落盘时按 bbox 合成到画布。"""

    def __init__(self, box: tuple[int, int, int, int]):
        self.x0, self.y0, x1, y1 = box
        self.img = Image.new("RGBA", (x1 - self.x0, y1 - self.y0), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def _box(self, b):
        x0, y0, x1, y1 = b
        return [int(round(x0 - self.x0)), int(round(y0 - self.y0)),
                int(round(x1 - self.x0)), int(round(y1 - self.y0))]

    def rr(self, b, r, fill=None, outline=None, width=1, a=1.0):
        bb = self._box(b)
        r = int(min(r, (bb[2] - bb[0]) / 2, (bb[3] - bb[1]) / 2))
        self.d.rounded_rectangle(
            bb, radius=max(1, r),
            fill=rgba(fill, a) if fill else None,
            outline=rgba(outline, a) if outline else None,
            width=width,
        )

    def card(self, b, r=14, fill=WHITE, a=1.0, shadow=True):
        """白卡 + 柔和落影（两段：远端更淡）。"""
        if shadow and a > 0.02:
            x0, y0, x1, y1 = b
            self.rr((x0, y0 + 6, x1, y1 + 6), r, fill=(214, 226, 242), a=0.55 * a)
            self.rr((x0 + 1, y0 + 3, x1 - 1, y1 + 3), r, fill=(226, 235, 247), a=0.7 * a)
        self.rr(b, r, fill=fill, outline=LINE, width=2, a=a)

    def pill(self, b, r, fill, text, f, color, a=1.0, pad=0):
        self.rr(b, r, fill=fill, a=a)
        self.text_center(b, text, f, color, a)

    def text(self, xy, s, f, color, a=1.0, anchor="la"):
        if a <= 0.01:
            return
        self.d.text((int(round(xy[0] - self.x0)), int(round(xy[1] - self.y0))),
                    s, font=f, fill=rgba(color, a), anchor=anchor)

    def text_center(self, b, s, f, color, a=1.0):
        cx = (b[0] + b[2]) / 2
        cy = (b[1] + b[3]) / 2
        self.text((cx, cy), s, f, color, a, anchor="mm")

    def line(self, pts, color, width=2, a=1.0):
        self.d.line([(int(x - self.x0), int(y - self.y0)) for x, y in pts],
                    fill=rgba(color, a), width=width)

    def poly(self, pts, fill, a=1.0):
        self.d.polygon([(int(x - self.x0), int(y - self.y0)) for x, y in pts],
                       fill=rgba(fill, a))

    def rect(self, b, fill, a=1.0):
        self.d.rectangle(self._box(b), fill=rgba(fill, a))

    def ellipse(self, b, fill=None, outline=None, width=1, a=1.0):
        self.d.ellipse(self._box(b),
                       fill=rgba(fill, a) if fill else None,
                       outline=rgba(outline, a) if outline else None, width=width)

    def paste(self, base: Image.Image):
        base.paste(self.img, (self.x0, self.y0), self.img)


# ── 静态底图（渐变 + 网格点 + 柔光），全片复用 ────────────────────────
def _make_bg() -> Image.Image:
    ys = np.linspace(0, 1, H)[:, None]
    top = np.array(BG_TOP, dtype=float)
    bot = np.array(BG_BOT, dtype=float)
    grad = top + (bot - top) * ys
    arr = np.repeat(grad[:, None, :], W, axis=1).astype(np.uint8)
    img = Image.fromarray(arr, "RGB").convert("RGBA")

    # 细网格点
    dots = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    for y in range(60, H, 56):
        for x in range(60, W, 56):
            dd.ellipse([x, y, x + 2, y + 2], fill=(196, 212, 234, 90))
    img.alpha_composite(dots)

    # 两团柔光
    for (cx, cy, rad, col, alpha) in [
        (1560, 60, 620, (255, 255, 255), 235),
        (170, 980, 560, (208, 228, 252), 120),
    ]:
        g = Image.new("RGBA", (rad * 2, rad * 2), (0, 0, 0, 0))
        gd = ImageDraw.Draw(g)
        for i in range(26, 0, -1):
            k = i / 26
            r = int(rad * k)
            gd.ellipse([rad - r, rad - r, rad + r, rad + r],
                       fill=(col[0], col[1], col[2], int(alpha * 0.05)))
        img.alpha_composite(g, (cx - rad, cy - rad))
    return img.convert("RGB")


BG: Image.Image | None = None
SEAM_W = 76
SEAM_RGB: Image.Image | None = None
SEAM_MASK: Image.Image | None = None


def _make_seam() -> tuple[Image.Image, Image.Image]:
    """进入页左缘的柔和投影（右深左浅），用于推入式换页。"""
    x = np.linspace(0, 1, SEAM_W)
    alpha = ((1 - x) ** 2.0 * 42).astype(np.uint8)
    mask = Image.fromarray(np.tile(alpha, (H, 1)), "L")
    return Image.new("RGB", (SEAM_W, H), (26, 40, 62)), mask


def make_base(sc: Scene, idx: int, total: int) -> tuple[Image.Image, int]:
    """返回（静态底图, 内容区上边界）。"""
    assert BG is not None
    img = BG.copy()
    d = ImageDraw.Draw(img)

    # 顶部装饰条
    d.rectangle([0, 0, W, 7], fill=(228, 237, 250))
    d.rectangle([0, 0, 470, 7], fill=BLUE)
    d.rectangle([470, 0, 560, 7], fill=(120, 170, 245))

    # kicker 胶囊
    fk = font(25, "bold")
    kw = measure(sc.kicker, fk)
    d.rounded_rectangle([ML, KICKER_Y, ML + kw + 44, KICKER_Y + 44], radius=22,
                        fill=(232, 242, 255))
    d.text((ML + 22, KICKER_Y + 9), sc.kicker, font=fk, fill=BLUE)

    # 主标题
    ft = font(sc.title_size, "bold")
    y = TITLE_Y
    for ln in wrap_w(sc.title, ft, CONTENT_W - 220):
        d.text((ML, y), ln, font=ft, fill=INK)
        y += int(sc.title_size * 1.28)

    # 右上角页码
    fp = font(26, "num")
    ptxt = f"{idx:02d} / {total:02d}"
    d.text((W - ML - measure(ptxt, fp), KICKER_Y + 8), ptxt, font=fp, fill=(184, 197, 214))

    content_top = max(y + 42, CONTENT_MIN_TOP)

    # 章节步进器
    d.line([(ML, STEP_Y - 18), (W - ML, STEP_Y - 18)], fill=(226, 234, 246), width=1)
    n = total
    seg = CONTENT_W // n
    for i, s in enumerate(SCENES):
        x = ML + i * seg
        active = i == idx - 1
        num_f = font(21, "bold")
        lab_f = font(23, "bold" if active else "reg")
        col = BLUE if active else MUTE
        d.text((x, STEP_Y), f"{i + 1:02d}", font=num_f, fill=col)
        d.text((x + 42, STEP_Y - 1), s.chapter, font=lab_f, fill=col)
        if active:
            d.rounded_rectangle([x, STEP_Y - 22, x + seg - 26, STEP_Y - 18], radius=2, fill=BLUE)

    # 底部红线
    fr = font(20)
    d.text((ML, REDLINE_Y),
           "红线：不自动发布 · PLM BOM 只读 · 安全件质量部本人签 · 仅工厂内网 · 禁止升维为平台 / 系统 / 中台",
           font=fr, fill=(158, 122, 62))
    return img, content_top


# ══════════════════════════════════════════════════════════════════════
# 各类场景渲染
# ══════════════════════════════════════════════════════════════════════
def r_title(L: Lay, sc: Scene, t: float, cue: dict[str, float], ct: int):
    x0, w = ML, CONTENT_W
    y = ct + 44          # 竖向上留白，让三件事块整体居中

    a = fade(t, cue["汽车零部件"])
    L.text((x0 + int((1 - a) * 30), y), sc.data["sub"], font(34, "light"), SUB, a)

    # 业务流链条
    a2 = fade(t, cue["我用七天交付"])
    fy = y + 78
    fx = x0 + int((1 - a2) * 30)
    for i, node in enumerate(sc.data["flow"]):
        fn = font(29, "bold")
        nw = measure(node, fn) + 44
        L.rr((fx, fy, fx + nw, fy + 58), 12, fill=(238, 245, 255), outline=(214, 229, 250), width=2, a=a2)
        L.text_center((fx, fy, fx + nw, fy + 58), node, fn, STEEL, a2)
        fx += nw
        if i < len(sc.data["flow"]) - 1:
            L.text((fx + 8, fy + 12), "›", font(32, "bold"), (150, 175, 205), a2)
            fx += 34

    # 三件事
    a3 = fade(t, cue["三件事"])
    gy = y + 200
    gap = 24
    cw = (CONTENT_W - gap * 2) // 3
    for i, (num, name, desc, tag) in enumerate(sc.data["agenda"]):
        ai = fade(t, cue["三件事"] + i * 0.28)
        cx = x0 + i * (cw + gap)
        off = int((1 - ai) * 26)
        L.card((cx, gy + off, cx + cw, gy + 200 + off), 16, a=ai)
        L.rect((cx + 2, gy + off + 2, cx + 6, gy + 200 + off - 2), BLUE, ai)
        L.text((cx + 34, gy + off + 26), num, font(26, "num"), (176, 197, 224), ai)
        L.text((cx + 34, gy + off + 62), name, font(42, "bold"), INK, ai)
        L.text((cx + 34, gy + off + 120), desc, font(25), SUB, ai)
        L.text((cx + 34, gy + off + 158), tag, font(21), (140, 158, 180), ai)

    # 底部规格条
    a4 = fade(t, cue["三分钟"])
    L.text((x0, gy + 240), sc.data["meta"], font(24), (128, 145, 168), a4)


def r_why(L: Lay, sc: Scene, t: float, cue: dict[str, float], ct: int):
    lw = 800
    rx = ML + lw + 60
    rw = W - ML - rx

    a0 = fade(t, cue["难的不是改"])
    L.text((ML, ct), "工艺员真正要回答的三个问题", font(25, "bold"), SUB, a0)
    fq = font(30, "bold")
    for i, q in enumerate(sc.data["qlist"]):
        ai = fade(t, cue["难的不是改"] + i * 0.42)
        y = ct + 50 + i * 104 + int((1 - ai) * 24)
        L.card((ML, y, ML + lw, y + 92), 14, a=ai)
        L.rr((ML + 26, y + 26, ML + 66, y + 66), 10, fill=(234, 243, 255), a=ai)
        L.text_center((ML + 26, y + 26, ML + 66, y + 66), str(i + 1), font(26, "bold"), BLUE, ai)
        L.text((ML + 88, y + 28), q, fq, INK, ai)

    # 事故卡
    a1 = fade(t, cue["去年两次事故"])
    ay = ct + int((1 - a1) * 24)
    L.card((rx, ay, rx + rw, ay + 186), 16, fill=AMBER_BG, a=a1)
    L.rect((rx + 2, ay + 2, rx + 8, ay + 184), AMBER, a1)
    tag, txt, big, sub = sc.data["accident"]
    L.text((rx + 36, ay + 26), tag, font(27, "bold"), AMBER, a1)
    L.text((rx + 36, ay + 76), txt, font(24), (140, 106, 58), a1)
    big, sub = sc.data["accident"][2], sc.data["accident"][3]
    L.text((rx + 36, ay + 118), big, font(54, "bold"), (188, 88, 24), a1)
    L.text((rx + 36 + measure(big, font(54, "bold")) + 16, ay + 148), sub, font(21), (168, 132, 82), a1)

    # 工时占比条
    a2 = fade(t, cue["编制只占工艺部"])
    by = ay + 210 + int((1 - a2) * 24)
    L.card((rx, by, rx + rw, by + 176), 16, a=a2)
    l1, pct, ratio, cap = sc.data["bar"]
    L.text((rx + 34, by + 24), l1, font(25, "bold"), INK, a2)
    L.text((rx + rw - 34 - measure(pct, font(40, "num")), by + 12), pct, font(40, "num"), BLUE, a2)
    tb = (rx + 34, by + 84, rx + rw - 34, by + 104)
    L.rr(tb, 10, fill=(230, 238, 250), a=a2)
    # 进度条从 0 长到目标值
    grow = ease_out((t - cue["编制只占工艺部"]) / 0.9)
    bx2 = tb[0] + (tb[2] - tb[0]) * ratio * grow
    if bx2 > tb[0] + 8:
        L.rr((tb[0], tb[1], bx2, tb[3]), 10, fill=BLUE, a=a2)
    L.text((rx + 34, by + 116), cap, font(21), SUB, a2)

    # 价值三词 + 指标徽章
    a3 = fade(t, cue["真正的价值"])
    vy = ct + 470
    fx = ML
    for i, v in enumerate(sc.data["values"]):
        ai = fade(t, cue["真正的价值"] + i * 0.3)
        fv = font(28, "bold")
        vw = measure(v, fv) + 56
        L.rr((fx, vy, fx + vw, vy + 68), 34, fill=(238, 246, 255), outline=(206, 226, 250), width=2, a=ai)
        L.ellipse((fx + 22, vy + 30, fx + 30, vy + 38), fill=GREEN, a=ai)
        L.text((fx + 40, vy + 18), v, fv, STEEL, ai)
        fx += vw + 18

    a4 = fade(t, cue["召回率"])
    bl = W - ML - 380
    L.card((bl, vy - 4, W - ML, vy + 72), 14, fill=(236, 244, 255), a=a4, shadow=False)
    L.text((bl + 26, vy + 8), sc.data["badge"][0], font(20), SUB, a4)
    L.text((bl + 26, vy + 34), sc.data["badge"][1], font(32, "bold"), BLUE_DK, a4)


def r_chain(L: Lay, sc: Scene, t: float, cue: dict[str, float], ct: int):
    # 否定式定调
    a0 = fade(t, cue["红线禁止升维"])
    fx = ML
    for bad in ["平台", "问答框"]:
        f = font(26, "bold")
        bw = measure(bad, f) + 76
        L.rr((fx, ct, fx + bw, ct + 54), 27, fill=(242, 245, 249), outline=(228, 234, 242), width=2, a=a0)
        L.text((fx + 18, ct + 12), "×", font(26, "bold"), (176, 186, 200), a0)
        L.text((fx + 46, ct + 12), bad, f, (150, 162, 180), a0)
        L.line([(fx + 46, ct + 28), (fx + 46 + measure(bad, f), ct + 28)], (170, 180, 195), 2, a0)
        fx += bw + 16
    L.text((fx + 12, ct + 12), "红线禁止升维，也不降成纯问答框", font(25), AMBER, a0)

    # 五节点
    nodes = sc.data["nodes"]
    n = len(nodes)
    gap = 22
    cw = (CONTENT_W - gap * (n - 1)) // n
    ty = ct + 96
    ch = 206
    appears = []
    for i, (code, label, detail, color) in enumerate(nodes):
        at = cue[code]
        appears.append(at)
        ai = fade(t, at)
        cx = ML + i * (cw + gap)
        off = int((1 - ai) * 30)
        L.card((cx, ty + off, cx + cw, ty + ch + off), 16, a=ai)
        L.rr((cx + 2, ty + off + 2, cx + cw - 2, ty + off + 54), 14, fill=color, a=ai)
        L.text((cx + 24, ty + off + 10), code, font(28, "bold"), WHITE, ai)
        L.text((cx + cw - 22 - measure("窄角色", font(19)),
                ty + off + 15), "窄角色", font(19), (255, 255, 255, 200), ai * 0.85)
        yy = ty + off + 78
        for ln in wrap_w(label, font(28, "bold"), cw - 44):
            L.text((cx + 22, yy), ln, font(28, "bold"), INK, ai)
            yy += 38
        L.text((cx + 22, yy + 14), detail, font(20), SUB, ai)
        if code == "A4":
            L.rr((cx + 20, ty + ch + off - 46, cx + cw - 20, ty + ch + off - 12), 17,
                 fill=(255, 244, 226), outline=(240, 214, 162), width=1, a=ai)
            L.text_center((cx + 20, ty + ch + off - 46, cx + cw - 20, ty + ch + off - 12),
                          "人工确认闸门", font(19, "bold"), AMBER, ai)
        # 箭头
        if i < n - 1:
            ai2 = fade(t, at + 0.18, 0.35)
            ax = cx + cw + 5
            ay = ty + ch // 2
            L.poly([(ax, ay - 2), (ax + gap - 12, ay - 2), (ax + gap - 12, ay - 11),
                    (ax + gap - 3, ay), (ax + gap - 12, ay + 11), (ax + gap - 12, ay + 2)],
                   (168, 191, 219), ai2)

    # 链路脉冲：卡片下方一条细导轨，光点沿链路循环，避免压住卡内文字
    rail_y = ty + ch + 16
    last = max(appears) + 0.85
    ar = fade(t, last, 0.5)
    if ar > 0.01:
        x_start = ML + cw // 2
        x_end = ML + (n - 1) * (cw + gap) + cw // 2
        L.line([(x_start, rail_y), (x_start + (x_end - x_start) * ar, rail_y)], (200, 216, 238), 2, ar)
        if t > last + 0.3:
            per = 3.6
            ph = ((t - last - 0.3) % per) / per
            px = x_start + (x_end - x_start) * ph
            g = math.sin(math.pi * ph)
            L.ellipse((px - 7, rail_y - 7, px + 7, rail_y + 7), fill=rgba(BLUE, 0.8 * g))
            L.ellipse((px - 17, rail_y - 17, px + 17, rail_y + 17),
                      outline=rgba(BLUE, 0.2 * g), width=2)

    # 共用约定
    a3 = fade(t, cue["共用六张表"])
    ny = ty + ch + 44
    fx = ML
    for i, note in enumerate(sc.data["notes"]):
        ai = fade(t, cue["共用六张表"] + i * 0.25)
        f = font(24, "bold")
        nw = measure(note, f) + 52
        L.rr((fx, ny, fx + nw, ny + 56), 28, fill=WHITE, outline=LINE, width=2, a=ai)
        L.ellipse((fx + 18, ny + 25, fx + 24, ny + 31), fill=BLUE, a=ai)
        L.text((fx + 34, ny + 14), note, f, STEEL, ai)
        fx += nw + 16


def r_design(L: Lay, sc: Scene, t: float, cue: dict[str, float], ct: int):
    rows = sc.data["rows"]
    keys = ["第一", "第二", "第三"]
    h, gap = 162, 18
    for i, (num, name, details, tag) in enumerate(rows):
        at = cue[keys[i]]
        ai = fade(t, at)
        y = ct + i * (h + gap) + int((1 - ai) * 28)
        L.card((ML, y, W - ML, y + h), 16, a=ai)
        L.rect((ML + 2, y + 2, ML + 8, y + h - 2), BLUE if i < 2 else AMBER, ai)
        L.text((ML + 40, y + 20), num, font(30, "num"), (186, 204, 228), ai)
        L.text((ML + 40, y + 66), name, font(38, "bold"), INK, ai)
        yy = y + 30
        for ln in details:
            L.text((ML + 300, yy), ln, font(26), (62, 78, 99), ai)
            yy += 40
        # 右侧标签
        ft = font(21, "bold")
        tw = measure(tag, ft) + 40
        L.rr((W - ML - 40 - tw, y + h - 56, W - ML - 40, y + h - 22), 17,
             fill=(255, 247, 232) if i == 2 else (238, 246, 255),
             outline=(240, 214, 162) if i == 2 else (208, 227, 250), width=1, a=ai)
        L.text_center((W - ML - 40 - tw, y + h - 56, W - ML - 40, y + h - 22), tag, ft,
                      AMBER if i == 2 else STEEL, ai)


def r_stats(L: Lay, sc: Scene, t: float, cue: dict[str, float], ct: int):
    stats = sc.data["stats"]
    n = len(stats)
    gap = 24
    cw = (CONTENT_W - gap * (n - 1)) // n
    ch = 252
    keys = ["recall@5", "BOM 对象召回", "依据文档召回"]
    for i, (val, unit, label, sub, tag) in enumerate(stats):
        at = cue[keys[i]]
        ai = fade(t, at)
        cx = ML + i * (cw + gap)
        y = ct + int((1 - ai) * 26)
        color = GREEN if tag == "good" else AMBER
        L.card((cx, y, cx + cw, y + ch), 18, a=ai)
        L.rr((cx + 2, y + 2, cx + cw - 2, y + 8), 3, fill=color, a=ai)
        # 数字滚动
        p = ease_out((t - at) / 0.85)
        cur = int(round(val * p))
        num = f"{cur}{unit}"
        fn = font(96, "num")
        L.text((cx + 40, y + 36), num, fn, color, ai)
        L.text((cx + 40, y + 148), label, font(27, "bold"), INK, ai)
        L.text((cx + 40, y + 192), sub, font(21), SUB, ai)
        if i == n - 1:
            L.rr((cx + cw - 158, y + 28, cx + cw - 34, y + 66), 19,
                 fill=(230, 245, 238), outline=(150, 205, 180), width=1, a=ai)
            L.text_center((cx + cw - 158, y + 28, cx + cw - 34, y + 66), "已修复",
                          font(20, "bold"), GREEN, ai)

    keys2 = ["早期", "修复", "如实说明"]
    ny = ct + ch + 40
    for i, note in enumerate(sc.data["notes"]):
        ai = fade(t, cue[keys2[i]])
        y = ny + i * 52 + int((1 - ai) * 16)
        mark = "→" if i < 2 else "·"
        L.text((ML + 4, y), mark, font(24, "bold"), BLUE if i < 2 else MUTE, ai)
        L.text((ML + 40, y), note, font(25), (62, 78, 99) if i < 2 else SUB, ai)


def r_feedback(L: Lay, sc: Scene, t: float, cue: dict[str, float], ct: int):
    items = sc.data["items"]
    keys = ["钩子正则", "43 项全绿", "RENAME TABLE", "安全件排他", "模型路径"]
    h, gap = 62, 9
    for i, txt in enumerate(items):
        ai = fade(t, cue[keys[i]])
        y = ct + i * (h + gap) + int((1 - ai) * 22)
        L.rr((ML, y, W - ML, y + h), 12, fill=(255, 253, 250), outline=(243, 231, 214), width=1, a=ai)
        L.rr((ML + 16, y + 15, ML + 46, y + h - 15), 8, fill=(253, 238, 232), a=ai)
        L.text_center((ML + 16, y + 15, ML + 46, y + h - 15), "!", font(22, "bold"), (194, 96, 60), ai)
        L.text((ML + 66, y + 15), txt, font(26), (72, 60, 48), ai)
        L.text((W - ML - 30 - measure("未固化 → 已固化进技能规则", font(19)),
                y + 19), "已固化进技能规则", font(19), (170, 150, 122), ai * 0.9)

    aq = fade(t, cue["体会最深"], 0.7)
    qy = ct + 5 * (h + gap) + 24
    L.card((ML, qy, W - ML, qy + 148), 16, fill=(247, 250, 255), a=aq)
    L.rect((ML + 2, qy + 2, ML + 8, qy + 146), BLUE, aq)
    L.text((ML + 44, qy + 30), sc.data["quote"], font(38, "bold"), BLUE_DK, aq)
    L.text((ML + 44, qy + 96), sc.data["quote_src"], font(22), SUB, aq)


RENDERERS = {
    "title": r_title,
    "why": r_why,
    "chain": r_chain,
    "design": r_design,
    "stats": r_stats,
    "feedback": r_feedback,
}


# ══════════════════════════════════════════════════════════════════════
# 配音：edge-tts 神经音色（带词级时间戳），失败回退 SAPI
# ══════════════════════════════════════════════════════════════════════
def _norm_chars(s: str) -> str:
    return "".join(ch for ch in s if ch.isalnum())


def align_cues(narration: str, marks: list[tuple[float, str]], cues: list[str],
               duration: float) -> dict[str, float]:
    """把线索短语映射到配音时间轴：词级时间戳 → 片段起点秒数。"""
    joined, times = "", []
    for t, w in marks:
        joined += w
        times.extend([t] * len(w))

    nj, nt = "", []
    for i, ch in enumerate(joined):
        if ch.isalnum():
            nj += ch
            nt.append(times[i])

    out: dict[str, float] = {}
    for k, c in enumerate(cues):
        key = _norm_chars(c)
        pos = nj.find(key) if key else -1
        if pos >= 0:
            out[c] = nt[pos]
        else:  # 兜底：均匀分布在后 85% 时长内
            out[c] = duration * (0.06 + 0.82 * (k / max(1, len(cues))))
    return out


def cap_gaps(cues: dict[str, float], max_gap: float = 5.5, first_max: float = 1.3) -> dict[str, float]:
    """把出场节奏收紧：台词只覆盖到某处时，元素可以提前亮，但不能让画面长时间空着。"""
    out: dict[str, float] = {}
    prev = 0.0
    for i, (k, v) in enumerate(cues.items()):
        t = min(v, first_max) if i == 0 else min(v, prev + max_gap)
        t = max(t, prev + 0.25 if i else 0.35)
        out[k] = t
        prev = t
    return out


async def tts_edge(text: str, voice: str, rate: str) -> tuple[bytes, list[tuple[float, str]]]:
    import edge_tts
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    buf = bytearray()
    marks: list[tuple[float, str]] = []
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            buf += chunk["data"]
        elif chunk["type"] == "WordBoundary":
            marks.append((chunk["offset"] / 1e7, chunk["text"]))
    return bytes(buf), marks


def tts_sapi(text: str, path: Path) -> None:
    import pyttsx3
    engine = pyttsx3.init()
    voices = [v for v in engine.getProperty("voices") if "ZH-CN" in v.id]
    if voices:
        engine.setProperty("voice", voices[0].id)
    engine.setProperty("rate", 168)
    engine.save_to_file(text, str(path))
    engine.runAndWait()


def wav_duration(path: Path) -> float:
    import wave
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


# ── 配音人性化：逐句断句 + 停顿变化 + 气口 + 母带 ──────────────────────
# 「AI 味」不是音色问题，是三个可测量的偏差：
#   1) 频谱：齿音 6~8kHz 偏亮、低频薄、无房间反射 → 听感「贴脸且干」
#   2) 时间：句间是数字静音（-∞dB）、停顿等长 → 真实人声有底噪与呼吸
#   3) 语调：整段同一情绪强度，无气口选择
# 下面三条分别对应处置；音色本身由 --voice 决定。
MASTER = (
    "highpass=f=82,"
    "equalizer=f=220:t=q:w=1.0:g=2,"          # 低频加温，去掉单薄感
    "equalizer=f=3200:t=q:w=1.4:g=-1.2,"
    "equalizer=f=7500:t=q:w=2.0:g=-3,"        # 压齿音，去掉刺耳
    "acompressor=threshold=-18dB:ratio=2.6:attack=10:release=200:makeup=2,"
    "aecho=0.9:0.55:26:0.06,"                 # 极短房间反射，模拟非消声室
    "loudnorm=I=-16:TP=-1.5:LRA=11"
)
PAUSE_SEQ = (0.46, 0.34, 0.54, 0.38, 0.44)    # 句间停顿交替，破掉等长节奏
BREATH_LEN = 0.34
BREATH_GAP = 0.10


def split_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[。！？])", text) if s.strip()]


def _silence_wav(ff: str, sec: float, path: Path) -> None:
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "anullsrc=r=48000:cl=mono", "-t", f"{sec:.3f}",
                    "-c:a", "pcm_s16le", str(path)], check=True)


def _breath_wav(ff: str, path: Path) -> None:
    """气口：窄带噪声 + 起落包络，压到 -33dB，像换气而非噪声。"""
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "anoisesrc=c=pink:r=48000:a=0.5",
                    "-af", "bandpass=f=900:width_type=h:w=1400,"
                           "afade=t=in:st=0:d=0.10,afade=t=out:st=0.20:d=0.14,"
                           "volume=-33dB,atrim=0:0.34",
                    "-ac", "1", "-c:a", "pcm_s16le", str(path)], check=True)


def synth_scene_tts(sc: "Scene", voice: str, rate: str, breath: bool,
                    ff: str) -> list[tuple[float, str]]:
    """逐句合成后按句重排停顿（并插入气口），返回整段相对时间戳。"""
    tmp = AUDIO_DIR / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    sents = split_sentences(sc.narration)
    parts: list[Path] = []
    marks: list[tuple[float, str]] = []
    acc = 0.0
    br = tmp / "breath.wav"
    if breath:
        _breath_wav(ff, br)

    for i, s in enumerate(sents):
        mp3, wav = tmp / f"s{i}.mp3", tmp / f"s{i}.wav"
        data, m = asyncio.run(tts_edge(s, voice, rate))
        mp3.write_bytes(data)
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(mp3),
                        "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)], check=True)
        dur = wav_duration(wav)
        marks.extend((round(t + acc, 3), txt) for t, txt in m)
        parts.append(wav)
        acc += dur

        if i < len(sents) - 1:
            if breath and i % 2 == 0:
                parts.append(br)
                acc += BREATH_LEN
                gap = tmp / "gap.wav"
                _silence_wav(ff, BREATH_GAP, gap)
                parts.append(gap)
                acc += BREATH_GAP
            else:
                sec = PAUSE_SEQ[i % len(PAUSE_SEQ)]
                gap = tmp / "gap.wav"
                _silence_wav(ff, sec, gap)
                parts.append(gap)
                acc += sec

    lst = tmp / "seq.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    out = AUDIO_DIR / f"{sc.key}.tts.wav"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(lst), "-c", "copy", str(out)], check=True)
    # 分句中间文件留在 audio/tmp/ 由收尾统一清理（逐文件删除会触发批量删除护栏）
    return marks


# ══════════════════════════════════════════════════════════════════════
# 主流程
# ══════════════════════════════════════════════════════════════════════
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default="zh-CN-XiaoxiaoNeural")
    ap.add_argument("--rate", default="-2%")
    ap.add_argument("--sapi", action="store_true", help="强制本地 SAPI 音色")
    ap.add_argument("--no-breath", action="store_false", dest="breath",
                    help="句间不加气口（默认加）")
    args = ap.parse_args()

    global BG, SEAM_RGB, SEAM_MASK
    BG = _make_bg()
    SEAM_RGB, SEAM_MASK = _make_seam()

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    FRAME_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    total = len(SCENES)

    # 1. 配音 + 时间戳 ─────────────────────────────────────────────────
    print(f"[1/4] 合成配音（{('SAPI 本地' if args.sapi else args.voice)} · 逐句断句"
          f"{' + 气口' if args.breath else ''}）...")
    audio: list[Path] = []
    marks_all: dict[str, list[tuple[float, str]]] = {}
    for sc in SCENES:
        tts_wav = AUDIO_DIR / f"{sc.key}.tts.wav"
        sig_file = AUDIO_DIR / f"{sc.key}.marks.json"
        sig = hashlib.sha1(
            f"{sc.narration}|{args.voice}|{args.rate}|{PAUSE_SEQ}|{args.breath}".encode("utf-8")
        ).hexdigest()

        marks: list[tuple[float, str]] = []
        mp3_file = AUDIO_DIR / f"{sc.key}.mp3"
        if args.sapi:
            tts_sapi(sc.narration, tts_wav)
        else:
            cached = None
            if sig_file.exists() and (mp3_file.exists() or tts_wav.exists()):
                try:
                    old = json.loads(sig_file.read_text(encoding="utf-8"))
                    if old.get("sig") == sig:
                        cached = [(m[0], m[1]) for m in old["marks"]]
                except Exception:
                    cached = None
            if cached is not None:
                marks = cached
                # 离线重建只需 mp3 + marks；从 mp3 还原 tts.wav，不再依赖中间 wav 留存。
                if mp3_file.exists():
                    subprocess.run(
                        [ffmpeg, "-y", "-loglevel", "error", "-i", str(mp3_file),
                         "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(tts_wav)],
                        check=True,
                    )
            else:
                try:
                    marks = synth_scene_tts(sc, args.voice, args.rate, args.breath, ffmpeg)
                except Exception as exc:  # 断网 / 服务异常 → 回退 SAPI
                    print(f"  ! 神经配音失败（{type(exc).__name__}），回退 SAPI：{sc.key}")
                    tts_sapi(sc.narration, tts_wav)
                    marks = []
                else:
                    sig_file.write_text(
                        json.dumps({"sig": sig, "marks": marks}, ensure_ascii=False),
                        encoding="utf-8")
                    # 同步刷新 mp3 缓存：下一轮只需 mp3 + marks 即可离线重建，
                    # 避免旁白改动后旧 mp3 与新 marks 错配。
                    subprocess.run(
                        [ffmpeg, "-y", "-loglevel", "error", "-i", str(tts_wav),
                         "-codec:a", "libmp3lame", "-q:a", "2", str(mp3_file)],
                        check=True,
                    )
        marks_all[sc.key] = marks

        # 尾部留白（同时承载段落转场）
        pad = AUDIO_DIR / f"{sc.key}.wav"
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(tts_wav),
                        "-af", f"apad=pad_dur={GAP}", "-ar", "48000", "-ac", "1",
                        "-c:a", "pcm_s16le", str(pad)], check=True)
        audio.append(pad)
        print(f"  - {sc.key}: {wav_duration(pad):5.1f}s  句数 {len(split_sentences(sc.narration))}")

    # 2. 拼整轨 → 母带（压齿音 / 加温 / 房间感 / 轻压缩）→ 响度归一 ────
    print("[2/4] 拼接音轨 + 母带处理 + 响度归一（-16 LUFS）...")
    lst = AUDIO_DIR / "concat_audio.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in audio), encoding="utf-8")
    full_raw = AUDIO_DIR / "full_raw.wav"
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(lst), "-c", "copy", str(full_raw)], check=True)
    full = AUDIO_DIR / "full.wav"
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(full_raw),
                    "-af", MASTER, "-ar", "48000", "-ac", "1",
                    "-c:a", "pcm_s16le", str(full)], check=True)

    starts, acc = [], 0.0
    for p in audio:
        starts.append(acc)
        acc += wav_duration(p)
    total_dur = acc
    n_frames = int(round(total_dur * FPS))
    print(f"  总时长 {total_dur:.1f}s（{total_dur/60:.2f} 分钟）· {n_frames} 帧 @ {FPS}fps")

    # 3. 逐帧渲染 + 直接编码 ─────────────────────────────────────────
    print("[3/4] 渲染画面 ...")
    cmd = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(full),
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-level", "4.1", "-g", "60",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest", str(OUT),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    # 预计算每个场景的静态底图与线索时间
    bases, tops, cues_abs = [], [], []
    for i, sc in enumerate(SCENES, 1):
        base, ct = make_base(sc, i, total)
        bases.append(base)
        tops.append(ct)
        cues_abs.append(cap_gaps(align_cues(sc.narration, marks_all[sc.key], CUES[sc.key],
                                            wav_duration(audio[i - 1]))))

    def compose(si: int, lt: float, t_global: float) -> Image.Image:
        """渲染第 si 段的某一时刻（lt 为段内时间，可为负＝尚未开始）。"""
        sc = SCENES[si]
        frame = bases[si].copy()
        lay = Lay((0, tops[si], W, CONTENT_BOTTOM))
        RENDERERS[sc.kind](lay, sc, lt, cues_abs[si], tops[si])
        lay.paste(frame)
        d = ImageDraw.Draw(frame)
        d.rectangle([ML, PROG_Y, W - ML, PROG_Y + 4], fill=(223, 232, 245))
        pw = int((W - ML * 2) * min(1.0, max(0.0, t_global / total_dur)))
        if pw > 0:
            d.rectangle([ML, PROG_Y, ML + pw, PROG_Y + 4], fill=BLUE)
        return frame

    for f in range(n_frames):
        t = f / FPS
        si = 0
        while si < total - 1 and t >= starts[si + 1]:
            si += 1
        lt = t - starts[si]

        frame = compose(si, lt, t)
        # 段落转场：整页推入（上一页左移出屏、下一页自右进入），页与页不重叠
        if si + 1 < total:
            edge = starts[si + 1] - TRANS
            if t > edge:
                p = (t - edge) / TRANS
                p = p * p * (3 - 2 * p)            # smoothstep：起停都缓
                dx = int(round(W * p))
                nxt = compose(si + 1, t - starts[si + 1], t)
                canvas = Image.new("RGB", (W, H), BG_BOT)
                canvas.paste(frame, (-dx, 0))
                canvas.paste(nxt, (W - dx, 0))
                # 页边投影，给平移一点层次
                if 0 < dx < W:
                    canvas.paste(SEAM_RGB, (W - dx - SEAM_W, 0), SEAM_MASK)
                frame = canvas

        proc.stdin.write(frame.tobytes())
        if f % 600 == 0:
            print(f"  {f}/{n_frames} 帧 · {t:6.1f}s")

    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit("ffmpeg 编码失败")

    size_mb = OUT.stat().st_size / (1024 * 1024)
    print(f"\n[4/4] 完成：{OUT}")
    print(f"  {total_dur:.1f}s（{int(total_dur//60)}:{int(total_dur%60):02d}）· {size_mb:.1f} MB · {W}x{H}@{FPS}fps")


if __name__ == "__main__":
    main()
