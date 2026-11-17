# -*- coding: utf-8 -*-
"""D7 讲解视频构建脚本（完全离线、可复现）。

画面：PIL 绘制 1280x720 中文分场景幻灯片，配色沿用项目主题（Ant 蓝 #1677ff + 钢蓝 #2f6b9d）。
配音：Windows SAPI 中文音色 Huihui（pyttsx3），不联网、不下载模型。
合成：imageio-ffmpeg 自带 ffmpeg 二进制，图片 + 音频 → MP4。

运行：uv run python docs/assets/video/build_video.py
输出：docs/assets/video/ecn_radar_explainer.mp4
依赖：pillow / pyttsx3 / comtypes / imageio-ffmpeg（均为本地包，不写入 pyproject）。
"""
from __future__ import annotations

import os
import subprocess
import textwrap
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg
import pyttsx3
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
AUDIO_DIR = HERE / "audio"
FRAME_DIR = HERE / "frames"
OUT = HERE / "ecn_radar_explainer.mp4"

W, H = 1280, 720
FPS = 24

# 主题色（来自 frontend/src/theme.css）
BLUE = (22, 119, 255)      # #1677ff Ant 蓝
STEEL = (47, 107, 157)     # #2f6b9d 钢蓝
INK = (24, 38, 58)         # 深墨色正文
SUB = (90, 104, 124)       # 次要灰
BG = (246, 249, 253)       # 浅蓝白底
CARD = (255, 255, 255)
AMBER = (180, 110, 20)     # 红线琥珀
GREEN = (22, 140, 90)

FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"


@dataclass
class Scene:
    key: str
    kicker: str
    title: str
    bullets: list[str]
    narration: str
    kind: str = "bullets"   # bullets | stats | chain | closing
    stats: list[tuple[str, str, str]] | None = None  # (value, label, color-tag)


SCENES: list[Scene] = [
    Scene(
        key="01_title",
        kicker="结课实战项目 · B1",
        title="ECN 影响雷达",
        bullets=[
            "汽车零部件 Tier1 ｜ 工艺变更影响范围核对",
            "一条从录入、核对、会签到台账发布的业务闭环",
            "五个窄角色智能体 · 六张业务表 · MCP + RAG + 本地模型",
        ],
        narration="各位老师好，我做的题目是 B1，汽车零部件 Tier1 的 ECN 工艺变更影响范围核对，项目叫 ECN 影响雷达。我用七天交付了一条从录入、影响清单、人工确认、会签到台账发布的完整业务闭环。接下来用三分钟讲三件事：为什么做、怎么做、做得怎么样。",
        kind="closing",
    ),
    Scene(
        key="02_why",
        kicker="为什么做",
        title="价值不在省人力，在降低漏列风险",
        bullets=[
            "难点：一次改动影响哪些零件 / 作业指导书 / 哪些部门会签",
            "去年两次事故：漏列作业指导书，车间照旧版生产，报废约 11 万",
            "ECN 编制仅占工艺部工时 4.0%~5.7%，不是人力瓶颈",
            "价值：有据可查、有人签字、可追溯 → 主指标是召回率",
        ],
        narration="先说为什么做。工艺员改一张 ECN，难的不是改，而是回答：影响哪些零件、哪些作业指导书、通知哪几个部门会签。去年两次事故都是漏列作业指导书，车间照旧版生产，报废约 11 万。所以这个项目的价值不是省人力，ECN 编制只占工艺部工时百分之四到五；真正的价值是降低漏列风险、有据可查、能追溯。这也决定了验收主指标是召回率：漏列不可接受、误列可以接受。",
    ),
    Scene(
        key="03_agents",
        kicker="怎么做 · 动作链",
        title="五个窄角色智能体，钉在同一条链上",
        bullets=[],
        narration="我没有做成平台或问答框，红线禁止升维。我做的是同一条链上的五个窄角色智能体：A1 解析要点，A2 查 BOM 邻域召回候选，A3 用 RAG 补上出自哪份文件第几页，A4 合并清单并停在人工确认闸门，A5 管四方会签和台账。它们共用六张表和同一批 MCP 工具，谁也不各自建页面、不新增业务域。",
        kind="chain",
    ),
    Scene(
        key="04_design",
        kicker="怎么做 · 三个关键设计",
        title="召回优先 · 权在人对 · 红线进代码",
        bullets=[
            "召回优先：阈值往多列偏，误列由人工在确认页删掉",
            "AI 只找影响项、给出处；签字发布权始终留给人",
            "人工确认闸门在提交会签之前；会签 append-only 留痕",
            "台账后默认停 logged，最后一击必须人来点",
            "安全件质量本人签 / 管理员不得代签 / BOM 只读 / 不自动发布",
        ],
        narration="这里有三个关键设计。第一，召回优先，阈值往多列偏，误列由人工删掉。第二，AI 只找影响项、给出处，签字和发布权始终留给人：提交会签前有唯一不可绕过的人工确认，会签 append-only 留痕，登记台账后停在有签无发状态，最后一击必须人点。第三，红线写进代码：安全件必须质量部本人签、管理员不得代签、BOM 只读、不自动发布，都做成可执行校验和工具执行前的钩子。",
    ),
    Scene(
        key="05_eval",
        kicker="做得怎么样 · 全部实测可复跑",
        title="召回率主指标：两高一低，如实归因",
        bullets=[
            "检索召回 recall@5：13 组全中 = 100%（页码精确率 92%）",
            "端到端 BOM 对象召回：4/4 = 100%（含替代料边界）",
            "端到端依据文档召回：1/7 ≈ 14% ← 唯一短板",
            "归因：检索器本身 100%，瓶颈在 A3 查询构造与候选来源",
            "改进方向已写入文档，未包装成已解决",
        ],
        narration="数据全部实测。检索召回 recall@5 是 13 组全中、百分之百；端到端 BOM 对象召回 4 比 4、也是百分之百，包含替代料边界。但我诚实说一个短板：端到端依据文档召回只有 1 比 7，约百分之十四。归因是瓶颈不在检索器，而在 A3 的查询构造和候选来源，工序卡、检具、通用 SOP 没做成独立候选；改进方向写进文档，但没包装成已解决。另外如实说明：离线向量无语义泛化，2B 模型只做抽取、决策全由规则负责。",
        kind="stats",
        stats=[
            ("100%", "检索召回 recall@5（13/13）", "good"),
            ("100%", "端到端 BOM 对象（4/4）", "good"),
            ("14%", "依据文档召回（1/7）· 已归因", "warn"),
        ],
    ),
    Scene(
        key="06_feedback",
        kicker="七天回顾 · 七轮反馈循环",
        title="全绿 ≠ 正确，正确 ≠ 覆盖全部业务变体",
        bullets=[
            "钩子正则尾部词边界漏检 → 规则误放行",
            "43/43 全绿，仍查出 4 个严重缺陷（运行期绿灯 ≠ 口径正确）",
            "RENAME TABLE 未覆盖（没被拦 ≠ 合规）",
            "安全件排他实现导致业务链死锁（全绿 ≠ 覆盖业务变体）",
            "模型路径全被兜底吃掉（绿灯 ≠ 功能真跑起来）",
            "每轮先更新技能规则，再同任务复跑通过",
        ],
        narration="七天里我经历七轮反馈循环：钩子正则尾部词边界漏检、43 项全绿却查出四个严重缺陷、RENAME TABLE 结构变更没被拦、安全件排他实现导致业务链死锁、模型路径全被兜底吃掉。每次都是靠重新审视业务口径发现的，把坑固化进技能规则后同任务复跑通过。体会最深的一句话是：运行期全绿，不等于口径正确；口径正确，也不等于覆盖全部业务变体。我的项目就讲到这里，谢谢各位老师。",
        kind="closing",
    ),
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def wrap_cn(text: str, max_chars: int) -> list[str]:
    """按中文字符宽度粗切行，尽量在标点处断行。"""
    lines: list[str] = []
    cur = ""
    for ch in text:
        cur += ch
        if len(cur) >= max_chars and ch in "，。、；：）」％% ":
            lines.append(cur.strip())
            cur = ""
        elif len(cur) >= max_chars + 6:
            lines.append(cur.strip())
            cur = ""
    if cur.strip():
        lines.append(cur.strip())
    return lines


def rounded(draw: ImageDraw.ImageDraw, box, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def render_scene(sc: Scene, index: int, total: int) -> Path:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # 顶部装饰条
    d.rectangle([0, 0, W, 10], fill=STEEL)
    d.rectangle([0, 0, int(W * 0.32), 10], fill=BLUE)

    # 左上角小标签
    d.text((64, 42), sc.kicker, font=font(24, bold=True), fill=BLUE)

    # 主标题
    title_lines = wrap_cn(sc.title, 26)
    y = 84
    for line in title_lines:
        d.text((64, y), line, font=font(46, bold=True), fill=INK)
        y += 60

    # 右上角页码
    page_txt = f"{index:02d} / {total:02d}"
    tw = d.textbbox((0, 0), page_txt, font=font(20))[2]
    d.text((W - 64 - tw, 48), page_txt, font=font(20), fill=SUB)

    body_top = max(y + 24, 210)

    if sc.kind == "chain":
        # 五节点横向动作链
        nodes = [
            ("A1", "ECN 要点解析", BLUE),
            ("A2", "BOM 邻域召回", STEEL),
            ("A3", "RAG 补依据出处", STEEL),
            ("A4", "合并 + 人工确认", AMBER),
            ("A5", "会签与台账", BLUE),
        ]
        n = len(nodes)
        gap = 22
        card_w = (W - 128 - gap * (n - 1)) // n
        cx = 64
        for i, (code, label, color) in enumerate(nodes):
            rounded(d, [cx, body_top + 30, cx + card_w, body_top + 210], 14, CARD, outline=(220, 228, 240), width=2)
            rounded(d, [cx, body_top + 30, cx + card_w, body_top + 84], 14, color)
            ct = d.textbbox((0, 0), code, font=font(30, bold=True))
            d.text((cx + (card_w - ct[2]) // 2, body_top + 44), code, font=font(30, bold=True), fill=(255, 255, 255))
            for j, ln in enumerate(wrap_cn(label, 7)):
                ltw = d.textbbox((0, 0), ln, font=font(20, bold=True))[2]
                d.text((cx + (card_w - ltw) // 2, body_top + 108 + j * 34), ln, font=font(20, bold=True), fill=INK)
            if i < n - 1:
                ax = cx + card_w + 2
                d.polygon([(ax, body_top + 118), (ax + gap - 4, body_top + 108), (ax + gap - 4, body_top + 128)], fill=STEEL)
            cx += card_w + gap

        # 底部要点
        notes = [
            "共用 6 张业务表 + 同一批 MCP 工具，不各自建页面、不新增业务域",
            "A3 用 RAG（doc_search）· A2/A4/A5 用业务库工具",
        ]
        ny = body_top + 250
        for t in notes:
            d.ellipse([64, ny + 10, 78, ny + 24], fill=BLUE)
            d.text((92, ny), t, font=font(24), fill=INK)
            ny += 52

    elif sc.kind == "stats":
        # 三张大数字卡
        n = len(sc.stats or [])
        gap = 24
        card_w = (W - 128 - gap * (n - 1)) // n
        cx = 64
        for value, label, tag in sc.stats or []:
            rounded(d, [cx, body_top + 20, cx + card_w, body_top + 230], 16, CARD, outline=(220, 228, 240), width=2)
            d.rectangle([cx, body_top + 20, cx + card_w, body_top + 28], fill=GREEN if tag == "good" else AMBER)
            color = GREEN if tag == "good" else AMBER
            vtw = d.textbbox((0, 0), value, font=font(72, bold=True))[2]
            d.text((cx + (card_w - vtw) // 2, body_top + 56), value, font=font(72, bold=True), fill=color)
            for j, ln in enumerate(wrap_cn(label, 11)):
                ltw = d.textbbox((0, 0), ln, font=font(20))[2]
                d.text((cx + (card_w - ltw) // 2, body_top + 148 + j * 30), ln, font=font(20), fill=SUB)
            cx += card_w + gap

        ny = body_top + 266
        for t in sc.bullets[3:]:
            d.ellipse([64, ny + 10, 78, ny + 24], fill=BLUE)
            d.text((92, ny), t, font=font(23), fill=INK)
            ny += 44

    else:
        # 通用 bullet 列表
        ny = body_top
        for t in sc.bullets:
            wrapped = wrap_cn(t, 40)
            d.ellipse([64, ny + 12, 80, ny + 28], fill=BLUE if sc.kind != "closing" else AMBER)
            for k, ln in enumerate(wrapped):
                d.text((96, ny + k * 38), ln, font=font(26, bold=(k == 0)), fill=INK if k == 0 else SUB)
            ny += max(52, 38 * len(wrapped) + 16)

    # 底部红线常驻条
    rounded(d, [64, H - 66, W - 64, H - 26], 8, (255, 249, 235), outline=(240, 214, 160), width=1)
    d.text((80, H - 57), "红线：不自动发布 · PLM BOM 只读 · 安全件质量本人签 · 仅工厂内网 · 禁止升维平台/系统/中台",
           font=font(19), fill=AMBER)

    out = FRAME_DIR / f"{sc.key}.png"
    img.save(out)
    return out


def synthesize_tts(text: str, wav_path: Path) -> None:
    engine = pyttsx3.init()
    voices = [v for v in engine.getProperty("voices") if "ZH-CN" in v.id]
    if voices:
        engine.setProperty("voice", voices[0].id)
    engine.setProperty("rate", 168)
    engine.save_to_file(text, str(wav_path))
    engine.runAndWait()
    if not wav_path.exists() or wav_path.stat().st_size < 1000:
        raise RuntimeError(f"TTS 未产出有效音频: {wav_path}")


def wav_duration(wav: Path) -> float:
    import wave
    with wave.open(str(wav), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def main() -> None:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    FRAME_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    total = len(SCENES)

    print(f"[1/3] 绘制 {total} 张中文画面 ...")
    for i, sc in enumerate(SCENES, 1):
        p = render_scene(sc, i, total)
        print(f"  - {p.name}")

    print("[2/3] 合成中文配音（SAPI Huihui，离线）...")
    wavs: list[Path] = []
    for i, sc in enumerate(SCENES, 1):
        wav = AUDIO_DIR / f"{sc.key}.wav"
        synthesize_tts(sc.narration, wav)
        dur = wav_duration(wav)
        wavs.append(wav)
        print(f"  - {sc.key}: {dur:.1f}s")

    print("[3/3] ffmpeg 拼接画面 + 音频 → MP4 ...")
    # 为每个场景生成与配音等长的静态片段
    segs: list[Path] = []
    for (sc, wav) in zip(SCENES, wavs):
        dur = wav_duration(wav) + 0.6  # 尾部留白
        frame = FRAME_DIR / f"{sc.key}.png"
        seg = FRAME_DIR / f"{sc.key}.mp4"
        cmd = [
            ffmpeg, "-y", "-loglevel", "error",
            "-loop", "1", "-i", str(frame),
            "-i", str(wav),
            "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k",
            "-af", f"apad,atrim=0:{dur:.3f}",
            "-t", f"{dur:.3f}",
            "-r", str(FPS), "-shortest", str(seg),
        ]
        subprocess.run(cmd, check=True)
        segs.append(seg)

    # concat 列表
    list_file = FRAME_DIR / "concat.txt"
    list_file.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs), encoding="utf-8")
    subprocess.run([
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(list_file),
        "-c", "copy", str(OUT),
    ], check=True)

    size_mb = OUT.stat().st_size / (1024 * 1024)
    total_dur = sum(wav_duration(w) + 0.6 for w in wavs)
    print(f"\n完成：{OUT}")
    print(f"总时长 ≈ {total_dur:.1f}s（{total_dur/60:.2f} 分钟），大小 {size_mb:.1f} MB")


if __name__ == "__main__":
    main()
