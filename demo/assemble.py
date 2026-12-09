# -*- coding: utf-8 -*-
"""O2 演示视频后期拼接：录屏裁切变速 + 中文字幕 + 数据卡/落版 + AI 段 + concat。
用法: python assemble.py [--with-ai]  （AI 段文件存在时加 --with-ai 输出完整 3:00）"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "demo"
SEG = D / "seg"
SEG.mkdir(exist_ok=True)
CAP = D / "caps"
CAP.mkdir(exist_ok=True)
FF = str(ROOT / ".pdf_venv/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe")
FONT = "C\\:/Windows/Fonts/msyh.ttc"
W, H, FPS = 1920, 1080, 30

CAPTIONS = {
    "A": ["每天，海量商品等待合规审核。", "一张标签、一份证明，背后是六十二条规则。"],
    "B": ["人工逐条比对，慢、且容易漏。我们把规则原文编译成可执行的结构化规格", "——离线感知，三值判定，每条结论都能回查证据。"],
    "D1": ["五个命令，一份实现。build 编译规则，infer 完成判定", "——全离线，零模型调用。"],
    "D2": ["审核工作台用三色呈现通过、拒绝与存疑。", "缺失，不等于不可读——我们严格区分。"],
    "D3": ["点开任何一条结论：材料原页、证据框、规则原文，全部可回查。", "判定不是黑箱，每一步都有依据。"],
    "D4": ["反馈进来，Agent 先诊断，再生成接地补丁——方向、适用门、阈值。", "过了晋升门槛才允许激活，基线全程只读。"],
    "D5": ["双插件独立比较：结论与证据，", "版本差异一目了然。"],
    "E": ["公开开发集六十四单元判对六十三；零件测试一百二十八项全绿；", "Agent 自主修复二十四项验收通过；干净环境八项逐字节复现。"],
    "F": ["规则原文是唯一判据，证据可回查，结果可复现。", "这就是——O2 AI 商品审核官。"],
    "G": [],
}


def capfile(key):
    paths = []
    for i, line in enumerate(CAPTIONS[key]):
        p = CAP / f"{key}_{i}.txt"
        p.write_text(line, encoding="utf-8")
        paths.append(str(p).replace("\\", "/").replace(":", "\\:"))
    return paths


def drawtext(key):
    fs = capfile(key)
    out = []
    ys = [H - 118, H - 64]
    for i, p in enumerate(fs):
        out.append(
            f"drawtext=fontfile='{FONT}':textfile='{p}':fontsize=36:fontcolor=white:"
            f"box=1:boxcolor=black@0.45:boxborderw=14:x=(w-text_w)/2:y={ys[i]}")
    return ",".join(out)


def run(args):
    r = subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y"] + args,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("FFMPEG FAIL:", r.stderr[-2000:])
        raise SystemExit(1)


def screen(name, src, tin, dur_src, target, crop, key):
    factor = target / dur_src
    vf = [f"setpts=PTS*{factor:.4f}"]
    if crop:
        vf.append("crop=1568:1002:0:30")
        vf.append(f"scale={W}:{H-150}:force_original_aspect_ratio=decrease")
        vf.append(f"pad={W}:{H}:(ow-iw)/2:0:color=0x0a203c")
    else:
        vf.append(f"scale={W}:{H}:force_original_aspect_ratio=decrease")
        vf.append(f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x0a203c")
    dt = drawtext(key)
    if dt:
        vf.append(dt)
    vf.append("format=yuv420p")
    run(["-ss", str(tin), "-i", str(src), "-t", str(dur_src),
         "-vf", ",".join(vf), "-r", str(FPS), "-t", str(target),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(SEG / f"{name}.mp4")])
    print("seg", name, target)


def card(name, png, target, key, zoom=False):
    vf = []
    if zoom:
        vf.append(f"zoompan=z='min(zoom+0.00007,1.06)':d={target*FPS}:s={W}x{H}:fps={FPS}")
    else:
        vf.append(f"scale={W}:{H}")
    dt = drawtext(key)
    if dt:
        vf.append(dt)
    vf.append("format=yuv420p")
    run(["-loop", "1", "-i", str(png), "-vf", ",".join(vf),
         "-t", str(target), "-r", str(FPS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(SEG / f"{name}.mp4")])
    print("seg", name, target)


def ai(name, src, target, key):
    vf = [f"scale={W}:{H}:force_original_aspect_ratio=decrease",
          f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x0a203c"]
    dt = drawtext(key)
    if dt:
        vf.append(dt)
    vf.append("format=yuv420p")
    run(["-i", str(src), "-vf", ",".join(vf), "-t", str(target), "-r", str(FPS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(SEG / f"{name}.mp4")])
    print("seg", name, target)


cli = D / "cli_raw.mp4"
web = D / "web_cast.mp4"
screen("D1", cli, 0, 16, 15, True, "D1")
screen("D4", cli, 16, 26, 30, True, "D4")
screen("D2", web, 0, 12, 15, False, "D2")
screen("D3", web, 12, 35, 25, False, "D3")
screen("D5", web, 47, 18, 15, False, "D5")
card("E", D / "cards/card_E.png", 30, "E", zoom=True)
card("G", D / "cards/card_G.png", 10, "G")

with_ai = "--with-ai" in sys.argv
order = ["D1", "D2", "D3", "D4", "D5", "E", "G"]
if with_ai:
    ai("A", D / "ai_segA.mp4", 10, "A")
    ai("B", D / "ai_segB.mp4", 15, "B")
    ai("F", D / "ai_segF.mp4", 15, "F")
    order = ["A", "B", "D1", "D2", "D3", "D4", "D5", "E", "F", "G"]

lines = []
for n in order:
    lines.append(f"file '{(SEG / (n + '.mp4')).as_posix()}'")
(SEG / "concat.txt").write_text("\n".join(lines), encoding="utf-8")
out = D / ("final_3min.mp4" if with_ai else "preview_noai.mp4")
run(["-f", "concat", "-safe", "0", "-i", str(SEG / "concat.txt"),
     "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
     "-r", str(FPS), str(out)])
print("OUT", out)