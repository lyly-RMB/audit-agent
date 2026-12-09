# -*- coding: utf-8 -*-
"""合成演示视频数据卡(E)与落版(G)，1920x1080，微软雅黑，真实报告截图衬底。"""
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo" / "cards"
OUT.mkdir(exist_ok=True)
W, H = 1920, 1080
REG = "C:/Windows/Fonts/msyh.ttc"
BLD = "C:/Windows/Fonts/msyhbd.ttc"


def F(size, bold=False):
    return ImageFont.truetype(BLD if bold else REG, size, index=0)


def center(d, text, y, font, fill):
    w = d.textlength(text, font=font)
    d.text(((W - w) / 2, y), text, font=font, fill=fill)


# ---- report inset (real key-results page) ----
doc = fitz.open(ROOT / "方案报告_O2_AI商品审核官.pdf")
pg = doc[1]
pix = pg.get_pixmap(dpi=110)
rep = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
doc.close()
rep = rep.crop((0, 0, rep.width, int(rep.height * 0.30)))  # 05 关键结果表区域

# ---- E data card ----
img = Image.new("RGB", (W, H), (10, 32, 60))
d = ImageDraw.Draw(img)
# subtle top band
d.rectangle([0, 0, W, 8], fill=(64, 140, 220))
center(d, "公开开发集 · 真实结果", 70, F(58, True), (235, 242, 250))
center(d, "全部数字来自可复现报告，非人工填写", 150, F(30), (150, 175, 205))

stats = [
    ("63/64", "判定正确", "accuracy 0.984375"),
    ("128/128", "零件测试", "m3_part 全绿"),
    ("24/24", "Agent 修复验收", "诊断驱动升级"),
    ("8/8", "干净环境复现", "逐字节 digest 一致"),
]
bw, bh, gap = 400, 250, 40
x0 = (W - (4 * bw + 3 * gap)) / 2
y0 = 230
for i, (num, lab, sub) in enumerate(stats):
    x = x0 + i * (bw + gap)
    d.rounded_rectangle([x, y0, x + bw, y0 + bh], radius=18, fill=(18, 48, 84),
                        outline=(64, 140, 220), width=2)
    fnum = F(76, True)
    wn = d.textlength(num, font=fnum)
    d.text((x + (bw - wn) / 2, y0 + 34), num, font=fnum, fill=(120, 220, 160))
    fl = F(34, True)
    wl = d.textlength(lab, font=fl)
    d.text((x + (bw - wl) / 2, y0 + 130), lab, font=fl, fill=(235, 242, 250))
    fs = F(24)
    ws = d.textlength(sub, font=fs)
    d.text((x + (bw - ws) / 2, y0 + 182), sub, font=fs, fill=(150, 175, 205))

# report inset bottom
rw = 1150
rh = int(rep.height * rw / rep.width)
if rh > 380:
    rh = 380
    rw = int(rep.width * rh / rep.height)
rep2 = rep.resize((rw, rh))
rx = (W - rw) / 2
ry = 540
d.rounded_rectangle([rx - 12, ry - 12, rx + rw + 12, ry + rh + 12], radius=14,
                    fill=(255, 255, 255))
img.paste(rep2, (int(rx), int(ry)))
img.save(OUT / "card_E.png")

# ---- G end card ----
img = Image.new("RGB", (W, H), (245, 247, 250))
d = ImageDraw.Draw(img)
d.rectangle([0, 0, W, 10], fill=(26, 60, 110))
center(d, "O2 AI 商品审核官", 300, F(96, True), (26, 60, 110))
center(d, "规则原文是唯一判据 · 证据可回查 · 结果可复现", 440, F(40), (70, 90, 120))
center(d, "艾枫欧队", 545, F(52, True), (26, 60, 110))
center(d, "刘宇 · 王诗韵", 620, F(34), (90, 105, 130))
center(d, "复现入口：python app.py build / infer / iterate · 本地工作台五视图", 710,
       F(30), (110, 120, 140))
center(d, "SHEIN AI 创新挑战赛 · O2 赛题", 785, F(28), (150, 160, 175))
img.save(OUT / "card_G.png")
print("cards done", rep.size)