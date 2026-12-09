# -*- coding: utf-8 -*-
"""O2 Web 工作台录屏（CDP screencast，仅页面视口，无浏览器外壳/浮层/任务栏）。
无头 Edge + 固定 1920x1080 视口，帧按真实时间戳保持，输出 16:9 干净画面。"""
import base64
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo" / "web_frames"
OUT.mkdir(exist_ok=True)
AUDIT = "a-f02855e84985"
U_REJECT = "u5795173a64dcbc749884037b2221ed52"
U_AMB = "u15856353b26e87c3765190d08c92d882"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE = str(ROOT / "demo" / "edge_profile_cast")

frames = []  # (timestamp, path)


def on_frame(params, session):
    data = base64.b64decode(params["data"])
    ts = params["metadata"]["timestamp"]
    idx = len(frames)
    p = OUT / f"f{idx:05d}.jpg"
    p.write_bytes(data)
    frames.append((ts, str(p)))
    session.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})


args = [EDGE, "--headless=new", "--remote-debugging-port=9224",
        f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
        "--disable-sync", "--hide-scrollbars", "--force-device-scale-factor=1",
        "--window-size=1920,1080", "about:blank"]
edge = subprocess.Popen(args)
for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:9224/json/version", timeout=1)
        break
    except Exception:
        time.sleep(0.5)

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
    ctx = b.contexts[0]
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Emulation.setDeviceMetricsOverride",
             {"width": 1920, "height": 1080, "deviceScaleFactor": 1, "mobile": False})
    cdp.on("Page.screencastFrame", lambda params: on_frame(params, cdp))
    cdp.send("Page.startScreencast",
             {"format": "jpeg", "quality": 92, "maxWidth": 1920, "maxHeight": 1080,
              "everyNthFrame": 1})
    pg.goto("http://127.0.0.1:8765")
    time.sleep(4)

    pg.click('[data-tab="audits"]'); time.sleep(1.5)
    pg.fill("#audit-id", AUDIT)
    pg.click("#btn-audit-units"); time.sleep(4)
    pg.mouse.wheel(0, 700); time.sleep(3)
    pg.mouse.wheel(0, -700); time.sleep(2)

    pg.fill("#unit-id", U_REJECT)
    pg.click("#btn-unit"); time.sleep(5)
    pg.eval_on_selector("#unit-detail", "el=>el.scrollIntoView({block:'start'})")
    time.sleep(6)
    pg.mouse.wheel(0, 500); time.sleep(4)
    pg.mouse.wheel(0, -500); time.sleep(2)

    pg.fill("#unit-id", U_AMB)
    pg.click("#btn-unit"); time.sleep(5)
    pg.eval_on_selector("#unit-detail", "el=>el.scrollIntoView({block:'start'})")
    time.sleep(6)

    pg.click('[data-tab="compare"]'); time.sleep(1.5)
    pg.click("#btn-versions"); time.sleep(4)
    pg.fill("#audit-base", AUDIT)
    pg.fill("#audit-cand", AUDIT)
    pg.click("#btn-compare"); time.sleep(5)

    pg.click('[data-tab="plugins"]'); time.sleep(1.5)
    pg.fill("#plugin-audit", AUDIT)
    pg.click("#btn-plugin-run")
    try:
        pg.wait_for_function(
            "document.querySelector('#plugins-out') && "
            "!/禁用的插件不会被启动/.test(document.querySelector('#plugins-out').textContent)",
            timeout=120000)
    except Exception:
        pass
    time.sleep(6)
    pg.mouse.wheel(0, 500); time.sleep(4)
    time.sleep(2)
    cdp.send("Page.stopScreencast")
    b.close()
edge.terminate()

# build concat list with real durations
lines = []
for i, (ts, path) in enumerate(frames):
    dur = (frames[i + 1][0] - ts) if i + 1 < len(frames) else 1.0
    dur = max(0.04, min(dur, 5.0))
    lines.append(f"file '{path}'")
    lines.append(f"duration {dur:.3f}")
if frames:
    lines.append(f"file '{frames[-1][1]}'")
(OUT / "concat.txt").write_text("\n".join(lines), encoding="utf-8")
print("frames:", len(frames))
print("web cast done")