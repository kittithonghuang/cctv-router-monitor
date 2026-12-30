#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CCTV Mobile Web App & iOS PWA Server v1.3.0
- ใช้งานได้ทั้งแอป Android (CCTV บ้าน) และ iPhone/iPad (Safari -> เพิ่มไปยังหน้าจอโฮม)
- เปิดจากมือถือที่: http://<IP เครื่องคอม>:8088 (ในบ้านใช้ Wi-Fi, นอกบ้านเปิด Tailscale VPN)
"""
import argparse
import concurrent.futures
import datetime
import gc
import json
import mimetypes
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

APP_VERSION = "1.3.0"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
_status_cache = {"ts": 0.0, "data": None}
_snap_cache = {}
_snap_lock = threading.Lock()


def load_cfg():
    with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def get_rec_root(cfg):
    custom = (cfg.get("RecordDir") or "").strip()
    rec_root = custom if custom else os.path.join(SCRIPT_DIR, "recordings")
    os.makedirs(rec_root, exist_ok=True)
    return rec_root


def tcp_open(ip, port, timeout=0.5):
    if not ip:
        return False
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    except Exception:
        return False
    finally:
        s.close()


def check_target(ip, ports):
    if not re.match(r"^\d{1,3}(\.\d{1,3}){3}$", (ip or "").strip()):
        return False
    return any(tcp_open(ip, p, 0.45) for p in ports)


def get_lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def get_tailscale_ip():
    candidates = [
        "tailscale",
        "/usr/bin/tailscale",
        "/usr/local/bin/tailscale",
        r"C:\Program Files\Tailscale\tailscale.exe",
        r"C:\Program Files (x86)\Tailscale\tailscale.exe",
    ]
    for exe in candidates:
        try:
            out = subprocess.check_output([exe, "ip", "-4"], text=True, stderr=subprocess.DEVNULL, timeout=2)
            ip = out.strip().splitlines()[0].strip()
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip):
                return ip
        except Exception:
            continue
    return ""


MOBILE_HTML = r"""<!DOCTYPE html>
<html lang="th" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0B1120">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="CCTV บ้าน">
<link rel="manifest" href="/manifest.json">
<link rel="icon" href="/icon.png">
<link rel="apple-touch-icon" href="/icon.png">
<title>CCTV บ้าน — ดูกล้องสด &amp; คลิปย้อนหลัง</title>
<style>
  :root {
    --bg: #0B1120;
    --surface: #0F172A;
    --card: #131C2E;
    --card-elev: #1A2740;
    --ink: #F8FAFC;
    --sub: #94A3B8;
    --line: #1E2D45;
    --line-strong: #334155;
    --accent: #22C55E;
    --accent-ink: #052E16;
    --accent-soft: rgba(34, 197, 94, 0.14);
    --blue: #2563EB;
    --blue-soft: rgba(37, 99, 235, 0.16);
    --sky: #38BDF8;
    --teal: #0D9488;
    --red: #EF4444;
    --red-soft: rgba(239, 68, 68, 0.16);
    --amber: #F59E0B;
    --radius-lg: 18px;
    --radius-md: 14px;
    --radius-sm: 10px;
  }
  html[data-theme="light"] {
    --bg: #F8FAFC;
    --surface: #FFFFFF;
    --card: #FFFFFF;
    --card-elev: #F1F5F9;
    --ink: #020617;
    --sub: #475569;
    --line: #E2E8F0;
    --line-strong: #CBD5E1;
    --accent: #16A34A;
    --accent-ink: #FFFFFF;
    --accent-soft: #DCFCE7;
    --blue-soft: #DBEAFE;
    --red-soft: #FEE2E2;
  }
  *, *::before, *::after {
    box-sizing: border-box;
    -webkit-tap-highlight-color: transparent;
  }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, 'IBM Plex Sans Thai', 'Segoe UI', Roboto, 'Noto Sans Thai', sans-serif;
    font-size: 15px;
    line-height: 1.5;
    padding-bottom: calc(80px + env(safe-area-inset-bottom, 0px));
    -webkit-font-smoothing: antialiased;
  }
  body.in-app { padding-bottom: calc(20px + env(safe-area-inset-bottom, 0px)); }
  body.in-app .site-header, body.in-app .tabs { display: none !important; }
  button { font-family: inherit; cursor: pointer; }
  :focus-visible { outline: 2px solid var(--sky); outline-offset: 2px; }

  /* Sticky Top Header (Shown in iOS Safari / Mobile Browser) */
  .site-header {
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--surface);
    border-bottom: 1px solid var(--line);
    padding: calc(10px + env(safe-area-inset-top, 0px)) 16px 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .hdr-brand { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .hdr-logo {
    width: 36px; height: 36px; border-radius: 10px;
    background: var(--accent-soft); border: 1px solid var(--accent);
    color: var(--accent); display: grid; place-items: center; flex-shrink: 0;
  }
  .hdr-title { margin: 0; font-size: 17px; font-weight: 700; letter-spacing: -0.02em; }
  .hdr-sub { font-size: 12px; color: var(--sub); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .hdr-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
  .icon-btn {
    min-width: 44px; min-height: 44px; padding: 0 10px;
    border-radius: var(--radius-sm);
    background: var(--card-elev);
    color: var(--ink);
    border: 1px solid var(--line-strong);
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    font-size: 13px; font-weight: 600;
    transition: background 150ms ease, opacity 150ms ease;
  }
  .icon-btn:active { opacity: 0.78; }

  .wrap { max-width: 780px; margin: 0 auto; padding: 14px 14px 12px; }

  /* iOS Safari Install Banner */
  .ios-banner {
    display: none;
    background: var(--card);
    border: 1px solid var(--sky);
    border-radius: var(--radius-md);
    padding: 12px 14px;
    margin-bottom: 12px;
    align-items: flex-start;
    gap: 12px;
  }
  .ios-banner.show { display: flex; }
  .ios-banner-icon { color: var(--sky); flex-shrink: 0; margin-top: 2px; }
  .ios-banner-body { flex: 1; font-size: 13px; color: var(--sub); }
  .ios-banner-body strong { display: block; color: var(--ink); font-size: 14px; margin-bottom: 2px; }
  .ios-dismiss {
    min-width: 36px; min-height: 36px; border: 0; background: transparent;
    color: var(--sub); border-radius: 8px; display: grid; place-items: center;
  }

  /* Router Telemetry Banner */
  .router-bar {
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    padding: 14px 16px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }
  .r-left { min-width: 0; }
  .r-title {
    font-size: 15px; font-weight: 700;
    display: flex; align-items: center; gap: 8px;
  }
  .r-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
  .r-dot.on { background: var(--accent); box-shadow: 0 0 0 4px var(--accent-soft); }
  .r-dot.off { background: var(--red); box-shadow: 0 0 0 4px var(--red-soft); }
  .r-sub {
    font-size: 12.5px; color: var(--sub); margin-top: 3px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .r-right { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
  .stat-chip {
    background: var(--accent-soft);
    color: var(--accent);
    border: 1px solid rgba(34, 197, 94, 0.35);
    font-size: 12px; font-weight: 700;
    padding: 6px 11px; border-radius: 999px; white-space: nowrap;
  }
  .mini-theme-btn {
    min-width: 40px; min-height: 40px;
    border-radius: 10px; border: 1px solid var(--line-strong);
    background: var(--card-elev); color: var(--ink);
    display: grid; place-items: center;
  }

  /* Camera Cards Grid */
  .cam-grid { display: grid; grid-template-columns: 1fr; gap: 14px; }
  @media (min-width: 680px) { .cam-grid { grid-template-columns: 1fr 1fr; } }

  .cam-card {
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    overflow: hidden;
    transition: border-color 180ms ease;
  }
  .cam-preview {
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    background: #020617;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    overflow: hidden;
  }
  .cam-preview img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .cam-preview .placeholder {
    color: #94A3B8; font-size: 13px; text-align: center; padding: 18px;
    display: flex; flex-direction: column; align-items: center; gap: 8px;
  }
  .cam-badge {
    position: absolute; top: 10px; left: 10px;
    display: inline-flex; align-items: center; gap: 6px;
    padding: 5px 10px; border-radius: 999px;
    font-size: 11.5px; font-weight: 700;
    backdrop-filter: blur(8px);
  }
  .b-live { background: rgba(5, 46, 22, 0.85); color: #86EFAC; border: 1px solid rgba(34, 197, 94, 0.5); }
  .b-off  { background: rgba(69, 10, 10, 0.88); color: #FCA5A5; border: 1px solid rgba(239, 68, 68, 0.5); }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; display: inline-block; }
  .b-live .dot { animation: pulse 1.6s infinite; }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.35; } }
  @media (prefers-reduced-motion: reduce) { .b-live .dot { animation: none; } }

  .play-fab {
    position: absolute;
    width: 56px; height: 56px; border-radius: 50%;
    background: rgba(15, 23, 42, 0.78);
    border: 2px solid rgba(248, 250, 252, 0.88);
    color: #FFFFFF;
    display: grid; place-items: center;
    backdrop-filter: blur(4px);
    transition: background 150ms ease;
  }
  .cam-preview:active .play-fab { background: var(--blue); }

  .cam-body { padding: 14px 15px 15px; }
  .cam-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .cam-name { font-size: 16px; font-weight: 700; color: var(--ink); }
  .cam-ip {
    font-size: 12px; color: var(--sub); font-weight: 600;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    background: var(--card-elev); border: 1px solid var(--line);
    padding: 3px 8px; border-radius: 8px;
  }
  .actions { display: flex; gap: 8px; margin-top: 12px; }
  .btn {
    flex: 1; min-height: 46px;
    border: 1px solid transparent; border-radius: 12px;
    padding: 10px 12px; font-size: 14px; font-weight: 700;
    display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    transition: opacity 140ms ease, background 140ms ease;
  }
  .btn:active { opacity: 0.8; }
  .btn-primary { background: var(--blue); color: #FFFFFF; }
  .btn-secondary {
    background: var(--card-elev); color: var(--ink);
    border-color: var(--line-strong);
  }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }

  /* Empty Slot Cards */
  .empty-card {
    background: var(--card);
    border: 1px dashed var(--line-strong);
    border-radius: var(--radius-md);
    padding: 12px 15px;
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
  }
  .empty-pill {
    font-size: 12px; font-weight: 700; color: var(--sub);
    background: var(--card-elev); padding: 4px 10px; border-radius: 999px;
  }

  /* Recordings Panel & Filter Chips */
  .rec-card {
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    padding: 15px;
  }
  .rec-head {
    display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;
  }
  .rec-title { font-size: 16px; font-weight: 700; }
  .rec-path {
    font-size: 12px; color: var(--sub); margin-top: 2px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    word-break: break-all;
  }
  .filter-bar {
    display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px;
  }
  .chip {
    min-height: 40px; padding: 6px 13px; border-radius: 999px;
    border: 1px solid var(--line-strong);
    background: var(--card-elev); color: var(--sub);
    font-size: 13px; font-weight: 600;
    transition: background 150ms ease, color 150ms ease, border-color 150ms ease;
  }
  .chip.active {
    background: var(--accent); color: var(--accent-ink); border-color: var(--accent);
  }
  .rec-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(154px, 1fr));
    gap: 10px; margin-top: 14px;
  }
  .rec-tile {
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--radius-md);
    overflow: hidden; cursor: pointer;
    display: flex; flex-direction: column;
    transition: border-color 150ms ease;
  }
  .rec-tile:active { border-color: var(--accent); }
  .rec-thumb {
    position: relative; aspect-ratio: 16 / 10; background: #020617;
    display: flex; align-items: center; justify-content: center; color: #94A3B8; overflow: hidden;
  }
  .rec-thumb img { width: 100%; height: 100%; object-fit: cover; }
  .rec-type {
    position: absolute; top: 6px; left: 6px;
    font-size: 10.5px; font-weight: 700; padding: 3px 7px; border-radius: 6px; color: #fff;
    background: rgba(37, 99, 235, 0.92);
  }
  .rec-type.alert { background: rgba(220, 38, 38, 0.92); }
  .rec-type.cont { background: rgba(13, 148, 136, 0.92); }
  .rec-meta { padding: 9px 10px; font-size: 11.5px; color: var(--sub); }
  .rec-meta b {
    display: block; color: var(--ink); font-size: 12px; margin-bottom: 2px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }

  /* Bottom Tabs (Shown in iOS Safari / Mobile Browser) */
  .tabs {
    position: fixed; bottom: 0; left: 0; right: 0; z-index: 20;
    background: var(--surface);
    border-top: 1px solid var(--line);
    padding-bottom: env(safe-area-inset-bottom, 0px);
    display: flex;
  }
  .tab {
    flex: 1; min-height: 56px; border: 0; background: transparent;
    padding: 8px 6px; font-size: 12.5px; font-weight: 700; color: var(--sub);
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px;
  }
  .tab.active { color: var(--accent); }

  /* Full-Screen Resilient Live & Media Viewer */
  .viewer {
    display: none; position: fixed; inset: 0; z-index: 60;
    background: #020617; flex-direction: column;
  }
  .viewer.open { display: flex; }
  .vhead {
    color: #F8FAFC;
    padding: calc(10px + env(safe-area-inset-top, 0px)) 14px 10px;
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
    background: rgba(15, 23, 42, 0.95);
    border-bottom: 1px solid #1E2D45;
  }
  .vhead-left { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .live-pill {
    display: none; align-items: center; gap: 5px;
    padding: 3px 8px; border-radius: 999px;
    background: rgba(239, 68, 68, 0.22); border: 1px solid rgba(239, 68, 68, 0.65);
    color: #FCA5A5; font-size: 11px; font-weight: 800; flex-shrink: 0;
  }
  .live-pill.show { display: inline-flex; }
  .vtitle { font-weight: 700; font-size: 14.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .vbody {
    position: relative; flex: 1;
    display: flex; align-items: center; justify-content: center;
    padding: 8px; overflow: hidden; background: #000;
  }
  .vbody img, .vbody video {
    max-width: 100%; max-height: 100%; border-radius: 8px; background: #000; object-fit: contain;
  }
  .v-loader {
    position: absolute; inset: 0; display: none;
    flex-direction: column; align-items: center; justify-content: center; gap: 12px;
    background: rgba(2, 6, 23, 0.72); color: #E2E8F0; font-size: 14px; text-align: center; padding: 20px;
  }
  .v-loader.show { display: flex; }
  .spinner {
    width: 34px; height: 34px; border-radius: 50%;
    border: 3px solid rgba(148, 163, 184, 0.28);
    border-top-color: #22C55E;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  .vfoot {
    padding: 10px 14px calc(10px + env(safe-area-inset-bottom, 0px));
    background: rgba(15, 23, 42, 0.95);
    border-top: 1px solid #1E2D45;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
  }
  .vfoot-btns { display: flex; gap: 8px; flex: 1; }
  .vfoot .btn { min-height: 44px; font-size: 13px; padding: 8px 10px; }

  .toast {
    position: fixed; top: calc(14px + env(safe-area-inset-top, 0px)); left: 50%;
    transform: translateX(-50%);
    background: #1E293B; color: #F8FAFC; border: 1px solid #334155;
    padding: 10px 16px; border-radius: 999px; font-size: 13px; font-weight: 600;
    display: none; z-index: 80; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
    max-width: 90vw; text-align: center;
  }
</style>
</head>
<body>
<header class="site-header">
  <div class="hdr-brand">
    <div class="hdr-logo" aria-hidden="true">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="m22 8-6 4 6 4V8Z"/><rect width="14" height="12" x="2" y="6" rx="2" ry="2"/>
      </svg>
    </div>
    <div style="min-width:0">
      <h1 class="hdr-title">CCTV บ้าน</h1>
      <div class="hdr-sub" id="hdrSub">กำลังเชื่อมต่อ...</div>
    </div>
  </div>
  <div class="hdr-actions">
    <button type="button" class="icon-btn" onclick="toggleTheme()" aria-label="สลับโหมดมืดและสว่าง" id="hdrThemeBtn">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2m-15.66 5.66-1.41 1.41m14.14-14.14-1.41 1.41"/></svg>
    </button>
    <button type="button" class="icon-btn" onclick="loadStatus(true)" aria-label="รีเฟรชข้อมูลกล้อง">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>
    </button>
  </div>
</header>

<div class="toast" id="toast" role="status" aria-live="polite"></div>

<main class="wrap" id="pageCams">
  <!-- iOS Safari Install Guide Banner (Auto-shown only on iPhone/iPad Safari) -->
  <div class="ios-banner" id="iosBanner">
    <div class="ios-banner-icon" aria-hidden="true">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="14" height="20" x="5" y="2" rx="2"/><path d="M12 18h.01"/></svg>
    </div>
    <div class="ios-banner-body">
      <strong>ติดตั้งเป็นแอปเต็มจอบน iPhone / iPad</strong>
      แตะปุ่มแชร์ (สี่เหลี่ยมมีลูกศรขึ้น) ใน Safari แล้วเลือก <b>เพิ่มไปยังหน้าจอโฮม (Add to Home Screen)</b> เพื่อเปิดดูกล้องเต็มจอเหมือนแอปเนทีฟครับ
    </div>
    <button type="button" class="ios-dismiss" onclick="dismissIosBanner()" aria-label="ปิดคำแนะนำติดตั้ง iOS">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 6 6 18M6 6l12 12"/></svg>
    </button>
  </div>

  <div class="router-bar" id="routerCard">
    <div class="r-left"><div class="r-title">กำลังตรวจสอบสถานะระบบ...</div></div>
  </div>
  <div class="cam-grid" id="camList"></div>
</main>

<section class="wrap" id="pageRecs" style="display:none">
  <div class="rec-card">
    <div class="rec-head">
      <div style="min-width:0">
        <div class="rec-title">ภาพและคลิปที่บันทึกไว้</div>
        <div class="rec-path" id="recPath"></div>
      </div>
      <button type="button" class="icon-btn" onclick="loadRecs()" aria-label="อัปเดตรายการคลิป">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>
        <span>อัปเดต</span>
      </button>
    </div>
    <div class="filter-bar" role="group" aria-label="กรองประเภทไฟล์บันทึก">
      <button type="button" class="chip active" data-cat="all" onclick="setRecFilter('all', this)">ทั้งหมด</button>
      <button type="button" class="chip" data-cat="alert" onclick="setRecFilter('alert', this)">แจ้งเตือนตรวจพบคน</button>
      <button type="button" class="chip" data-cat="continuous" onclick="setRecFilter('continuous', this)">บันทึก 24 ชม.</button>
    </div>
    <div class="rec-grid" id="recList">กำลังโหลดรายการ...</div>
  </div>
</section>

<!-- Full-Screen Resilient Viewer -->
<div class="viewer" id="viewer" role="dialog" aria-modal="true" aria-label="หน้าต่างดูภาพสดและคลิปวิดีโอ">
  <div class="vhead">
    <div class="vhead-left">
      <span class="live-pill" id="vLivePill"><span class="dot"></span>LIVE</span>
      <div class="vtitle" id="vTitle">ภาพสด</div>
    </div>
    <button type="button" class="icon-btn" onclick="closeViewer()" aria-label="ปิดหน้าต่างแสดงผล" style="background:#1E293B;color:#F8FAFC;border-color:#334155">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M18 6 6 18M6 6l12 12"/></svg>
      <span>ปิด</span>
    </button>
  </div>
  <div class="vbody" id="vBody">
    <div class="v-loader" id="vLoader">
      <div class="spinner" aria-hidden="true"></div>
      <div id="vLoaderText">กำลังเปิดสัญญาณภาพสด...</div>
    </div>
  </div>
  <div class="vfoot" id="vFoot"></div>
</div>

<!-- Bottom Navigation (iOS Safari / Web Browser) -->
<nav class="tabs" aria-label="เมนูหลัก">
  <button type="button" class="tab active" id="tCams" onclick="showTab('Cams')">
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m22 8-6 4 6 4V8Z"/><rect width="14" height="12" x="2" y="6" rx="2" ry="2"/></svg>
    <span>กล้องสด</span>
  </button>
  <button type="button" class="tab" id="tRecs" onclick="showTab('Recs')">
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="20" height="16" x="2" y="4" rx="2"/><polygon points="10 9 15 12 10 15 10 9"/></svg>
    <span>คลิปย้อนหลัง</span>
  </button>
</nav>

<script>
const IS_IN_APP = new URLSearchParams(location.search).get('app') === '1';
if (IS_IN_APP) {
  document.body.classList.add('in-app');
}

// Theme persistence (OLED Dark default, Light toggle supported)
(function initTheme() {
  try {
    const saved = localStorage.getItem('cctv_mobile_theme');
    if (saved === 'light' || saved === 'dark') {
      document.documentElement.setAttribute('data-theme', saved);
    }
  } catch (e) {}
})();

function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme') || 'dark';
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  try { localStorage.setItem('cctv_mobile_theme', next); } catch (e) {}
  toast(next === 'dark' ? 'สลับเป็นโหมดมืดถนอมสายตาแล้ว' : 'สลับเป็นโหมดสว่างแล้ว');
}

// Detect iOS Safari (not standalone) to offer 1-tap Add to Home Screen tip
(function checkIosBanner() {
  if (IS_IN_APP) return;
  const ua = navigator.userAgent || '';
  const isIos = /iPhone|iPad|iPod/i.test(ua);
  const standalone = window.navigator.standalone === true || window.matchMedia('(display-mode: standalone)').matches;
  let dismissed = false;
  try { dismissed = localStorage.getItem('cctv_ios_banner_hide') === '1'; } catch (e) {}
  if (isIos && !standalone && !dismissed) {
    document.getElementById('iosBanner').classList.add('show');
  }
})();
function dismissIosBanner() {
  document.getElementById('iosBanner').classList.remove('show');
  try { localStorage.setItem('cctv_ios_banner_hide', '1'); } catch (e) {}
}

function bridgeKeepScreen(on) {
  try { if (window.AndroidBridge && window.AndroidBridge.setKeepScreenOn) window.AndroidBridge.setKeepScreenOn(!!on); } catch (e) {}
}
function bridgeViewerOpen(open) {
  try { if (window.AndroidBridge && window.AndroidBridge.setViewerOpen) window.AndroidBridge.setViewerOpen(!!open); } catch (e) {}
}

let toastTimer = null;
function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.display = 'block';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.style.display = 'none'; }, 3000);
}

let activeTab = 'Cams';
let allRecFiles = [];
let recFilter = 'all';

function showTab(name) {
  activeTab = name;
  ['Cams', 'Recs'].forEach(k => {
    const pg = document.getElementById('page' + k);
    const tb = document.getElementById('t' + k);
    if (pg) pg.style.display = (k === name ? 'block' : 'none');
    if (tb) tb.classList.toggle('active', k === name);
  });
  if (name === 'Recs') loadRecs();
}

function setRecFilter(cat, btn) {
  recFilter = cat;
  document.querySelectorAll('.filter-bar .chip').forEach(b => b.classList.toggle('active', b === btn));
  renderRecs();
}

// Resilient Live Stream Viewer with auto-reconnect & clean teardown
let liveSessionId = 0;
let liveRetryTimer = null;
let currentLiveIdx = -1;
let currentLiveName = '';

function openLive(idx, name) {
  liveSessionId++;
  const sid = liveSessionId;
  clearTimeout(liveRetryTimer);
  currentLiveIdx = idx;
  currentLiveName = name;

  document.getElementById('vTitle').textContent = name;
  document.getElementById('vLivePill').classList.add('show');
  document.getElementById('viewer').classList.add('open');
  bridgeKeepScreen(true);
  bridgeViewerOpen(true);

  const vbody = document.getElementById('vBody');
  const loader = document.getElementById('vLoader');
  const loaderTxt = document.getElementById('vLoaderText');
  Array.from(vbody.children).forEach(ch => { if (ch.id !== 'vLoader') ch.remove(); });

  const img = document.createElement('img');
  img.alt = 'Live ' + name;
  vbody.appendChild(img);

  let retries = 0;
  function startStream() {
    if (sid !== liveSessionId) return;
    loaderTxt.textContent = retries === 0 ? 'กำลังเปิดสัญญาณภาพสด...' : `สัญญาณสะดุด กำลังเชื่อมต่อใหม่ (${retries}/5)...`;
    loader.classList.add('show');
    img.src = `/stream/${idx}?t=${Date.now()}`;
  }
  img.onload = () => {
    if (sid !== liveSessionId) return;
    retries = 0;
    loader.classList.remove('show');
  };
  img.onerror = () => {
    if (sid !== liveSessionId) return;
    if (retries < 5) {
      retries++;
      loaderTxt.textContent = `กำลังลองเชื่อมต่อใหม่อัตโนมัติ (${retries}/5)...`;
      loader.classList.add('show');
      liveRetryTimer = setTimeout(startStream, Math.min(4000, 900 * retries));
    } else {
      loaderTxt.textContent = 'ไม่สามารถรับสัญญาณภาพสดได้ กดปุ่ม "เชื่อมใหม่" ด้านล่างเพื่อลองอีกครั้ง';
      loader.classList.add('show');
    }
  };
  startStream();

  document.getElementById('vFoot').innerHTML = `
    <div class="vfoot-btns">
      <button type="button" class="btn btn-secondary" onclick="openLive(${idx}, '${name.replace(/'/g, '')}')">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>
        <span>เชื่อมใหม่</span>
      </button>
      <a class="btn btn-secondary" href="/snapshot/${idx}?t=${Date.now()}" download="snap_cam${idx + 1}.jpg" style="text-decoration:none">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>
        <span>เซฟภาพ</span>
      </a>
      <button type="button" class="btn btn-primary" onclick="sendTelegramTest(${idx})">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></svg>
        <span>Telegram</span>
      </button>
    </div>`;
}

function openMedia(url, name, isVid) {
  liveSessionId++;
  clearTimeout(liveRetryTimer);
  document.getElementById('vTitle').textContent = name;
  document.getElementById('vLivePill').classList.remove('show');
  document.getElementById('vLoader').classList.remove('show');
  document.getElementById('viewer').classList.add('open');
  bridgeKeepScreen(isVid);
  bridgeViewerOpen(true);

  const vbody = document.getElementById('vBody');
  Array.from(vbody.children).forEach(ch => { if (ch.id !== 'vLoader') ch.remove(); });
  if (isVid) {
    const vid = document.createElement('video');
    vid.src = url;
    vid.controls = true;
    vid.autoplay = true;
    vid.playsInline = true;
    vid.setAttribute('playsinline', '');
    vid.setAttribute('webkit-playsinline', '');
    vbody.appendChild(vid);
  } else {
    const img = document.createElement('img');
    img.src = url;
    img.alt = name;
    vbody.appendChild(img);
  }
  document.getElementById('vFoot').innerHTML = `
    <div class="vfoot-btns">
      <a class="btn btn-primary" href="${url}" download="${name}" style="text-decoration:none">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>
        <span>ดาวน์โหลดไฟล์ลงเครื่อง</span>
      </a>
    </div>`;
}

function closeViewer() {
  liveSessionId++;
  clearTimeout(liveRetryTimer);
  currentLiveIdx = -1;
  document.getElementById('viewer').classList.remove('open');
  document.getElementById('vLoader').classList.remove('show');
  const vbody = document.getElementById('vBody');
  Array.from(vbody.children).forEach(ch => {
    if (ch.id === 'vLoader') return;
    if (ch.tagName === 'IMG') ch.src = '';
    if (ch.tagName === 'VIDEO') { try { ch.pause(); ch.removeAttribute('src'); ch.load(); } catch (e) {} }
    ch.remove();
  });
  bridgeKeepScreen(false);
  bridgeViewerOpen(false);
}

async function sendTelegramTest(idx) {
  toast('กำลังถ่ายภาพและอัดคลิป 5 วิ ส่งเข้า Telegram...');
  try {
    const r = await fetch('/api/test-telegram/' + idx, { method: 'POST' });
    const d = await r.json();
    toast(d.ok ? 'ส่งภาพและคลิปเข้า Telegram สำเร็จแล้ว!' : 'ส่งไม่สำเร็จ กรุณาเช็กการตั้งค่า Telegram บนคอม');
  } catch (e) {
    toast('ส่งไม่สำเร็จ กรุณาลองใหม่อีกครั้ง');
  }
}

let statusBusy = false;
async function loadStatus(forceSnap) {
  if (statusBusy) return;
  statusBusy = true;
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 6000);
    const r = await fetch('/api/status', { signal: ctrl.signal });
    clearTimeout(timer);
    const d = await r.json();
    const tq = forceSnap ? Date.now() : Math.floor(Date.now() / 15000);

    document.getElementById('hdrSub').textContent =
      (d.router.online ? 'เราเตอร์ปกติ' : 'เราเตอร์ออฟไลน์') + ` • กล้องออนไลน์ ${d.online_count}/${d.cameras.length}`;

    document.getElementById('routerCard').innerHTML = `
      <div class="r-left">
        <div class="r-title">
          <span class="r-dot ${d.router.online ? 'on' : 'off'}" aria-hidden="true"></span>
          <span>เราเตอร์หลัก (${d.router.ip})</span>
        </div>
        <div class="r-sub">LAN: ${d.lan_ip}${d.tailscale_ip ? ' • VPN: ' + d.tailscale_ip : ''}</div>
      </div>
      <div class="r-right">
        <span class="stat-chip">ออนไลน์ ${d.online_count}/${d.cameras.length}</span>
        ${IS_IN_APP ? `<button type="button" class="mini-theme-btn" onclick="toggleTheme()" aria-label="สลับธีมมืดสว่าง"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2"/></svg></button>` : ''}
      </div>`;

    const svgPlay = `<svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>`;
    const svgSend = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></svg>`;
    const svgOff = `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m2 2 20 20"/><path d="M16 16v1a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2"/><path d="m23 7-7 5 7 5V7Z"/></svg>`;

    document.getElementById('camList').innerHTML = d.cameras.map((c, i) => {
      const safeName = (c.name || ('กล้อง ' + (i + 1))).replace(/'/g, '');
      if (!c.ip) {
        return `<div class="empty-card">
          <div>
            <div style="font-weight:700;font-size:14.5px">${safeName}</div>
            <div style="font-size:12px;color:var(--sub)">รอเสียบสาย LAN เพิ่มกล้อง</div>
          </div>
          <span class="empty-pill">ว่าง</span>
        </div>`;
      }
      const preview = c.online
        ? `<img src="/snapshot/${i}?t=${tq}" onerror="this.style.display='none'" alt="${safeName}">
           <span class="cam-badge b-live"><span class="dot"></span> ออนไลน์</span>
           <div class="play-fab" aria-hidden="true">${svgPlay}</div>`
        : `<div class="placeholder">${svgOff}<span>ไม่พบสัญญาณจากกล้อง (${c.ip})<br>เช็กปลั๊กไฟหรือสาย LAN</span></div>
           <span class="cam-badge b-off"><span class="dot"></span> ออฟไลน์</span>`;
      return `<article class="cam-card">
        <div class="cam-preview" role="button" tabindex="0" onclick="${c.online ? `openLive(${i},'${safeName}')` : `toast('กล้องนี้กำลังออฟไลน์อยู่ครับ')`}" aria-label="เปิดดูภาพสด ${safeName}">${preview}</div>
        <div class="cam-body">
          <div class="cam-head">
            <div class="cam-name">${safeName}</div>
            <div class="cam-ip">${c.ip}</div>
          </div>
          <div class="actions">
            <button type="button" class="btn btn-primary" ${c.online ? '' : 'disabled'} onclick="openLive(${i},'${safeName}')">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>
              <span>ดูภาพสด</span>
            </button>
            <button type="button" class="btn btn-secondary" ${c.online ? '' : 'disabled'} onclick="sendTelegramTest(${i})">
              ${svgSend}
              <span>ส่ง Telegram</span>
            </button>
          </div>
        </div>
      </article>`;
    }).join('');
  } catch (e) {
    document.getElementById('hdrSub').textContent = 'กำลังลองเชื่อมต่อใหม่...';
  } finally {
    statusBusy = false;
  }
}

async function loadRecs() {
  try {
    const r = await fetch('/api/recordings');
    const d = await r.json();
    document.getElementById('recPath').textContent = d.dir || '';
    allRecFiles = d.files || [];
    renderRecs();
  } catch (e) {
    document.getElementById('recList').innerHTML = '<div style="grid-column:1/-1;color:var(--sub);padding:16px 0">โหลดรายการคลิปไม่สำเร็จ แตะปุ่มอัปเดตอีกครั้งครับ</div>';
  }
}

function renderRecs() {
  const list = allRecFiles.filter(f => recFilter === 'all' || f.category === recFilter);
  const el = document.getElementById('recList');
  if (!list.length) {
    el.innerHTML = '<div style="grid-column:1/-1;color:var(--sub);padding:18px 4px;text-align:center">ยังไม่มีไฟล์ภาพหรือคลิปในหมวดหมู่นี้</div>';
    return;
  }
  const svgVid = `<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>`;
  el.innerHTML = list.map(f => {
    const badgeCls = f.category === 'alert' ? 'alert' : (f.category === 'continuous' ? 'cont' : '');
    const badgeTxt = f.category === 'alert'
      ? (f.is_video ? 'แจ้งเตือน • คลิป' : 'แจ้งเตือน • ภาพ')
      : (f.category === 'continuous' ? 'บันทึก 24 ชม.' : (f.is_video ? 'วิดีโอ' : 'รูปภาพ'));
    const safeName = (f.name || '').replace(/'/g, '');
    const sizeTxt = f.size_kb >= 1024 ? ((f.size_kb / 1024).toFixed(1) + ' MB') : (f.size_kb + ' KB');
    return `<div class="rec-tile" role="button" tabindex="0" onclick="openMedia('${f.url}','${safeName}',${f.is_video})">
      <div class="rec-thumb">
        ${f.is_video ? svgVid : `<img src="${f.url}" loading="lazy" alt="${safeName}">`}
        <span class="rec-type ${badgeCls}">${badgeTxt}</span>
      </div>
      <div class="rec-meta">
        <b title="${safeName}">${safeName}</b>
        <span>${f.date} • ${sizeTxt}</span>
      </div>
    </div>`;
  }).join('');
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden && currentLiveIdx >= 0) closeViewer();
});

loadStatus(false);
setInterval(() => {
  if (!document.hidden && activeTab === 'Cams' && currentLiveIdx < 0) loadStatus(false);
}, 15000);
</script>
</body>
</html>"""


class MobileHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        m = re.match(r"^/api/test-telegram/(\d+)$", self.path)
        if m:
            idx = int(m.group(1))
            cfg = load_cfg()
            if 0 <= idx < len(cfg.get("Cameras", [])):
                import ai_worker
                ok = ai_worker.run_test_alert(cfg, idx, CONFIG_PATH)
                gc.collect()
                self._send_json({"ok": bool(ok)})
            else:
                self._send_json({"ok": False, "error": "ไม่พบกล้อง"}, 404)
            return
        self.send_error(404)

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json({
                "ok": True,
                "version": APP_VERSION,
                "lan_ip": get_lan_ip(),
                "tailscale_ip": get_tailscale_ip(),
            })
            return

        if path == "/" or path == "/index.html":
            body = MOBILE_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/download/apk":
            apk_candidates = [
                os.path.join(SCRIPT_DIR, "CCTV-Monitor-Mobile.apk"),
                r"c:\AI\CCTV-Mobile-Android\app\build\outputs\apk\debug\app-debug.apk",
            ]
            apk_file = next((p for p in apk_candidates if os.path.isfile(p)), "")
            if not apk_file:
                self.send_error(404, "APK not found")
                return
            size = os.path.getsize(apk_file)
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Disposition", 'attachment; filename="CCTV-Monitor-Mobile.apk"')
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with open(apk_file, "rb") as f:
                while True:
                    buf = f.read(65536)
                    if not buf:
                        break
                    self.wfile.write(buf)
            return

        if path == "/manifest.json":
            self._send_json({
                "name": "CCTV & Router Monitor",
                "short_name": "CCTV บ้าน",
                "start_url": "/",
                "display": "standalone",
                "background_color": "#0B1120",
                "theme_color": "#0B1120",
                "icons": [{"src": "/icon.png", "sizes": "192x192", "type": "image/png"}],
            })
            return

        if path == "/icon.png":
            for cand in (os.path.join(SCRIPT_DIR, "app.png"), os.path.join(SCRIPT_DIR, "app.ico")):
                if os.path.exists(cand):
                    with open(cand, "rb") as f:
                        data = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png" if cand.endswith(".png") else "image/x-icon")
                    self.send_header("Cache-Control", "public, max-age=86400")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            self.send_error(404)
            return

        if path == "/api/status":
            now_s = time.time()
            if _status_cache["data"] is not None and (now_s - _status_cache["ts"]) < 5.0:
                self._send_json(_status_cache["data"])
                return
            cfg = load_cfg()
            r_ip = cfg.get("RouterIp", "192.168.0.1")
            cams = cfg.get("Cameras", [])
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                fr = ex.submit(check_target, r_ip, (80, 443))
                fcs = [ex.submit(check_target, c.get("Ip", ""), (554, 80)) for c in cams]
                r_on = fr.result()
                c_ons = [f.result() for f in fcs]
            cam_list = [
                {"name": c.get("Name") or f"กล้อง {i + 1}", "ip": c.get("Ip") or "", "online": c_ons[i]}
                for i, c in enumerate(cams)
            ]
            payload = {
                "version": APP_VERSION,
                "router": {"ip": r_ip, "online": r_on},
                "lan_ip": get_lan_ip(),
                "tailscale_ip": get_tailscale_ip(),
                "online_count": sum(1 for x in c_ons if x),
                "cameras": cam_list,
            }
            _status_cache["ts"] = now_s
            _status_cache["data"] = payload
            self._send_json(payload)
            return

        if path == "/api/recordings":
            cfg = load_cfg()
            rec_root = get_rec_root(cfg)
            items = []
            for dp, _, fns in os.walk(rec_root):
                for fn in fns:
                    if not fn.lower().endswith((".jpg", ".jpeg", ".png", ".mp4")):
                        continue
                    fp = os.path.join(dp, fn)
                    rel = os.path.relpath(fp, rec_root).replace("\\", "/")
                    try:
                        st = os.stat(fp)
                    except OSError:
                        continue
                    if st.st_size < 128:
                        continue
                    if "บันทึกตลอดเวลา" in rel or "continuous" in rel.lower():
                        cat = "continuous"
                    elif "แจ้งเตือน" in rel or "alert" in rel.lower() or "person" in fn.lower():
                        cat = "alert"
                    else:
                        cat = "other"
                    items.append({
                        "name": fn,
                        "rel": rel,
                        "category": cat,
                        "url": "/media/" + urllib.parse.quote(rel),
                        "is_video": fn.lower().endswith(".mp4"),
                        "mtime": st.st_mtime,
                        "date": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M:%S"),
                        "size_kb": max(1, int(st.st_size / 1024)),
                    })
            items.sort(key=lambda x: x["mtime"], reverse=True)
            self._send_json({"dir": rec_root, "files": items[:120]})
            return

        if path.startswith("/media/"):
            cfg = load_cfg()
            rec_root = os.path.realpath(get_rec_root(cfg))
            rel = urllib.parse.unquote(path[len("/media/"):]).lstrip("/")
            full = os.path.realpath(os.path.join(rec_root, rel))
            if not full.startswith(rec_root) or not os.path.isfile(full):
                self.send_error(404)
                return
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            size = os.path.getsize(full)
            rng = self.headers.get("Range")
            try:
                if rng and rng.startswith("bytes="):
                    m = re.match(r"bytes=(\d+)-(\d*)", rng)
                    if m:
                        start = int(m.group(1))
                        end = int(m.group(2)) if m.group(2) else size - 1
                        end = min(end, size - 1)
                        length = end - start + 1
                        self.send_response(206)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                        self.send_header("Content-Length", str(length))
                        self.end_headers()
                        with open(full, "rb") as f:
                            f.seek(start)
                            rem = length
                            while rem > 0:
                                chunk = f.read(min(65536, rem))
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                                rem -= len(chunk)
                        return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(size))
                self.end_headers()
                with open(full, "rb") as f:
                    while True:
                        buf = f.read(65536)
                        if not buf:
                            break
                        self.wfile.write(buf)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            return

        m_snap = re.match(r"^/snapshot/(\d+)$", path)
        if m_snap:
            idx = int(m_snap.group(1))
            now_s = time.time()
            live_jpg = os.path.join(SCRIPT_DIR, "logs", f"cam{idx + 1}_live.jpg")
            if os.path.isfile(live_jpg) and (now_s - os.path.getmtime(live_jpg)) < 15.0:
                try:
                    with open(live_jpg, "rb") as f:
                        data = f.read()
                    if data:
                        self.send_response(200)
                        self.send_header("Content-Type", "image/jpeg")
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                except Exception:
                    pass
            cached = _snap_cache.get(idx)
            if cached and (now_s - cached[0]) < 10.0:
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(cached[1])))
                self.end_headers()
                self.wfile.write(cached[1])
                return
            with _snap_lock:
                cached = _snap_cache.get(idx)
                if not (cached and (time.time() - cached[0]) < 10.0):
                    import cv2
                    import ai_worker
                    cv2.setNumThreads(1)
                    cfg = load_cfg()
                    if 0 <= idx < len(cfg.get("Cameras", [])):
                        cam = cfg["Cameras"][idx]
                        u = ai_worker.build_rtsp_url((cam.get("Ip") or "").strip(), (cam.get("User") or "").strip(), cam.get("Pass") or "", (cam.get("Path") or "stream1").strip())
                        cap, fr = ai_worker.try_open_rtsp(u, timeout_sec=3.5)
                        if cap is not None:
                            cap.release()
                            h, w = fr.shape[:2]
                            sc = min(560.0 / max(w, 1), 560.0 / max(h, 1), 1.0)
                            sm = cv2.resize(fr, (int(w * sc), int(h * sc))) if sc < 1.0 else fr
                            ok_e, jpg = cv2.imencode(".jpg", sm, [cv2.IMWRITE_JPEG_QUALITY, 72])
                            if ok_e:
                                _snap_cache[idx] = (time.time(), jpg.tobytes())
                            gc.collect()
            cached = _snap_cache.get(idx)
            if cached:
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(cached[1])))
                self.end_headers()
                self.wfile.write(cached[1])
            else:
                self.send_error(503)
            return

        m_stream = re.match(r"^/stream/(\d+)$", path)
        if m_stream:
            import cv2
            import ai_worker
            cv2.setNumThreads(1)
            idx = int(m_stream.group(1))
            cfg = load_cfg()
            if idx < 0 or idx >= len(cfg.get("Cameras", [])):
                self.send_error(404)
                return
            cap, first, _, _ = ai_worker.resolve_camera_stream(cfg["Cameras"][idx], CONFIG_PATH, idx)
            if cap is None:
                self.send_error(503, "Camera offline")
                return
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            frame = first
            try:
                while True:
                    h, w = frame.shape[:2]
                    sc = min(640.0 / max(w, 1), 640.0 / max(h, 1), 1.0)
                    small = cv2.resize(frame, (int(w * sc), int(h * sc))) if sc < 1.0 else frame
                    ok_enc, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 68])
                    if ok_enc:
                        data = jpg.tobytes()
                        self.wfile.write(
                            b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                            + str(len(data)).encode()
                            + b"\r\n\r\n"
                            + data
                            + b"\r\n"
                        )
                        self.wfile.flush()
                    t_next = time.time() + 0.14
                    while time.time() < t_next:
                        if not cap.grab():
                            break
                        time.sleep(0.02)
                    ok, nf = cap.retrieve()
                    if not ok or nf is None:
                        break
                    frame = nf
            except (BrokenPipeError, ConnectionResetError, OSError, Exception):
                pass
            finally:
                cap.release()
                gc.collect()
            return

        self.send_error(404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8088)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), MobileHandler)
    srv.daemon_threads = True
    lan = get_lan_ip()
    ts = get_tailscale_ip()
    print(f"MOBILE_SERVER_READY=http://{lan}:{args.port}/" + (f" (VPN: http://{ts}:{args.port}/)" if ts else ""), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
