# -*- coding: utf-8 -*-
"""O2 Web 工作台录屏演示（本机 Edge + CDP，独立干净 profile，确定性点击与停顿）。"""
import ctypes
import os
import subprocess
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

from playwright.sync_api import sync_playwright


def force_foreground(pid):
    """把指定进程的主窗口最大化并提到最前（录屏需要 Edge 覆盖其它窗口）。"""
    u = ctypes.windll.user32
    targets = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        if not u.IsWindowVisible(hwnd):
            return True
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        buf = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(hwnd, buf, 256)
        if p.value == pid or "O2 AI" in buf.value:
            targets.append(hwnd)
        return True

    u.EnumWindows(cb, 0)
    for hwnd in targets:
        u.ShowWindow(hwnd, 3)          # SW_MAXIMIZE
        u.SetForegroundWindow(hwnd)
        u.BringWindowToTop(hwnd)

ROOT = Path(__file__).resolve().parent.parent
AUDIT = "a-f02855e84985"
U_REJECT = "u5795173a64dcbc749884037b2221ed52"   # R021 分标签 reject
U_AMB = "u15856353b26e87c3765190d08c92d882"      # R021 边界未知 ambiguous

HEADLESS = os.environ.get("O2_DEMO_HEADLESS") == "1"
SCALE = 0.25 if HEADLESS else 1.0
_sleep = time.sleep
time.sleep = lambda s: _sleep(s * SCALE)

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE = str(ROOT / "demo" / "edge_profile_rec")
args = [EDGE, "--remote-debugging-port=9222", f"--user-data-dir={PROFILE}",
        "--no-first-run", "--no-default-browser-check", "--disable-sync",
        "--disable-features=msEdgeSidebar,msSignInPromo,SyncPromoOnDesktop",
        "--start-maximized", "about:blank"]
if HEADLESS:
    args.insert(1, "--headless=new")
edge = subprocess.Popen(args)

# wait for CDP endpoint
for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:9222/json/version", timeout=1)
        break
    except Exception:
        _sleep(0.5)

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = b.contexts[0]
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto("http://127.0.0.1:8765")
    pg.bring_to_front()
    force_foreground(edge.pid)
    time.sleep(1)
    force_foreground(edge.pid)
    time.sleep(4)

    # ---- D2: 审核证据视图 · 单元列表（三色结论）----
    pg.click('[data-tab="audits"]'); time.sleep(1.5)
    pg.fill("#audit-id", AUDIT)
    pg.click("#btn-audit-units"); time.sleep(4)
    pg.mouse.wheel(0, 700); time.sleep(3)
    pg.mouse.wheel(0, -700); time.sleep(2)

    # ---- D3: 证据定位 · reject（材料图 + 证据框 + 规则原文）----
    pg.fill("#unit-id", U_REJECT)
    pg.click("#btn-unit"); time.sleep(5)
    pg.eval_on_selector("#unit-detail", "el=>el.scrollIntoView({block:'start'})")
    time.sleep(6)
    pg.mouse.wheel(0, 500); time.sleep(4)
    pg.mouse.wheel(0, -500); time.sleep(2)

    # ---- D3: 证据定位 · ambiguous（不可读 ≠ 缺失）----
    pg.fill("#unit-id", U_AMB)
    pg.click("#btn-unit"); time.sleep(5)
    pg.eval_on_selector("#unit-detail", "el=>el.scrollIntoView({block:'start'})")
    time.sleep(6)

    # ---- D5: 版本比较 · 活动指针 + 同版本无 delta ----
    pg.click('[data-tab="compare"]'); time.sleep(1.5)
    pg.click("#btn-versions"); time.sleep(4)
    pg.fill("#audit-base", AUDIT)
    pg.fill("#audit-cand", AUDIT)
    pg.click("#btn-compare"); time.sleep(5)

    # ---- D5: 插件套件 · conclusion + evidence 独立报告 ----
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
    if HEADLESS:
        print("units:", pg.eval_on_selector("#audit-units", "e=>e.innerText.slice(0,120)"))
        print("compare:", pg.eval_on_selector("#compare-out", "e=>e.innerText.slice(0,160)"))
        print("plugins:", pg.eval_on_selector("#plugins-out", "e=>e.innerText.slice(0,200)"))
    b.close()

edge.terminate()
print("web demo done")