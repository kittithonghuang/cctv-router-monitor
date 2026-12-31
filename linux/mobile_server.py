#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CCTV Mobile Web App & iOS PWA Server v1.3.0
- ใช้งานได้ทั้งแอป Android (CCTV บ้าน) และ iPhone/iPad (Safari -> เพิ่มไปยังหน้าจอโฮม)
- เปิดจากมือถือที่: http://<IP เครื่องคอม>:8088 (ในบ้านใช้ Wi-Fi, นอกบ้านเปิด Tailscale VPN)
"""
import argparse
import base64
import concurrent.futures
import datetime
import gc
import hashlib
import json
import mimetypes
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

APP_VERSION = "1.7.0"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
_status_cache = {"ts": 0.0, "data": None}
_net_cache = {"ts": 0.0, "lan": "", "ts_ip": "", "busy": False}
_tg_cache = {"token": "", "url": "", "ts": 0.0, "busy": False}
_snap_cache = {}
_snap_lock = threading.Lock()


def _refresh_tg_bot_url_async(token):
    if not token or _tg_cache["busy"]:
        return
    _tg_cache["busy"] = True

    def _run():
        url_out = ""
        try:
            import urllib.request
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{token}/getMe",
                headers={"User-Agent": f"CCTVMonitor/{APP_VERSION}"},
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            uname = ((data.get("result") or {}).get("username") or "").strip()
            if uname:
                url_out = f"https://t.me/{uname}"
        except Exception:
            pass
        finally:
            _tg_cache["token"] = token
            if url_out:
                _tg_cache["url"] = url_out
            _tg_cache["ts"] = time.time()
            _tg_cache["busy"] = False

    threading.Thread(target=_run, daemon=True).start()


def get_telegram_bot_url(cfg=None):
    try:
        if cfg is None:
            cfg = load_cfg()
        token = ((cfg.get("Telegram") or {}).get("BotToken") or "").strip()
    except Exception:
        token = ""
    if not token:
        return ""
    now_s = time.time()
    if _tg_cache["token"] != token or (not _tg_cache["url"] and (now_s - _tg_cache["ts"]) > 300.0):
        _refresh_tg_bot_url_async(token)
    return _tg_cache["url"] if _tg_cache["token"] == token else ""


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
            out = subprocess.check_output([exe, "ip", "-4"], text=True, stderr=subprocess.DEVNULL, timeout=1.5)
            ip = out.strip().splitlines()[0].strip()
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip):
                return ip
        except Exception:
            continue
    return ""


def _refresh_net_cache_async():
    if _net_cache["busy"]:
        return
    _net_cache["busy"] = True
    def _run():
        try:
            _net_cache["lan"] = get_lan_ip()
            _net_cache["ts_ip"] = get_tailscale_ip()
            _net_cache["ts"] = time.time()
        finally:
            _net_cache["busy"] = False
    threading.Thread(target=_run, daemon=True).start()


def get_cached_net_info():
    if (time.time() - _net_cache["ts"]) > 30.0:
        _refresh_net_cache_async()
    return (_net_cache["lan"] or "127.0.0.1"), _net_cache["ts_ip"]


MOBILE_HTML = r"""<!DOCTYPE html>
<html lang="th" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#111827" id="metaThemeColor">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="CCTV บ้าน">
<link rel="manifest" href="/manifest.json">
<link rel="icon" href="/icon.png">
<link rel="apple-touch-icon" href="/icon.png">
<title>CCTV บ้าน — ดูกล้องสด &amp; คลิปย้อนหลัง</title>
<style>
  :root {
    /* True Dark Mode (Midnight Slate) + Unified Security Blue Accent */
    --bg: #0B1120;
    --surface: #111827;
    --nav-bg: #111827;
    --nav-ink: #F8FAFC;
    --nav-sub: #94A3B8;
    --nav-active: #38BDF8;
    --nav-inactive: #94A3B8;
    --card: #162032;
    --card-elev: #1E293B;
    --ink: #F8FAFC;
    --sub: #94A3B8;
    --line: #1E293B;
    --line-strong: #334155;
    --accent: #0284C7;
    --accent-ink: #FFFFFF;
    --accent-soft: rgba(56, 189, 248, 0.16);
    --blue: #0284C7;
    --blue-ink: #FFFFFF;
    --blue-soft: rgba(56, 189, 248, 0.16);
    --sky: #38BDF8;
    --playhead: #F59E0B;
    --playhead-ink: #1C1917;
    --teal: #0EA5E9;
    --red: #EF4444;
    --red-soft: rgba(239, 68, 68, 0.16);
    --amber: #F59E0B;
    --radius-lg: 18px;
    --radius-md: 14px;
    --radius-sm: 10px;
  }
  html[data-theme="light"] {
    /* True Light Mode (Crisp Neutral Light) + Exact Same Security Blue Accent */
    --bg: #F1F5F9;
    --surface: #FFFFFF;
    --nav-bg: #FFFFFF;
    --nav-ink: #0F172A;
    --nav-sub: #475569;
    --nav-active: #0284C7;
    --nav-inactive: #64748B;
    --card: #FFFFFF;
    --card-elev: #F8FAFC;
    --ink: #0F172A;
    --sub: #475569;
    --line: #E2E8F0;
    --line-strong: #CBD5E1;
    --accent: #0284C7;
    --accent-ink: #FFFFFF;
    --accent-soft: #E0F2FE;
    --blue: #0284C7;
    --blue-ink: #FFFFFF;
    --blue-soft: #E0F2FE;
    --sky: #0369A1;
    --playhead: #EA580C;
    --playhead-ink: #FFFFFF;
    --red-soft: #FEE2E2;
  }
  html[data-theme="light"] .tl-scroller { background: #F8FAFC; border-color: #CBD5E1; }
  html[data-theme="light"] .tl-ticks { border-bottom-color: #CBD5E1; }
  html[data-theme="light"] .tl-tick { border-left-color: #CBD5E1; color: #334155; }
  html[data-theme="light"] .tl-tick-minor { border-left-color: rgba(148, 163, 184, 0.45); }
  html[data-theme="light"] .tl-bars {
    background: repeating-linear-gradient(
      -45deg,
      rgba(148, 163, 184, 0.14),
      rgba(148, 163, 184, 0.14) 6px,
      rgba(226, 232, 240, 0.55) 6px,
      rgba(226, 232, 240, 0.55) 12px
    );
  }
  html[data-theme="light"] .tl-bar-cont {
    background: linear-gradient(180deg, #0EA5E9 0%, #0284C7 100%);
    border-color: #0369A1;
    box-shadow: 0 0 8px rgba(2, 132, 199, 0.30);
  }
  html[data-theme="light"] .tl-hr-btn:disabled {
    opacity: 0.34; border-color: #CBD5E1; background: #E2E8F0; color: #94A3B8;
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
  body.in-app { padding-bottom: calc(18px + env(safe-area-inset-bottom, 0px)); }
  body.in-app .site-header, body.in-app .tabs, body.in-app .router-bar { display: none !important; }
  body.in-app .wrap { padding-top: 10px; }
  body.in-app .vhead { padding-top: 10px !important; }
  body.in-app .vfoot { padding-bottom: 10px !important; }
  button { font-family: inherit; cursor: pointer; }
  :focus-visible { outline: 2px solid var(--sky); outline-offset: 2px; }

  /* Sticky Top Header (Shown in iOS Safari / Mobile Browser) */
  .site-header {
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--nav-bg);
    color: var(--nav-ink);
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
    background: rgba(255, 255, 255, 0.14); border: 1px solid rgba(255, 255, 255, 0.32);
    color: var(--nav-ink); display: grid; place-items: center; flex-shrink: 0;
  }
  .hdr-title { margin: 0; font-size: 17px; font-weight: 700; letter-spacing: -0.02em; color: var(--nav-ink); }
  .hdr-sub { font-size: 12px; color: var(--nav-sub); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .hdr-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
  .site-header .icon-btn {
    background: rgba(255, 255, 255, 0.15);
    color: var(--nav-ink);
    border-color: rgba(255, 255, 255, 0.32);
  }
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
  .btn-primary { background: var(--blue); color: var(--blue-ink); }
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

  /* Recordings Mode Switcher & 24h Interactive Timeline */
  .seg-switch {
    display: grid; grid-template-columns: 1fr 1fr; gap: 6px;
    background: var(--surface); border: 1px solid var(--line);
    border-radius: 14px; padding: 4px; margin-bottom: 12px;
  }
  .seg-btn {
    min-height: 44px; border: 0; border-radius: 10px;
    background: transparent; color: var(--sub);
    font-size: 13.5px; font-weight: 700;
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    transition: background 150ms ease, color 150ms ease;
  }
  .seg-btn.active { background: var(--accent); color: var(--accent-ink); }

  .tl-controls {
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px;
  }
  .tl-select {
    flex: 1; min-width: 135px; min-height: 44px;
    background: var(--surface); color: var(--ink);
    border: 1px solid var(--line-strong); border-radius: 10px;
    padding: 8px 10px; font-size: 13.5px; font-weight: 600;
  }
  .tl-stage {
    position: relative; width: 100%; aspect-ratio: 16 / 9;
    background: #020617; border-radius: var(--radius-md);
    border: 1px solid var(--line); overflow: hidden;
    display: flex; align-items: center; justify-content: center;
  }
  .tl-stage video { width: 100%; height: 100%; object-fit: contain; background: #000; display: none; }
  .tl-stage video.ready { display: block; }
  .tl-stage.fs {
    position: fixed; inset: 0; z-index: 95; width: 100vw; height: 100vh;
    aspect-ratio: auto; border-radius: 0; border: 0; background: #000;
  }
  .tl-fs-exit {
    position: absolute; top: calc(14px + env(safe-area-inset-top, 0px)); right: 14px;
    z-index: 96; display: none; align-items: center; gap: 6px;
    min-height: 40px; padding: 6px 14px; border-radius: 999px;
    background: rgba(15, 23, 42, 0.85); color: #F8FAFC; border: 1px solid rgba(255,255,255,0.22);
    font-size: 13px; font-weight: 700;
  }
  .tl-stage.fs .tl-fs-exit { display: inline-flex; }
  .tl-overlay-clock {
    position: absolute; top: 10px; left: 10px; z-index: 4;
    padding: 4px 10px; border-radius: 999px;
    background: rgba(2, 6, 23, 0.78); border: 1px solid rgba(56, 189, 248, 0.4);
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 13px; font-weight: 800; color: #F8FAFC;
    pointer-events: none;
  }
  .tl-empty-stage {
    color: #94A3B8; text-align: center; padding: 18px; font-size: 13.5px;
    display: flex; flex-direction: column; align-items: center; gap: 10px;
  }
  .tl-center-play {
    position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%);
    width: 60px; height: 60px; border-radius: 50%; z-index: 5;
    border: 2px solid rgba(255, 255, 255, 0.85);
    background: rgba(2, 132, 199, 0.88); color: #FFFFFF;
    display: none; align-items: center; justify-content: center;
    box-shadow: 0 6px 20px rgba(0, 0, 0, 0.55);
  }
  .tl-center-play.show { display: flex; }
  .empty-group {
    background: var(--card); border: 1px dashed var(--line-strong); border-radius: var(--radius-md);
    padding: 10px 14px; color: var(--sub); font-size: 13px;
  }
  .empty-group summary {
    cursor: pointer; font-weight: 700; color: var(--sub); list-style: none;
    display: flex; justify-content: space-between; align-items: center;
  }
  .empty-group summary::-webkit-details-marker { display: none; }
  .empty-group-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }

  /* Unified Continuous Playback Transport Bar */
  .tl-transport {
    display: flex; align-items: center; justify-content: space-between;
    gap: 6px; margin-top: 10px; padding: 8px 10px;
    background: var(--surface); border: 1px solid var(--line); border-radius: 12px;
  }
  .tl-tr-left { display: flex; align-items: center; gap: 6px; }
  .tl-tr-right { display: flex; align-items: center; gap: 6px; }
  .tl-play-btn {
    min-width: 44px; min-height: 44px; border-radius: 12px; border: 0;
    background: var(--accent); color: var(--accent-ink);
    display: inline-flex; align-items: center; justify-content: center;
    padding: 0 12px; gap: 5px; font-size: 13px; font-weight: 800;
  }
  .tl-mini-btn {
    min-width: 38px; min-height: 38px; border-radius: 10px;
    border: 1px solid var(--line-strong); background: var(--card-elev); color: var(--ink);
    display: inline-flex; align-items: center; justify-content: center;
    padding: 0 9px; font-size: 12px; font-weight: 700;
  }
  .tl-mini-btn:active { background: var(--blue); color: var(--blue-ink); border-color: var(--blue); }
  .tl-now-meta {
    display: flex; align-items: baseline; justify-content: space-between;
    gap: 8px; margin-top: 10px; padding: 0 2px;
  }
  .tl-clock {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 20px; font-weight: 800; color: var(--accent); letter-spacing: 0.03em;
  }
  .tl-seg-label { font-size: 12px; color: var(--sub); font-weight: 600; text-align: right; }

  .tl-zoom-row {
    display: flex; align-items: center; justify-content: space-between;
    gap: 8px; margin-top: 10px; margin-bottom: 6px;
  }
  .tl-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: 11px; color: var(--sub); }
  .tl-legend span { display: inline-flex; align-items: center; gap: 4px; }
  .lg-box { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
  .tl-zoom-btns { display: flex; gap: 4px; }
  .z-btn {
    min-height: 32px; padding: 4px 10px; border-radius: 8px;
    border: 1px solid var(--line-strong); background: var(--card-elev); color: var(--sub);
    font-size: 12px; font-weight: 700;
  }
  .z-btn.active { background: var(--blue); color: var(--blue-ink); border-color: var(--blue); }

  /* Interactive 24h Scrubber with Dimmed Unclickable Empty Zones */
  .tl-scroller {
    position: relative; overflow-x: auto; -webkit-overflow-scrolling: touch;
    background: #0F172A; border: 1px solid var(--line-strong); border-radius: 14px;
    padding: 8px 0 10px; touch-action: pan-x;
  }
  .tl-track {
    position: relative; height: 86px; user-select: none; -webkit-user-select: none;
  }
  .tl-ticks {
    position: absolute; top: 0; left: 0; right: 0; height: 24px;
    border-bottom: 1px solid #334155; pointer-events: none; overflow: hidden;
  }
  .tl-tick {
    position: absolute; top: 0; bottom: 0; border-left: 1px solid #334155;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11px; font-weight: 600; color: #94A3B8;
    padding-left: 5px; line-height: 22px; white-space: nowrap;
  }
  .tl-tick-minor {
    position: absolute; top: 14px; bottom: 0; border-left: 1px solid rgba(100, 116, 139, 0.45);
    pointer-events: none;
  }
  .tl-bars {
    position: absolute; top: 26px; left: 0; right: 0; height: 50px;
    /* Dimmed hatched background = no footage (disabled / unclickable) */
    background: repeating-linear-gradient(
      -45deg,
      rgba(51, 65, 85, 0.25),
      rgba(51, 65, 85, 0.25) 6px,
      rgba(15, 23, 42, 0.45) 6px,
      rgba(15, 23, 42, 0.45) 12px
    );
    cursor: not-allowed;
  }
  .tl-bar-cont {
    position: absolute; top: 7px; height: 36px; min-width: 6px;
    background: linear-gradient(180deg, #38BDF8 0%, #0284C7 100%);
    border-radius: 4px; border: 1px solid rgba(125, 211, 252, 0.9);
    box-shadow: 0 0 8px rgba(14, 165, 233, 0.35);
    cursor: pointer;
  }
  .tl-bar-alert {
    position: absolute; top: 2px; height: 46px; min-width: 6px;
    background: linear-gradient(180deg, #F87171 0%, #DC2626 100%);
    border-radius: 4px; border: 1px solid #FCA5A5;
    box-shadow: 0 0 10px rgba(239, 68, 68, 0.65);
    cursor: pointer; z-index: 2;
  }
  .tl-playhead {
    position: absolute; top: 24px; bottom: 0; width: 3px;
    background: var(--playhead); z-index: 8; pointer-events: none;
    box-shadow: 0 0 10px rgba(245, 158, 11, 0.85);
  }
  .tl-playhead-knob {
    position: absolute; top: 14px; left: -13px;
    width: 28px; height: 24px; border-radius: 999px;
    background: var(--playhead); border: 2px solid var(--playhead-ink);
    display: flex; align-items: center; justify-content: center;
    pointer-events: auto; cursor: grab; touch-action: none;
    box-shadow: 0 2px 10px rgba(0,0,0,0.55);
  }
  .tl-playhead-knob:active { cursor: grabbing; transform: scale(1.08); }
  .tl-playhead-knob::after {
    content: ''; width: 8px; height: 8px; border-radius: 50%; background: var(--playhead-ink);
  }
  .tl-scrub-tip {
    position: absolute; top: -32px; left: 50%; transform: translateX(-50%);
    background: var(--playhead); color: var(--playhead-ink); font-family: ui-monospace, Menlo, monospace;
    font-size: 11.5px; font-weight: 800; padding: 3px 8px; border-radius: 999px;
    white-space: nowrap; display: none; box-shadow: 0 4px 12px rgba(0,0,0,0.45);
  }
  .tl-scrub-tip.show { display: block; }
  .tl-scrub-tip.empty { background: #475569; color: #E2E8F0; }

  /* 24-Hour Compact Single-Row Horizontal Hour Strip (Empty hours dimmed & disabled) */
  .tl-hours-title {
    margin-top: 10px; margin-bottom: 5px; font-size: 11.5px; font-weight: 600; color: var(--sub);
    display: flex; justify-content: space-between; align-items: center;
  }
  .tl-hours-grid {
    display: flex; gap: 5px; overflow-x: auto; -webkit-overflow-scrolling: touch;
    padding-bottom: 4px; scrollbar-width: none;
  }
  .tl-hours-grid::-webkit-scrollbar { display: none; }
  .tl-hr-btn {
    flex: 0 0 auto; min-width: 52px; min-height: 36px; padding: 6px 8px; border-radius: 9px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px; font-weight: 700; line-height: 1.3;
    border: 1px solid rgba(56, 189, 248, 0.55); background: rgba(14, 165, 233, 0.14); color: #E0F2FE;
    display: inline-flex; align-items: center; justify-content: center;
  }
  html[data-theme="light"] .tl-hr-btn { color: #0369A1; background: rgba(14, 165, 233, 0.12); }
  .tl-hr-btn.has-alert { border-color: rgba(239, 68, 68, 0.75); background: rgba(239, 68, 68, 0.16); }
  .tl-hr-btn.active { background: #0284C7; color: #FFFFFF; border-color: #38BDF8; }
  .tl-hr-btn:disabled {
    opacity: 0.22; border-color: transparent; background: rgba(30, 41, 59, 0.32);
    color: #64748B; cursor: not-allowed; pointer-events: none;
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
  .rec-meta { padding: 10px 11px; display: flex; flex-direction: column; gap: 4px; }
  .rec-meta-cam {
    display: inline-flex; align-items: center; gap: 5px; align-self: flex-start;
    padding: 3px 8px; border-radius: 999px;
    background: var(--accent-soft); color: var(--accent);
    font-size: 11.5px; font-weight: 700; line-height: 1.4;
  }
  html[data-theme="light"] .rec-meta-cam { color: #0369A1; }
  .rec-meta-time {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 13px; font-weight: 800; color: var(--ink); line-height: 1.45;
  }
  .rec-meta-date { font-size: 12px; color: var(--sub); font-weight: 600; line-height: 1.45; }
  .alert-subtabs {
    display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; margin-top: 12px;
  }
  .alert-subtab {
    min-height: 44px; padding: 8px 6px; border-radius: 11px;
    border: 1px solid var(--line-strong); background: var(--card-elev); color: var(--sub);
    font-size: 12.5px; font-weight: 700; line-height: 1.35; text-align: center;
  }
  .alert-subtab.active {
    background: var(--accent); color: var(--accent-ink); border-color: var(--accent);
  }
  .alert-subtab.active-red {
    background: #DC2626; color: #FFFFFF; border-color: #EF4444;
  }
  .rec-filters {
    display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px;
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
    background: var(--nav-bg);
    border-top: 1px solid var(--line);
    padding-bottom: env(safe-area-inset-bottom, 0px);
    display: flex;
  }
  .tab {
    flex: 1; min-height: 56px; border: 0; background: transparent;
    padding: 8px 6px; font-size: 12.5px; font-weight: 700; color: var(--nav-inactive);
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px;
  }
  .tab.active { color: var(--nav-active); }

  /* Full-Screen Resilient Live & Media Viewer */
  .viewer {
    display: none; position: fixed; inset: 0; z-index: 60;
    background: #020617; flex-direction: column;
  }
  .viewer.open { display: flex; }
  .viewer.fs .vhead, .viewer.fs .vfoot { display: none !important; }
  .viewer.fs .vbody { padding: 0; }
  .viewer.fs .vbody img, .viewer.fs .vbody video { width: 100%; height: 100%; max-width: 100vw; max-height: 100vh; border-radius: 0; object-fit: contain; }
  .fs-exit-btn {
    display: none; position: absolute; top: calc(12px + env(safe-area-inset-top, 0px)); right: 12px; z-index: 70;
    background: rgba(15, 23, 42, 0.72); color: #F8FAFC; border: 1px solid rgba(148, 163, 184, 0.45);
    border-radius: 999px; padding: 8px 14px; min-height: 40px; font-size: 12.5px; font-weight: 700;
    backdrop-filter: blur(6px); align-items: center; gap: 6px;
  }
  .viewer.fs .fs-exit-btn { display: inline-flex; }
  .v-fs-hint {
    position: absolute; bottom: 10px; left: 50%; transform: translateX(-50%);
    background: rgba(15, 23, 42, 0.72); color: #CBD5E1; font-size: 11.5px;
    padding: 4px 10px; border-radius: 999px; pointer-events: none;
  }
  .viewer.fs .v-fs-hint { display: none; }
  .vhead {
    color: var(--nav-ink);
    padding: calc(10px + env(safe-area-inset-top, 0px)) 14px 10px;
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
    background: var(--nav-bg);
    border-bottom: 1px solid var(--line);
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
    padding: 4px; overflow: hidden; background: #000;
  }
  .vbody img, .vbody video {
    width: 100%; height: 100%; max-width: 100%; max-height: 100%; border-radius: 6px; background: #000; object-fit: contain;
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
    border-top-color: #38BDF8;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  .vfoot {
    padding: 10px 12px calc(10px + env(safe-area-inset-bottom, 0px));
    background: var(--card);
    border-top: 1px solid var(--line);
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
  }
  .vfoot-btns { display: flex; gap: 6px; flex: 1; }
  .vfoot .btn { min-height: 44px; font-size: 12px; padding: 8px 6px; gap: 4px; white-space: nowrap; }
  .viewer.fs .ptz-dock { display: none !important; }

  /* Sleek Mobile Virtual Analog Joystick + Angle Lock Dock (Live Camera View) */
  .ptz-dock {
    display: none;
    background: var(--card);
    border-top: 1px solid var(--line);
    padding: 10px 14px 12px;
    user-select: none;
    -webkit-user-select: none;
    touch-action: manipulation;
  }
  .ptz-dock.open { display: block; }
  .ptz-hdr {
    display: flex; align-items: center; justify-content: space-between;
    gap: 8px; margin-bottom: 8px;
  }
  .ptz-label {
    font-size: 12.5px; font-weight: 700; color: var(--ink);
    display: inline-flex; align-items: center; gap: 6px;
  }
  .ptz-status {
    font-size: 11.5px; font-weight: 700; color: var(--sub);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 56%;
  }
  .ptz-status.locked { color: var(--amber); }
  .ptz-grid-wrap {
    display: flex; align-items: center; justify-content: space-between; gap: 14px;
    max-width: 450px; margin: 0 auto;
  }
  .joy-zone {
    position: relative;
    width: 144px; height: 144px;
    border-radius: 50%;
    background: radial-gradient(circle at center, var(--surface) 0%, var(--card-elev) 72%, var(--surface) 100%);
    border: 2px solid var(--line-strong);
    box-shadow: inset 0 0 18px rgba(0, 0, 0, 0.35);
    flex-shrink: 0;
    touch-action: none;
    user-select: none;
    -webkit-user-select: none;
    display: flex; align-items: center; justify-content: center;
    transition: border-color 140ms ease, opacity 140ms ease;
  }
  .joy-zone.active { border-color: var(--sky); box-shadow: inset 0 0 22px rgba(56, 189, 248, 0.18), 0 0 12px rgba(56, 189, 248, 0.24); }
  html[data-theme="light"] .joy-zone.active { box-shadow: inset 0 0 22px rgba(2, 132, 199, 0.16), 0 0 12px rgba(2, 132, 199, 0.22); }
  .joy-zone.locked { border-color: var(--amber); opacity: 0.72; }
  .joy-ring {
    position: absolute; inset: 14px; border-radius: 50%;
    border: 1px dashed var(--line-strong); pointer-events: none;
  }
  .joy-arrow {
    position: absolute; width: 22px; height: 22px;
    display: grid; place-items: center;
    color: var(--sub); pointer-events: none; opacity: 0.85;
  }
  .joy-arrow.up { top: 4px; left: 50%; transform: translateX(-50%); }
  .joy-arrow.down { bottom: 4px; left: 50%; transform: translateX(-50%); }
  .joy-arrow.left { left: 4px; top: 50%; transform: translateY(-50%); }
  .joy-arrow.right { right: 4px; top: 50%; transform: translateY(-50%); }
  .joy-arrow.lit { color: var(--accent); opacity: 1; }
  .joy-thumb {
    position: relative; z-index: 3;
    width: 58px; height: 58px; border-radius: 50%;
    background: linear-gradient(145deg, var(--accent) 0%, var(--blue) 100%);
    color: var(--accent-ink);
    border: 2px solid rgba(255, 255, 255, 0.45);
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.45);
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    font-size: 10.5px; font-weight: 800; pointer-events: none;
    transition: transform 95ms ease-out;
  }
  .joy-zone.active .joy-thumb { transition: none; }
  .joy-zone.locked .joy-thumb {
    background: var(--amber); color: #1C1917; border-color: rgba(255,255,255,0.65);
  }
  .ptz-btn {
    border: 1px solid var(--line-strong);
    background: var(--card-elev);
    color: var(--ink);
    border-radius: 13px;
    display: inline-flex; align-items: center; justify-content: center;
    font-size: 12px; font-weight: 700;
    touch-action: none;
    user-select: none;
    -webkit-user-select: none;
    transition: background 90ms ease, color 90ms ease, border-color 90ms ease;
  }
  .ptz-btn.pressed, .ptz-btn:active {
    background: var(--accent);
    color: var(--accent-ink);
    border-color: var(--accent);
  }
  .ptz-btn.btn-lock-on {
    background: #F59E0B;
    color: #1C1917;
    border-color: #FBBF24;
  }
  .ptz-btn.btn-lock-off {
    background: var(--accent);
    color: var(--accent-ink);
    border-color: var(--accent);
  }
  .ptz-side {
    flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 7px;
  }
  .ptz-side .ptz-btn {
    min-height: 46px; padding: 6px 8px; gap: 5px; font-size: 12px;
  }
  .ptz-side .ptz-wide { grid-column: 1 / -1; }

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
      <strong>ติดตั้งแอป “CCTV บ้าน” บน iPhone / iPad</strong>
      แตะปุ่มด้านล่างเพื่อติดตั้งไอคอนเต็มจอลงหน้าโฮม (ไม่หมดอายุ) หรือแตะปุ่มแชร์ใน Safari แล้วเลือก <b>เพิ่มไปยังหน้าจอโฮม</b>
      <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
        <a href="/download/ios-profile" style="display:inline-flex;align-items:center;gap:5px;padding:7px 12px;border-radius:9px;background:var(--accent);color:#fff;font-weight:700;font-size:12.5px;text-decoration:none">ติดตั้งโปรไฟล์ iOS (1 แตะ)</a>
      </div>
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
  <div class="seg-switch" role="tablist" aria-label="รูปแบบการดูย้อนหลัง">
    <button type="button" class="seg-btn active" id="btnModeTimeline" role="tab" aria-selected="true" onclick="setRecViewMode('timeline')">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
      <span>บันทึก 24 ชม. (รวมคลิป)</span>
    </button>
    <button type="button" class="seg-btn" id="btnModeList" role="tab" aria-selected="false" onclick="setRecViewMode('list')">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>
      <span>แจ้งเตือนตรวจพบคน</span>
    </button>
  </div>

  <!-- 24-Hour Unified Continuous Stream & Draggable Scrubber -->
  <div class="rec-card" id="panelTimeline">
    <div class="tl-controls">
      <select class="tl-select" id="tlDateSelect" aria-label="เลือกวันที่ดูย้อนหลัง" onchange="loadTimeline()"></select>
      <select class="tl-select" id="tlCamSelect" aria-label="เลือกกล้องดูย้อนหลัง" onchange="loadTimeline()"></select>
      <button type="button" class="icon-btn" onclick="loadTimeline(true)" aria-label="รีเฟรชไทม์ไลน์">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>
      </button>
    </div>

    <!-- Single Unified Continuous Video Player at TOP -->
    <div class="tl-stage" id="tlStage">
      <video id="tlVideo" playsinline webkit-playsinline preload="auto" poster="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 9'%3E%3Crect width='16' height='9' fill='%23020617'/%3E%3C/svg%3E"></video>
      <div class="tl-overlay-clock" id="tlOverlayClock">--:--:--</div>
      <button type="button" class="tl-center-play" id="tlCenterPlay" onclick="toggleTlPlayPause()" aria-label="กดเล่นวิดีโอย้อนหลัง">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="currentColor"><polygon points="7 4 21 12 7 20 7 4"/></svg>
      </button>
      <button type="button" class="tl-fs-exit" onclick="setTlFullscreen(false)">ออกเต็มจอ</button>
      <div class="tl-empty-stage" id="tlEmpty">
        <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
        <div id="tlEmptyText">กำลังโหลดไทม์ไลน์ 24 ชั่วโมง...</div>
        <button type="button" class="btn btn-primary" id="tlJumpNearestBtn" style="flex:0;display:none;padding:8px 16px;min-height:42px" onclick="jumpToNearestSegment()">ไปช่วงที่มีภาพใกล้สุด</button>
      </div>
    </div>

    <!-- Unified Continuous Video Controls -->
    <div class="tl-transport">
      <div class="tl-tr-left">
        <button type="button" class="tl-play-btn" id="tlPlayPauseBtn" onclick="toggleTlPlayPause()" aria-label="เล่นหรือหยุดชั่วคราว">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" id="tlPlayIcon"><polygon points="6 4 20 12 6 20 6 4"/></svg>
          <span id="tlPlayLabel">เล่น</span>
        </button>
        <button type="button" class="tl-mini-btn" onclick="skipSeconds(-15)">-15 วิ</button>
        <button type="button" class="tl-mini-btn" onclick="skipSeconds(15)">+15 วิ</button>
      </div>
      <div class="tl-tr-right">
        <button type="button" class="tl-mini-btn" id="tlSpeedBtn" onclick="cycleTlSpeed()">1x</button>
        <button type="button" class="tl-mini-btn" onclick="toggleTlFullscreen()" aria-label="เต็มจอ">เต็มจอ</button>
      </div>
    </div>

    <div class="tl-zoom-row">
      <div class="tl-legend">
        <span><i class="lg-box" style="background:#0EA5E9"></i>บันทึก 24 ชม.</span>
        <span><i class="lg-box" style="background:#EF4444"></i>พบคน</span>
      </div>
      <div class="tl-zoom-btns" role="group" aria-label="ขยายแถบเวลา">
        <button type="button" class="z-btn active" onclick="setTlZoom(1, this)">24 ชม.</button>
        <button type="button" class="z-btn" onclick="setTlZoom(4, this)">6 ชม.</button>
        <button type="button" class="z-btn" onclick="setTlZoom(12, this)">1 ชม.</button>
      </div>
    </div>

    <!-- Draggable Continuous 24-Hour Scrubber Bar (Empty zones dimmed & unclickable, guaranteed non-overlapping ticks) -->
    <div class="tl-scroller" id="tlScroller">
      <div class="tl-track" id="tlTrack">
        <div class="tl-ticks" id="tlTicks"></div>
        <div class="tl-bars" id="tlBars"></div>
        <div class="tl-playhead" id="tlPlayhead" style="left:0">
          <div class="tl-playhead-knob" id="tlPlayheadKnob" title="ลากเลื่อนเลือกช่วงเวลา">
            <div class="tl-scrub-tip" id="tlScrubTip">00:00:00</div>
          </div>
        </div>
      </div>
    </div>

    <div class="tl-hours-title">
      <span>ข้ามไปชั่วโมงที่มีบันทึก</span>
      <span id="tlRecordedSummary">กำลังโหลด...</span>
    </div>
    <div class="tl-hours-grid" id="tlHoursGrid"></div>
  </div>

  <!-- Person Detection Alerts (Separated Video vs Photo inside Alert Category) -->
  <div class="rec-card" id="panelRecList" style="display:none">
    <div class="rec-head">
      <div style="min-width:0">
        <div class="rec-title">แจ้งเตือนตรวจพบคน (แยกคลิปและภาพถ่าย)</div>
        <div class="rec-path" id="recPath">ระบุชื่อกล้อง วันที่ และช่วงเวลาที่ตรวจพบครบทุกรายการ</div>
      </div>
      <button type="button" class="icon-btn" onclick="loadRecs()" aria-label="อัปเดตรายการแจ้งเตือน">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>
        <span>อัปเดต</span>
      </button>
    </div>
    <div class="rec-filters">
      <select class="tl-select" id="recDateFilter" aria-label="กรองตามวันที่" onchange="renderRecs()"></select>
      <select class="tl-select" id="recCamFilter" aria-label="กรองตามกล้อง" onchange="renderRecs()"></select>
    </div>
    <div class="alert-subtabs" role="tablist" aria-label="แยกประเภทคลิปวิดีโอและภาพถ่ายแจ้งเตือนตรวจพบคน">
      <button type="button" class="alert-subtab active-red" id="tabAlertVid" onclick="setRecFilter('alert_video', this)">คลิปพบคน (<span id="cntAlertVid">0</span>)</button>
      <button type="button" class="alert-subtab" id="tabAlertPhoto" onclick="setRecFilter('alert_photo', this)">ภาพถ่ายพบคน (<span id="cntAlertPhoto">0</span>)</button>
      <button type="button" class="alert-subtab" id="tabContFiles" onclick="setRecFilter('continuous', this)">ไฟล์ 24 ชม. (<span id="cntContFiles">0</span>)</button>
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
    <button type="button" class="icon-btn" onclick="closeViewer()" aria-label="ปิดหน้าต่างแสดงผล" style="background:var(--card-elev);color:var(--ink);border-color:var(--line-strong)">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M18 6 6 18M6 6l12 12"/></svg>
      <span>ปิด</span>
    </button>
  </div>
  <div class="vbody" id="vBody">
    <button type="button" class="fs-exit-btn" onclick="setLiveFullscreen(false)" aria-label="ออกจากโหมดเต็มจอ">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/></svg>
      <span>ออกเต็มจอ</span>
    </button>
    <div class="v-loader" id="vLoader">
      <div class="spinner" aria-hidden="true"></div>
      <div id="vLoaderText">กำลังเปิดสัญญาณภาพสด...</div>
    </div>
    <div class="v-fs-hint" id="vFsHint">แตะภาพ 2 ครั้งเพื่อดูเต็มจอ</div>
  </div>
  <div class="ptz-dock" id="vPtzDock" aria-label="จอยสติ๊กบังคับหมุนกล้องและล็อกมุมกล้อง">
    <div class="ptz-hdr">
      <span class="ptz-label">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4"/></svg>
        <span>จอยสติ๊กคุมกล้อง</span>
      </span>
      <span class="ptz-status" id="ptzStatus">พร้อมควบคุม</span>
    </div>
    <div class="ptz-grid-wrap">
      <div class="joy-zone" id="joyZone" role="application" aria-label="จอยสติ๊กบังคับทิศทางกล้อง ขึ้น ลง ซ้าย ขวา">
        <div class="joy-ring" aria-hidden="true"></div>
        <span class="joy-arrow up" id="joyArrUp" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8"><polyline points="18 15 12 9 6 15"/></svg></span>
        <span class="joy-arrow down" id="joyArrDown" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8"><polyline points="6 9 12 15 18 9"/></svg></span>
        <span class="joy-arrow left" id="joyArrLeft" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8"><polyline points="15 18 9 12 15 6"/></svg></span>
        <span class="joy-arrow right" id="joyArrRight" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8"><polyline points="9 18 15 12 9 6"/></svg></span>
        <div class="joy-thumb" id="joyThumb">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" id="joyThumbIcon" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3"/></svg>
          <span id="joyThumbLabel">ลาก</span>
        </div>
      </div>
      <div class="ptz-side">
        <button type="button" class="ptz-btn ptz-wide btn-lock-off" id="ptzLockBtn" onclick="togglePtzAngleLock()" aria-label="ล็อกหรือปลดล็อกมุมกล้องตรงตำแหน่งนี้">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" id="ptzLockIcon" aria-hidden="true"><rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/></svg>
          <span id="ptzLockLabel">ล็อกมุมกล้องตรงนี้</span>
        </button>
        <button type="button" class="ptz-btn" id="ptzGotoLockBtn" onclick="sendPtzAction('goto_lock')" aria-label="หมุนกล้องกลับมุมที่ล็อกไว้">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/></svg>
          <span>กลับมุมล็อก</span>
        </button>
        <button type="button" class="ptz-btn" id="ptzSpeedBtn" onclick="cyclePtzSpeed()" aria-label="ปรับความเร็วหมุนกล้อง">ความเร็ว: ปกติ</button>
        <button type="button" class="ptz-btn" data-ptz-x="0" data-ptz-y="0" data-ptz-z="1" aria-label="ซูมเข้า">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/><line x1="11" y1="8" x2="11" y2="14"/><line x1="8" y1="11" x2="14" y2="11"/></svg>
          <span>ซูม+</span>
        </button>
        <button type="button" class="ptz-btn" data-ptz-x="0" data-ptz-y="0" data-ptz-z="-1" aria-label="ซูมออก">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/><line x1="8" y1="11" x2="14" y2="11"/></svg>
          <span>ซูม-</span>
        </button>
      </div>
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

function syncMetaThemeColor(mode) {
  const m = document.getElementById('metaThemeColor');
  if (m) m.setAttribute('content', mode === 'light' ? '#FFFFFF' : '#111827');
}

// Theme persistence (OLED Emerald Dark default, Security Sky Blue Light toggle synced with Android App)
(function initTheme() {
  try {
    const qp = new URLSearchParams(location.search).get('theme');
    if (qp === 'light' || qp === 'dark') {
      document.documentElement.setAttribute('data-theme', qp);
      syncMetaThemeColor(qp);
      localStorage.setItem('cctv_mobile_theme', qp);
      return;
    }
    const saved = localStorage.getItem('cctv_mobile_theme');
    if (saved === 'light' || saved === 'dark') {
      document.documentElement.setAttribute('data-theme', saved);
      syncMetaThemeColor(saved);
    }
  } catch (e) {}
})();

function setThemeFromApp(mode) {
  const next = (mode === 'light') ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  syncMetaThemeColor(next);
  try { localStorage.setItem('cctv_mobile_theme', next); } catch (e) {}
}

function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme') || 'dark';
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  syncMetaThemeColor(next);
  try { localStorage.setItem('cctv_mobile_theme', next); } catch (e) {}
  try { if (window.AndroidBridge && window.AndroidBridge.setTheme) window.AndroidBridge.setTheme(next); } catch (e) {}
  toast(next === 'dark' ? 'เปลี่ยนเป็นโหมดมืด (Dark Mode)' : 'เปลี่ยนเป็นโหมดสว่าง (Light Mode)');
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
function bridgeFullscreen(on) {
  try { if (window.AndroidBridge && window.AndroidBridge.setFullscreen) window.AndroidBridge.setFullscreen(!!on); } catch (e) {}
}
function bridgeSyncNav(tab) {
  try { if (window.AndroidBridge && window.AndroidBridge.syncBottomNav) window.AndroidBridge.syncBottomNav(tab); } catch (e) {}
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
let recViewMode = 'timeline';
let allRecFiles = [];
let recFilter = 'alert_video';

function showTab(name) {
  activeTab = name;
  ['Cams', 'Recs'].forEach(k => {
    const pg = document.getElementById('page' + k);
    const tb = document.getElementById('t' + k);
    if (pg) pg.style.display = (k === name ? 'block' : 'none');
    if (tb) tb.classList.toggle('active', k === name);
  });
  if (name === 'Recs') {
    if (recViewMode === 'timeline') loadTimeline();
    else loadRecs();
  } else {
    const tv = document.getElementById('tlVideo');
    if (tv && !tv.paused) { try { tv.pause(); } catch (e) {} }
  }
}

function setRecViewMode(mode) {
  recViewMode = mode;
  document.getElementById('panelTimeline').style.display = (mode === 'timeline' ? 'block' : 'none');
  document.getElementById('panelRecList').style.display = (mode === 'list' ? 'block' : 'none');
  document.getElementById('btnModeTimeline').classList.toggle('active', mode === 'timeline');
  document.getElementById('btnModeList').classList.toggle('active', mode === 'list');
  document.getElementById('btnModeTimeline').setAttribute('aria-selected', String(mode === 'timeline'));
  document.getElementById('btnModeList').setAttribute('aria-selected', String(mode === 'list'));
  if (mode === 'timeline') loadTimeline();
  else {
    const tv = document.getElementById('tlVideo');
    if (tv && !tv.paused) { try { tv.pause(); } catch (e) {} }
    loadRecs();
  }
}

function setRecFilter(cat, btn) {
  recFilter = cat;
  document.querySelectorAll('.alert-subtab').forEach(b => {
    b.classList.remove('active', 'active-red');
  });
  if (btn) {
    btn.classList.add(cat.startsWith('alert_') ? 'active-red' : 'active');
  }
  renderRecs();
}

// Resilient Live Stream Viewer with auto-reconnect, double-tap fullscreen & clean teardown
let liveSessionId = 0;
let liveRetryTimer = null;
let liveReadyPoll = null;
let currentLiveIdx = -1;
let currentLiveName = '';
let isLiveFs = false;
let lastTapViewer = 0;
const cardTapTimes = {};

function setLiveFullscreen(on) {
  isLiveFs = !!on;
  const v = document.getElementById('viewer');
  v.classList.toggle('fs', isLiveFs);
  if (!isLiveFs && typeof setTlFullscreen === 'function' && tlIsFs) {
    setTlFullscreen(false);
    return;
  }
  bridgeFullscreen(isLiveFs);
  if (!IS_IN_APP) {
    try {
      if (isLiveFs && v.requestFullscreen && !document.fullscreenElement) v.requestFullscreen().catch(() => {});
      else if (!isLiveFs && document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {});
    } catch (e) {}
  }
}

function toggleLiveFullscreen() {
  setLiveFullscreen(!isLiveFs);
}

function handleCardPreviewClick(idx, name, online) {
  if (!online) { toast('กล้องนี้กำลังออฟไลน์อยู่ครับ'); return; }
  const now = Date.now();
  const prev = cardTapTimes[idx] || 0;
  cardTapTimes[idx] = now;
  const startFs = (now - prev) < 360;
  openLive(idx, name, startFs);
}

function openTimelineForCam(idx) {
  const cSel = document.getElementById('tlCamSelect');
  if (cSel) cSel.value = String(idx);
  recViewMode = 'timeline';
  document.getElementById('panelTimeline').style.display = 'block';
  document.getElementById('panelRecList').style.display = 'none';
  document.getElementById('btnModeTimeline').classList.add('active');
  document.getElementById('btnModeList').classList.remove('active');
  showTab('Recs');
  bridgeSyncNav('recs');
  loadTimeline(false, idx);
}

function openLive(idx, name, startFullscreen) {
  liveSessionId++;
  const sid = liveSessionId;
  clearTimeout(liveRetryTimer);
  clearInterval(liveReadyPoll);
  currentLiveIdx = idx;
  currentLiveName = name;

  document.getElementById('vTitle').textContent = name;
  document.getElementById('vLivePill').classList.add('show');
  document.getElementById('vFsHint').style.display = '';
  document.getElementById('viewer').classList.add('open');
  setLiveFullscreen(!!startFullscreen);
  bridgeKeepScreen(true);
  bridgeViewerOpen(true);

  const vbody = document.getElementById('vBody');
  const loader = document.getElementById('vLoader');
  const loaderTxt = document.getElementById('vLoaderText');
  Array.from(vbody.children).forEach(ch => {
    if (ch.id === 'vLoader' || ch.id === 'vFsHint' || ch.classList.contains('fs-exit-btn')) return;
    ch.remove();
  });

  const img = document.createElement('img');
  img.alt = 'Live ' + name;
  img.style.background = `#000 url('/snapshot/${idx}?t=${Date.now()}') center/contain no-repeat`;
  img.addEventListener('click', () => {
    const now = Date.now();
    if (now - lastTapViewer < 350) {
      lastTapViewer = 0;
      toggleLiveFullscreen();
    } else {
      lastTapViewer = now;
    }
  });
  vbody.appendChild(img);

  let retries = 0;
  function hideLoaderIfReady() {
    if (sid !== liveSessionId) { clearInterval(liveReadyPoll); return; }
    if (img.naturalWidth > 0) {
      retries = 0;
      loader.classList.remove('show');
      img.style.background = '#000';
      clearInterval(liveReadyPoll);
    }
  }
  function startStream() {
    if (sid !== liveSessionId) return;
    clearInterval(liveReadyPoll);
    loaderTxt.textContent = retries === 0 ? 'กำลังเปิดสัญญาณภาพสด...' : `สัญญาณสะดุด กำลังเชื่อมต่อใหม่ (${retries}/5)...`;
    loader.classList.add('show');
    img.src = `/stream/${idx}?t=${Date.now()}`;
    // Android WebView MJPEG streams often don't fire img.onload until close — detect first frame via naturalWidth!
    liveReadyPoll = setInterval(hideLoaderIfReady, 120);
  }
  img.onload = () => {
    if (sid !== liveSessionId) return;
    retries = 0;
    loader.classList.remove('show');
    img.style.background = '#000';
    clearInterval(liveReadyPoll);
  };
  img.onerror = () => {
    if (sid !== liveSessionId) return;
    clearInterval(liveReadyPoll);
    if (retries < 5) {
      retries++;
      loaderTxt.textContent = `กำลังลองเชื่อมต่อใหม่อัตโนมัติ (${retries}/5)...`;
      loader.classList.add('show');
      liveRetryTimer = setTimeout(startStream, Math.min(4000, 900 * retries));
    } else {
      loaderTxt.textContent = 'ไม่สามารถรับสัญญาณภาพสดได้ กดปุ่ม "รีเฟรช" ด้านล่างเพื่อลองอีกครั้ง';
      loader.classList.add('show');
    }
  };
  startStream();

  document.getElementById('vFoot').innerHTML = `
    <div class="vfoot-btns">
      <button type="button" class="btn btn-secondary" onclick="togglePtzDock()" id="btnTogglePtz" title="เปิดหรือซ่อนจอยสติ๊ก">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4"/></svg>
        <span>จอยคุม</span>
      </button>
      <a class="btn btn-secondary" href="/snapshot/${idx}?t=${Date.now()}" download="snap_cam${idx + 1}.jpg" style="text-decoration:none">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>
        <span>เซฟภาพ</span>
      </a>
      <button type="button" class="btn btn-secondary" onclick="openLive(${idx}, '${name.replace(/'/g, '')}', false)">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>
        <span>รีเฟรช</span>
      </button>
      <button type="button" class="btn btn-primary" onclick="toggleLiveFullscreen()">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>
        <span>เต็มจอ</span>
      </button>
    </div>`;
  togglePtzDock(true);
  probePtzForCurrentCam();
}

let ptzSpeedVal = 0.55;
let ptzSpeedLabel = 'ปกติ';
let ptzDownAt = 0;
let ptzActiveBtn = null;
let ptzStopTimer = null;
let ptzLocked = false;

function setPtzStatusText(msg, isLocked) {
  const el = document.getElementById('ptzStatus');
  if (el) {
    el.textContent = msg;
    el.classList.toggle('locked', !!isLocked);
  }
}

function renderPtzLockUi(locked) {
  ptzLocked = !!locked;
  const zone = document.getElementById('joyZone');
  const btn = document.getElementById('ptzLockBtn');
  const lbl = document.getElementById('ptzLockLabel');
  const ic = document.getElementById('ptzLockIcon');
  const tLbl = document.getElementById('joyThumbLabel');
  if (zone) zone.classList.toggle('locked', ptzLocked);
  if (btn) {
    btn.classList.toggle('btn-lock-on', ptzLocked);
    btn.classList.toggle('btn-lock-off', !ptzLocked);
  }
  if (lbl) lbl.textContent = ptzLocked ? 'ปลดล็อกมุมกล้อง' : 'ล็อกมุมกล้องตรงนี้';
  if (ic) {
    ic.innerHTML = ptzLocked
      ? '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>'
      : '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/>';
  }
  if (tLbl) tLbl.textContent = ptzLocked ? 'ล็อกอยู่' : 'ลาก';
}

function togglePtzDock(forceState) {
  const dock = document.getElementById('vPtzDock');
  if (!dock) return;
  const open = (typeof forceState === 'boolean') ? forceState : !dock.classList.contains('open');
  dock.classList.toggle('open', open && currentLiveIdx >= 0);
}

function cyclePtzSpeed() {
  const modes = [
    { v: 0.3, lbl: 'ช้า' },
    { v: 0.55, lbl: 'ปกติ' },
    { v: 0.85, lbl: 'เร็ว' },
  ];
  const idx = modes.findIndex(m => m.lbl === ptzSpeedLabel);
  const next = modes[(idx + 1) % modes.length];
  ptzSpeedVal = next.v;
  ptzSpeedLabel = next.lbl;
  const b = document.getElementById('ptzSpeedBtn');
  if (b) b.textContent = 'ความเร็ว: ' + ptzSpeedLabel;
}

async function togglePtzAngleLock() {
  if (currentLiveIdx < 0) return;
  const act = ptzLocked ? 'unlock' : 'lock_here';
  await sendPtzAction(act);
}

async function probePtzForCurrentCam() {
  if (currentLiveIdx < 0) return;
  renderPtzLockUi(false);
  setPtzStatusText('กำลังเช็ก PTZ...', false);
  try {
    const r = await fetch('/api/ptz/' + currentLiveIdx, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'probe' }),
    });
    const d = await r.json();
    renderPtzLockUi(!!d.locked);
    if (d.locked) {
      setPtzStatusText('ล็อกมุมกล้องไว้แล้ว', true);
    } else if (d.ok) {
      setPtzStatusText('จอยสติ๊ก PTZ พร้อมใช้งาน', false);
    } else {
      setPtzStatusText(d.message || 'กล้องอาจไม่รองรับ PTZ', false);
    }
  } catch (e) {
    setPtzStatusText('พร้อมส่งคำสั่ง PTZ', false);
  }
}

async function sendPtzAction(action, x, y, z) {
  if (currentLiveIdx < 0) return;
  try {
    const r = await fetch('/api/ptz/' + currentLiveIdx, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: action, x: x || 0, y: y || 0, z: z || 0 }),
    });
    const d = await r.json();
    if (typeof d.locked === 'boolean') renderPtzLockUi(d.locked);
    if (d.ok) {
      if (action === 'lock_here') {
        setPtzStatusText('ล็อกมุมกล้องตรงจุดนี้แล้ว', true);
        toast(d.message || 'ล็อกมุมกล้องให้จับภาพตำแหน่งนี้เรียบร้อยแล้ว');
      } else if (action === 'unlock') {
        setPtzStatusText('ปลดล็อกแล้ว — ลากจอยเพื่อหมุนได้', false);
        toast('ปลดล็อกมุมกล้องแล้ว');
      } else if (action === 'goto_lock' || action === 'home') {
        setPtzStatusText(d.locked ? 'กลับมามุมที่ล็อกไว้แล้ว' : 'กลับจุดมุมล็อกแล้ว', !!d.locked);
        toast(d.message || 'หมุนกล้องกลับตำแหน่งที่ล็อกไว้แล้ว');
      } else if (action === 'move') {
        setPtzStatusText('กำลังหมุนกล้อง...', false);
      } else {
        setPtzStatusText(ptzLocked ? 'ล็อกมุมกล้องไว้แล้ว' : 'จอยสติ๊ก PTZ พร้อมใช้งาน', ptzLocked);
      }
    } else if (d.message) {
      setPtzStatusText(d.message, !!d.locked);
      if (action !== 'stop') toast(d.message);
    }
  } catch (e) {
    setPtzStatusText('ส่งคำสั่งไม่สำเร็จ', ptzLocked);
  }
}

// Smooth 360° Virtual Analog Joystick + Zoom Hold Controls
(function bindPtzControls() {
  const zone = document.getElementById('joyZone');
  const thumb = document.getElementById('joyThumb');
  const tLbl = document.getElementById('joyThumbLabel');
  const arrUp = document.getElementById('joyArrUp');
  const arrDown = document.getElementById('joyArrDown');
  const arrLeft = document.getElementById('joyArrLeft');
  const arrRight = document.getElementById('joyArrRight');
  const maxR = 40;
  let joyDragging = false;
  let joyLastSendMs = 0;
  let joyLastX = 0;
  let joyLastY = 0;

  function litArrows(nx, ny) {
    if (arrUp) arrUp.classList.toggle('lit', ny > 0.25);
    if (arrDown) arrDown.classList.toggle('lit', ny < -0.25);
    if (arrLeft) arrLeft.classList.toggle('lit', nx < -0.25);
    if (arrRight) arrRight.classList.toggle('lit', nx > 0.25);
  }

  function dirText(nx, ny) {
    if (Math.hypot(nx, ny) < 0.2) return 'ลาก';
    if (Math.abs(nx) > Math.abs(ny) * 1.4) return nx > 0 ? 'ขวา' : 'ซ้าย';
    if (Math.abs(ny) > Math.abs(nx) * 1.4) return ny > 0 ? 'ขึ้น' : 'ลง';
    return (ny > 0 ? 'ขึ้น' : 'ลง') + (nx > 0 ? 'ขวา' : 'ซ้าย');
  }

  function updateJoystick(clientX, clientY, forceSend) {
    const rect = zone.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    let dx = clientX - cx;
    let dy = clientY - cy;
    const dist = Math.hypot(dx, dy);
    if (dist > maxR) {
      dx = (dx / dist) * maxR;
      dy = (dy / dist) * maxR;
    }
    thumb.style.transform = `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px)`;
    const nx = dx / maxR;
    const ny = -dy / maxR; // screen up is negative dy -> ONVIF tilt up is positive y
    litArrows(nx, ny);
    if (tLbl) tLbl.textContent = dirText(nx, ny);

    const mag = Math.hypot(nx, ny);
    if (mag < 0.2) return;
    const vx = Number((nx * ptzSpeedVal).toFixed(2));
    const vy = Number((ny * ptzSpeedVal).toFixed(2));
    const now = Date.now();
    if (forceSend || (now - joyLastSendMs > 180 && (Math.abs(vx - joyLastX) > 0.14 || Math.abs(vy - joyLastY) > 0.14))) {
      joyLastSendMs = now;
      joyLastX = vx;
      joyLastY = vy;
      sendPtzAction('move', vx, vy, 0);
    }
  }

  function stopJoystick() {
    if (!joyDragging) return;
    joyDragging = false;
    zone.classList.remove('active');
    thumb.style.transform = 'translate(0px, 0px)';
    litArrows(0, 0);
    if (tLbl) tLbl.textContent = ptzLocked ? 'ล็อกอยู่' : 'ลาก';
    const heldMs = Date.now() - ptzDownAt;
    clearTimeout(ptzStopTimer);
    if (heldMs < 240) {
      ptzStopTimer = setTimeout(() => sendPtzAction('stop'), 240 - heldMs);
    } else {
      sendPtzAction('stop');
    }
  }

  if (zone && thumb) {
    zone.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      if (ptzLocked) {
        toast('ล็อกมุมกล้องไว้อยู่ — แตะปุ่ม "ปลดล็อกมุมกล้อง" ก่อนหมุนค่ะ');
        return;
      }
      clearTimeout(ptzStopTimer);
      joyDragging = true;
      ptzDownAt = Date.now();
      joyLastX = 0; joyLastY = 0; joyLastSendMs = 0;
      zone.classList.add('active');
      try { zone.setPointerCapture(e.pointerId); } catch (_) {}
      try { if (navigator.vibrate) navigator.vibrate(15); } catch (_) {}
      updateJoystick(e.clientX, e.clientY, true);
    });
    zone.addEventListener('pointermove', (e) => {
      if (!joyDragging) return;
      e.preventDefault();
      updateJoystick(e.clientX, e.clientY, false);
    });
    zone.addEventListener('pointerup', stopJoystick);
    zone.addEventListener('pointercancel', stopJoystick);
    zone.addEventListener('contextmenu', (e) => e.preventDefault());
  }

  // Zoom hold buttons
  const btns = document.querySelectorAll('.ptz-btn[data-ptz-x]');
  function releaseZoom() {
    if (!ptzActiveBtn) return;
    ptzActiveBtn.classList.remove('pressed');
    ptzActiveBtn = null;
    const heldMs = Date.now() - ptzDownAt;
    clearTimeout(ptzStopTimer);
    if (heldMs < 240) {
      ptzStopTimer = setTimeout(() => sendPtzAction('stop'), 240 - heldMs);
    } else {
      sendPtzAction('stop');
    }
  }
  btns.forEach(btn => {
    btn.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      if (ptzLocked) {
        toast('ล็อกมุมกล้องไว้อยู่ — แตะปุ่ม "ปลดล็อกมุมกล้อง" ก่อนซูมค่ะ');
        return;
      }
      clearTimeout(ptzStopTimer);
      ptzActiveBtn = btn;
      ptzDownAt = Date.now();
      btn.classList.add('pressed');
      try { if (navigator.vibrate) navigator.vibrate(15); } catch (_) {}
      const dx = Number(btn.dataset.ptzX || 0) * ptzSpeedVal;
      const dy = Number(btn.dataset.ptzY || 0) * ptzSpeedVal;
      const dz = Number(btn.dataset.ptzZ || 0) * ptzSpeedVal;
      sendPtzAction('move', dx, dy, dz);
    });
    btn.addEventListener('pointerup', releaseZoom);
    btn.addEventListener('pointercancel', releaseZoom);
    btn.addEventListener('pointerleave', releaseZoom);
    btn.addEventListener('contextmenu', (e) => e.preventDefault());
  });
})();

function openMedia(url, name, isVid) {
  liveSessionId++;
  clearTimeout(liveRetryTimer);
  currentLiveIdx = -1;
  togglePtzDock(false);
  document.getElementById('vTitle').textContent = name;
  document.getElementById('vLivePill').classList.remove('show');
  document.getElementById('vFsHint').style.display = 'none';
  document.getElementById('vLoader').classList.remove('show');
  document.getElementById('viewer').classList.add('open');
  setLiveFullscreen(false);
  bridgeKeepScreen(isVid);
  bridgeViewerOpen(true);

  const vbody = document.getElementById('vBody');
  Array.from(vbody.children).forEach(ch => {
    if (ch.id === 'vLoader' || ch.id === 'vFsHint' || ch.classList.contains('fs-exit-btn')) return;
    ch.remove();
  });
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
  clearInterval(liveReadyPoll);
  if (currentLiveIdx >= 0) {
    try { sendPtzAction('stop'); } catch (e) {}
  }
  currentLiveIdx = -1;
  togglePtzDock(false);
  setLiveFullscreen(false);
  document.getElementById('viewer').classList.remove('open');
  document.getElementById('vLoader').classList.remove('show');
  const vbody = document.getElementById('vBody');
  Array.from(vbody.children).forEach(ch => {
    if (ch.id === 'vLoader' || ch.id === 'vFsHint' || ch.classList.contains('fs-exit-btn')) return;
    if (ch.tagName === 'IMG') ch.src = '';
    if (ch.tagName === 'VIDEO') { try { ch.pause(); ch.removeAttribute('src'); ch.load(); } catch (e) {} }
    ch.remove();
  });
  bridgeKeepScreen(false);
  bridgeViewerOpen(false);
}

let cachedTelegramUrl = '';
function openTelegramApp() {
  const url = cachedTelegramUrl || 'https://t.me/';
  try {
    if (window.AndroidBridge && window.AndroidBridge.openTelegram) {
      window.AndroidBridge.openTelegram(cachedTelegramUrl || '');
      return;
    }
    if (window.AndroidBridge && window.AndroidBridge.openExternalUrl) {
      window.AndroidBridge.openExternalUrl(url);
      return;
    }
  } catch (e) {}
  window.open(url, '_blank', 'noopener');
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
    if (d.telegram_url) cachedTelegramUrl = d.telegram_url;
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
        <button type="button" class="mini-theme-btn" onclick="openTelegramApp()" aria-label="เปิดแอป Telegram ดูแชตแจ้งเตือน" title="เปิด Telegram" style="width:auto;padding:0 10px;gap:5px;color:var(--accent);border-color:var(--line-strong)">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>
          <span style="font-size:12px;font-weight:700">Telegram</span>
        </button>
        ${IS_IN_APP ? `<button type="button" class="mini-theme-btn" onclick="toggleTheme()" aria-label="สลับธีมมืดสว่าง"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2"/></svg></button>` : ''}
      </div>`;

    const svgPlay = `<svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>`;
    const svgHist = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>`;
    const svgOff = `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m2 2 20 20"/><path d="M16 16v1a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2"/><path d="m23 7-7 5 7 5V7Z"/></svg>`;

    const activeCards = [];
    const emptyCards = [];
    d.cameras.forEach((c, i) => {
      const safeName = (c.name || ('กล้อง ' + (i + 1))).replace(/'/g, '');
      if (!c.ip) {
        emptyCards.push(`<div class="empty-card">
          <div>
            <div style="font-weight:700;font-size:14px">${safeName}</div>
            <div style="font-size:12px;color:var(--sub)">รอเสียบสาย LAN เพิ่มกล้อง</div>
          </div>
          <span class="empty-pill">ว่าง</span>
        </div>`);
        return;
      }
      const preview = c.online
        ? `<img src="/snapshot/${i}?t=${tq}" onerror="this.style.display='none'" alt="${safeName}">
           <span class="cam-badge b-live"><span class="dot"></span> ออนไลน์</span>
           <div class="play-fab" aria-hidden="true">${svgPlay}</div>`
        : `<div class="placeholder">${svgOff}<span>ไม่พบสัญญาณจากกล้อง (${c.ip})<br>เช็กปลั๊กไฟหรือสาย LAN</span></div>
           <span class="cam-badge b-off"><span class="dot"></span> ออฟไลน์</span>`;
      activeCards.push(`<article class="cam-card">
        <div class="cam-preview" role="button" tabindex="0" onclick="handleCardPreviewClick(${i},'${safeName}',${c.online})" aria-label="เปิดดูภาพสดและจอยคุม ${safeName}">${preview}</div>
        <div class="cam-body">
          <div class="cam-head">
            <div class="cam-name">${safeName}</div>
            <div class="cam-ip">${c.ip}</div>
          </div>
          <div class="actions">
            <button type="button" class="btn btn-primary" ${c.online ? '' : 'disabled'} onclick="openLive(${i},'${safeName}',false)">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4"/></svg>
              <span>ดูภาพสด • จอยคุม</span>
            </button>
            <button type="button" class="btn btn-secondary" onclick="openTimelineForCam(${i})">
              ${svgHist}
              <span>ย้อนหลัง 24 ชม.</span>
            </button>
          </div>
        </div>
      </article>`);
    });
    const emptyBlock = emptyCards.length
      ? `<details class="empty-group"><summary><span>ช่องกล้องว่าง (${emptyCards.length} ช่องสำหรับต่อสาย LAN เพิ่ม)</span><span>แตะดู</span></summary><div class="empty-group-list">${emptyCards.join('')}</div></details>`
      : '';
    document.getElementById('camList').innerHTML = activeCards.join('') + emptyBlock;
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
    allRecFiles = d.files || [];

    const dSel = document.getElementById('recDateFilter');
    const cSel = document.getElementById('recCamFilter');
    const prevD = dSel ? dSel.value : '';
    const prevC = cSel ? cSel.value : '';
    if (dSel) {
      const dates = d.dates || [];
      dSel.innerHTML = '<option value="">ทุกวันที่</option>' +
        dates.map(dt => `<option value="${dt.iso}" ${dt.iso === prevD ? 'selected' : ''}>วันที่ ${dt.th}</option>`).join('');
    }
    if (cSel) {
      const cams = d.cameras || [];
      cSel.innerHTML = '<option value="">ทุกกล้อง</option>' +
        cams.map(c => `<option value="${c.idx}" ${String(c.idx) === prevC ? 'selected' : ''}>${c.name}</option>`).join('');
    }
    renderRecs();
  } catch (e) {
    document.getElementById('recList').innerHTML = '<div style="grid-column:1/-1;color:var(--sub);padding:16px 0">โหลดรายการไม่สำเร็จ แตะปุ่มอัปเดตอีกครั้งครับ</div>';
  }
}

function renderRecs() {
  const fDate = (document.getElementById('recDateFilter')?.value || '').trim();
  const fCam = (document.getElementById('recCamFilter')?.value || '').trim();
  const scoped = allRecFiles.filter(f => {
    if (fDate && f.date_iso !== fDate) return false;
    if (fCam !== '' && String(f.cam) !== fCam) return false;
    return true;
  });

  const cVid = scoped.filter(f => f.category === 'alert' && f.is_video).length;
  const cImg = scoped.filter(f => f.category === 'alert' && !f.is_video).length;
  const cCont = scoped.filter(f => f.category === 'continuous').length;
  const elV = document.getElementById('cntAlertVid');
  const elI = document.getElementById('cntAlertPhoto');
  const elC = document.getElementById('cntContFiles');
  if (elV) elV.textContent = String(cVid);
  if (elI) elI.textContent = String(cImg);
  if (elC) elC.textContent = String(cCont);

  const list = scoped.filter(f => {
    if (recFilter === 'alert_video') return f.category === 'alert' && f.is_video;
    if (recFilter === 'alert_photo') return f.category === 'alert' && !f.is_video;
    if (recFilter === 'continuous') return f.category === 'continuous';
    return true;
  });

  const el = document.getElementById('recList');
  if (!list.length) {
    const emptyTxt = recFilter === 'alert_video'
      ? 'ยังไม่มีคลิปวิดีโอแจ้งเตือนตรวจพบคนในช่วงที่เลือก'
      : (recFilter === 'alert_photo' ? 'ยังไม่มีภาพถ่ายแจ้งเตือนตรวจพบคนในช่วงที่เลือก' : 'ยังไม่มีไฟล์บันทึก 24 ชม. ในช่วงที่เลือก');
    el.innerHTML = `<div style="grid-column:1/-1;color:var(--sub);padding:20px 6px;text-align:center">${emptyTxt}</div>`;
    return;
  }
  const svgVid = `<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>`;
  el.innerHTML = list.map(f => {
    const badgeCls = f.category === 'alert' ? 'alert' : (f.category === 'continuous' ? 'cont' : '');
    const badgeTxt = f.category === 'alert'
      ? (f.is_video ? 'คลิปพบคน' : 'ภาพถ่ายพบคน')
      : 'บันทึก 24 ชม.';
    const safeTitle = `${f.cam_name || 'กล้อง'} • ${f.date_th || ''} ${f.time_range || ''}`.replace(/'/g, '');
    const sizeTxt = f.size_kb >= 1024 ? ((f.size_kb / 1024).toFixed(1) + ' MB') : (f.size_kb + ' KB');
    return `<div class="rec-tile" role="button" tabindex="0" onclick="openMedia('${f.url}','${safeTitle}',${f.is_video})">
      <div class="rec-thumb">
        ${f.is_video ? svgVid : `<img src="${f.url}" loading="lazy" alt="${safeTitle}">`}
        <span class="rec-type ${badgeCls}">${badgeTxt}</span>
      </div>
      <div class="rec-meta">
        <span class="rec-meta-cam">${f.cam_name || ('กล้อง ' + ((f.cam || 0) + 1))}</span>
        <div class="rec-meta-time">${f.time_range || f.date}</div>
        <div class="rec-meta-date">วันที่ ${f.date_th || ''} • ${sizeTxt}</div>
      </div>
    </div>`;
  }).join('');
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden && currentLiveIdx >= 0) closeViewer();
});

// --- Unified Continuous 24-Hour Timeline Player & Draggable Scrubber ---
let tlData = null;
let tlVideos = [];
let tlCurrentIdx = -1;
let tlCurrentSec = 0;
let tlZoom = 1;
let tlPendingOffset = null;
let tlSpeed = 1;
let tlIsFs = false;
let tlScrubbing = false;
let tlLastVideoTap = 0;

function fmtSec(s) {
  s = Math.max(0, Math.min(86399, Math.floor(s)));
  const hh = String(Math.floor(s / 3600)).padStart(2, '0');
  const mm = String(Math.floor((s % 3600) / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${hh}:${mm}:${ss}`;
}

function setTlZoom(z, btn) {
  tlZoom = z;
  document.querySelectorAll('.tl-zoom-btns .z-btn').forEach(b => b.classList.toggle('active', b === btn));
  renderTimelineTrack(true);
}

function updateTlPlayBtn(playing) {
  const lbl = document.getElementById('tlPlayLabel');
  const ic = document.getElementById('tlPlayIcon');
  const cp = document.getElementById('tlCenterPlay');
  if (cp) cp.classList.toggle('show', !playing && tlVideos.length > 0 && tlCurrentIdx >= 0);
  if (!lbl || !ic) return;
  if (playing) {
    lbl.textContent = 'หยุด';
    ic.innerHTML = '<rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/>';
  } else {
    lbl.textContent = 'เล่น';
    ic.innerHTML = '<polygon points="6 4 20 12 6 20 6 4"/>';
  }
}

function toggleTlPlayPause() {
  const v = document.getElementById('tlVideo');
  if (tlCurrentIdx < 0 && tlVideos.length) {
    jumpToNearestSegment();
    return;
  }
  if (!v.src) return;
  if (v.paused) v.play().catch(() => {});
  else v.pause();
}

function cycleTlSpeed() {
  const speeds = [1, 2, 4];
  tlSpeed = speeds[(speeds.indexOf(tlSpeed) + 1) % speeds.length];
  const v = document.getElementById('tlVideo');
  if (v) v.playbackRate = tlSpeed;
  const btn = document.getElementById('tlSpeedBtn');
  if (btn) btn.textContent = tlSpeed + 'x';
  toast('ความเร็วเล่นย้อนหลัง ' + tlSpeed + 'x');
}

function setTlFullscreen(on) {
  tlIsFs = !!on;
  const st = document.getElementById('tlStage');
  if (st) st.classList.toggle('fs', tlIsFs);
  bridgeFullscreen(tlIsFs);
}

function toggleTlFullscreen() {
  setTlFullscreen(!tlIsFs);
}

async function loadTimeline(keepTime, forceCamIdx) {
  const dSel = document.getElementById('tlDateSelect');
  const cSel = document.getElementById('tlCamSelect');
  const qDate = dSel.value || '';
  const qCam = (forceCamIdx !== undefined && forceCamIdx !== null) ? String(forceCamIdx) : (cSel.value !== '' ? cSel.value : '');
  const qs = new URLSearchParams();
  if (qDate) qs.set('date', qDate);
  if (qCam !== '') qs.set('cam', qCam);
  try {
    const r = await fetch('/api/timeline' + (qs.toString() ? ('?' + qs.toString()) : ''));
    const d = await r.json();
    tlData = d;

    const dates = d.dates || [];
    dSel.innerHTML = dates.length
      ? dates.map(dt => `<option value="${dt}" ${dt === d.date ? 'selected' : ''}>วันที่ ${dt}</option>`).join('')
      : '<option value="">ยังไม่มีไฟล์บันทึก</option>';

    const cams = d.cameras || [];
    cSel.innerHTML = cams.map(c => `<option value="${c.idx}" ${String(c.idx) === String(d.cam) ? 'selected' : ''}>${c.name}</option>`).join('');

    tlVideos = (d.segments || []).filter(s => s.is_video).sort((a, b) => a.start_sec - b.start_sec);
    renderTimelineTrack(false);
    renderHourMatrix();

    if (!tlVideos.length) {
      showTimelineEmpty('ยังไม่มีคลิปวิดีโอที่บันทึกไว้ในวันนี้ (เปิดติ๊ก "บันทึกวิดีโอต่อเนื่องตลอดเวลา" บนคอม)', false);
      return;
    }
    if (keepTime && tlCurrentSec > 0 && findSegmentAt(tlCurrentSec) >= 0) {
      seekTimelineToSec(tlCurrentSec, false);
    } else {
      const lastSeg = tlVideos[tlVideos.length - 1];
      playTimelineSegment(tlVideos.length - 1, 0, false);
      scrollPlayheadIntoView(lastSeg.start_sec);
    }
  } catch (e) {
    showTimelineEmpty('โหลดข้อมูลไทม์ไลน์ไม่สำเร็จ แตะปุ่มรีเฟรชด้านบนเพื่อลองใหม่ครับ', false);
  }
}

function renderTimelineTrack(centerOnPlayhead) {
  const scroller = document.getElementById('tlScroller');
  const track = document.getElementById('tlTrack');
  const ticksEl = document.getElementById('tlTicks');
  const barsEl = document.getElementById('tlBars');
  const baseW = Math.max(scroller.clientWidth || 340, 340);

  // Guaranteed >= 64px per labeled tick so timestamps NEVER overlap on any screen size
  const majorStepMin = tlZoom >= 12 ? 10 : (tlZoom >= 4 ? 30 : 120);
  const minorStepMin = tlZoom >= 12 ? 5 : (tlZoom >= 4 ? 15 : 60);
  const numMajor = Math.floor(1440 / majorStepMin);
  const trackW = Math.max(baseW, numMajor * 68);
  track.style.width = trackW + 'px';

  let tHtml = '';
  for (let m = 0; m < 1440; m += minorStepMin) {
    const pct = (m / 1440) * 100;
    if (m % majorStepMin === 0) {
      const hh = String(Math.floor(m / 60)).padStart(2, '0');
      const mm = String(m % 60).padStart(2, '0');
      tHtml += `<div class="tl-tick" style="left:${pct.toFixed(4)}%">${hh}:${mm}</div>`;
    } else {
      tHtml += `<div class="tl-tick-minor" style="left:${pct.toFixed(4)}%"></div>`;
    }
  }
  ticksEl.innerHTML = tHtml;

  let bHtml = '';
  tlVideos.forEach((s, i) => {
    const leftPct = (s.start_sec / 86400) * 100;
    const widthPct = Math.max(0.25, ((Math.max(s.end_sec, s.start_sec + 20) - s.start_sec) / 86400) * 100);
    const cls = s.category === 'alert' ? 'tl-bar-alert' : 'tl-bar-cont';
    bHtml += `<div class="${cls}" data-seg="${i}" style="left:${leftPct.toFixed(4)}%;width:${widthPct.toFixed(4)}%"></div>`;
  });
  barsEl.innerHTML = bHtml;
  updatePlayheadPos(tlCurrentSec);
  if (centerOnPlayhead) scrollPlayheadIntoView(tlCurrentSec);
}

function renderHourMatrix() {
  const box = document.getElementById('tlHoursGrid');
  const sum = document.getElementById('tlRecordedSummary');
  if (!box) return;
  const activeHour = Math.floor(tlCurrentSec / 3600);
  let recordedHours = 0;
  let html = '';
  for (let h = 0; h < 24; h++) {
    const hStart = h * 3600;
    const hEnd = hStart + 3599;
    let firstSeg = -1;
    let hasAlert = false;
    let hasCont = false;
    for (let i = 0; i < tlVideos.length; i++) {
      const s = tlVideos[i];
      if (s.end_sec >= hStart && s.start_sec <= hEnd) {
        if (firstSeg < 0) firstSeg = i;
        if (s.category === 'alert') hasAlert = true;
        else hasCont = true;
      }
    }
    if (firstSeg >= 0) {
      recordedHours++;
      const hh = String(h).padStart(2, '0');
      const tag = hasAlert && !hasCont ? ' พบคน' : '';
      const cls = (hasAlert ? 'has-alert ' : '') + (h === activeHour && tlCurrentIdx >= 0 ? 'active' : '');
      html += `<button type="button" class="tl-hr-btn ${cls}" onclick="jumpToHour(${h})">${hh}:00${tag}</button>`;
    }
  }
  box.innerHTML = html || '<span style="font-size:12px;color:var(--sub)">ยังไม่มีช่วงเวลาที่บันทึกในวันนี้</span>';
  if (sum) sum.textContent = recordedHours > 0 ? `มีบันทึก ${recordedHours} ชม.` : 'ยังไม่มีบันทึก';
}

function jumpToHour(h) {
  const hStart = h * 3600;
  const hEnd = hStart + 3599;
  for (let i = 0; i < tlVideos.length; i++) {
    const s = tlVideos[i];
    if (s.end_sec >= hStart && s.start_sec <= hEnd) {
      const targetSec = Math.max(hStart, s.start_sec);
      playTimelineSegment(i, Math.max(0, targetSec - s.start_sec), true);
      scrollPlayheadIntoView(targetSec);
      return;
    }
  }
}

function updatePlayheadPos(sec) {
  tlCurrentSec = Math.max(0, Math.min(86399, sec));
  const ph = document.getElementById('tlPlayhead');
  if (ph) ph.style.left = ((tlCurrentSec / 86400) * 100).toFixed(4) + '%';
  const txt = fmtSec(tlCurrentSec);
  const c1 = document.getElementById('tlClock');
  const c2 = document.getElementById('tlOverlayClock');
  const inp = document.getElementById('tlTimeInput');
  if (c1) c1.textContent = txt;
  if (c2) c2.textContent = txt;
  if (inp && document.activeElement !== inp) inp.value = txt;
}

function scrollPlayheadIntoView(sec) {
  const scroller = document.getElementById('tlScroller');
  const track = document.getElementById('tlTrack');
  const x = (sec / 86400) * track.offsetWidth;
  scroller.scrollLeft = Math.max(0, x - scroller.clientWidth / 2);
}

function showTimelineEmpty(msg, showNearest) {
  const v = document.getElementById('tlVideo');
  try { v.pause(); v.removeAttribute('src'); v.load(); } catch (e) {}
  v.classList.remove('ready');
  updateTlPlayBtn(false);
  document.getElementById('tlEmpty').style.display = 'flex';
  document.getElementById('tlEmptyText').textContent = msg;
  document.getElementById('tlJumpNearestBtn').style.display = showNearest ? 'inline-flex' : 'none';
  const dlBtn = document.getElementById('tlDownloadBtn');
  if (dlBtn) dlBtn.style.display = 'none';
}

function findSegmentAt(sec) {
  let match = -1;
  for (let i = 0; i < tlVideos.length; i++) {
    const s = tlVideos[i];
    if (sec >= s.start_sec && sec <= s.end_sec) {
      if (s.category === 'continuous') return i;
      match = i;
    }
  }
  return match;
}

function findNearestSegment(sec) {
  if (!tlVideos.length) return -1;
  let bestIdx = 0;
  let bestDist = Infinity;
  for (let i = 0; i < tlVideos.length; i++) {
    const s = tlVideos[i];
    const dist = sec < s.start_sec ? (s.start_sec - sec) : (sec > s.end_sec ? (sec - s.end_sec) : 0);
    if (dist < bestDist) { bestDist = dist; bestIdx = i; }
  }
  return bestIdx;
}

function seekTimelineToSec(targetSec, autoPlay) {
  const idx = findSegmentAt(targetSec);
  if (idx < 0) {
    // Dimmed empty period: cannot select/click — keep current video intact and notify gently
    toast(`ช่วงเวลา ${fmtSec(targetSec)} ไม่มีไฟล์บันทึก (เลือกได้เฉพาะช่วงที่มีแถบสี)`);
    if (tlCurrentIdx >= 0 && tlCurrentIdx < tlVideos.length) {
      const v = document.getElementById('tlVideo');
      updatePlayheadPos(tlVideos[tlCurrentIdx].start_sec + (v.currentTime || 0));
    }
    return false;
  }
  const seg = tlVideos[idx];
  const offset = Math.max(0, targetSec - seg.start_sec);
  playTimelineSegment(idx, offset, autoPlay);
  return true;
}

function playTimelineSegment(idx, offsetSec, autoPlay) {
  if (idx < 0 || idx >= tlVideos.length) return;
  const seg = tlVideos[idx];
  const v = document.getElementById('tlVideo');
  const sameFile = (tlCurrentIdx === idx && v.dataset.url === seg.url);
  tlCurrentIdx = idx;

  document.getElementById('tlEmpty').style.display = 'none';
  v.classList.add('ready');
  const segLbl = document.getElementById('tlSegLabel');
  if (segLbl) {
    const catTxt = seg.category === 'alert' ? 'เหตุการณ์พบคน' : 'สตรีมย้อนหลัง 24 ชม.';
    segLbl.textContent = `${catTxt} • เล่นต่อเนื่องอัตโนมัติ`;
  }
  const dlBtn = document.getElementById('tlDownloadBtn');
  if (dlBtn) {
    dlBtn.href = seg.url;
    dlBtn.setAttribute('download', seg.name);
    dlBtn.style.display = 'inline-flex';
  }
  updatePlayheadPos(seg.start_sec + offsetSec);
  renderHourMatrix();

  if (sameFile && v.readyState >= 1) {
    const dur = isFinite(v.duration) && v.duration > 0 ? v.duration : Math.max(1, seg.end_sec - seg.start_sec);
    v.currentTime = Math.min(Math.max(0, offsetSec), Math.max(0, dur - 0.3));
    v.playbackRate = tlSpeed;
    if (autoPlay) v.play().catch(() => {});
  } else {
    tlPendingOffset = { offset: offsetSec, play: !!autoPlay };
    v.dataset.url = seg.url;
    v.src = seg.url + (offsetSec > 0 ? `#t=${offsetSec.toFixed(1)}` : '#t=0.5');
    v.load();
    updateTlPlayBtn(false);
  }
}

function jumpToNearestSegment() {
  const bestIdx = findNearestSegment(tlCurrentSec);
  if (bestIdx < 0) return;
  playTimelineSegment(bestIdx, 0, true);
  scrollPlayheadIntoView(tlVideos[bestIdx].start_sec);
}

function jumpToInputTime() {
  const val = (document.getElementById('tlTimeInput').value || '').trim();
  if (!val) return;
  const parts = val.split(':').map(Number);
  const sec = (parts[0] || 0) * 3600 + (parts[1] || 0) * 60 + (parts[2] || 0);
  if (seekTimelineToSec(sec, true)) {
    scrollPlayheadIntoView(sec);
  }
}

function skipSeconds(delta) {
  if (!tlVideos.length) return;
  if (tlCurrentIdx < 0) {
    jumpToNearestSegment();
    return;
  }
  const target = Math.max(0, Math.min(86399, tlCurrentSec + delta));
  if (findSegmentAt(target) >= 0) {
    seekTimelineToSec(target, true);
    return;
  }
  // Automatically cross gap into next/prev recorded segment seamlessly
  if (delta > 0 && tlCurrentIdx + 1 < tlVideos.length) {
    playTimelineSegment(tlCurrentIdx + 1, 0, true);
    scrollPlayheadIntoView(tlVideos[tlCurrentIdx].start_sec);
  } else if (delta < 0 && tlCurrentIdx > 0) {
    const prev = tlVideos[tlCurrentIdx - 1];
    const off = Math.max(0, (prev.end_sec - prev.start_sec) - Math.abs(delta));
    playTimelineSegment(tlCurrentIdx - 1, off, true);
    scrollPlayheadIntoView(prev.start_sec + off);
  } else {
    toast(delta > 0 ? 'ถึงจุดสิ้นสุดคลิปของวันนี้แล้ว' : 'ถึงจุดเริ่มต้นคลิปของวันนี้แล้ว');
  }
}

// Wire up Continuous Video Events, Double-Tap Fullscreen & Draggable Scrubber
(function bindTimelineEvents() {
  const v = document.getElementById('tlVideo');
  v.addEventListener('loadedmetadata', () => {
    v.playbackRate = tlSpeed;
    if (tlPendingOffset) {
      const po = tlPendingOffset;
      tlPendingOffset = null;
      const dur = isFinite(v.duration) && v.duration > 0 ? v.duration : 1;
      if (po.offset > 0) v.currentTime = Math.min(po.offset, Math.max(0, dur - 0.3));
      if (po.play) v.play().catch(() => {});
    }
  });
  v.addEventListener('timeupdate', () => {
    if (!tlScrubbing && tlCurrentIdx >= 0 && tlCurrentIdx < tlVideos.length) {
      const seg = tlVideos[tlCurrentIdx];
      updatePlayheadPos(seg.start_sec + (v.currentTime || 0));
    }
  });
  v.addEventListener('play', () => { updateTlPlayBtn(true); bridgeKeepScreen(true); });
  v.addEventListener('pause', () => { updateTlPlayBtn(false); if (currentLiveIdx < 0) bridgeKeepScreen(false); });
  v.addEventListener('error', () => {
    // Auto-skip an unplayable/partial clip instead of freezing on a black frame
    if (tlCurrentIdx > 0 && tlVideos.length > 1) {
      const prevIdx = tlCurrentIdx - 1;
      tlVideos.splice(tlCurrentIdx, 1);
      tlCurrentIdx = -1;
      renderTimelineTrack(false);
      renderHourMatrix();
      playTimelineSegment(Math.min(prevIdx, tlVideos.length - 1), 0, false);
      scrollPlayheadIntoView(tlVideos[Math.min(prevIdx, tlVideos.length - 1)].start_sec);
    } else {
      updateTlPlayBtn(false);
    }
  });
  v.addEventListener('ended', () => {
    // Seamless single-stream auto-advance across all recorded clips of the day
    if (tlCurrentIdx >= 0 && tlCurrentIdx + 1 < tlVideos.length) {
      playTimelineSegment(tlCurrentIdx + 1, 0, true);
      scrollPlayheadIntoView(tlVideos[tlCurrentIdx].start_sec);
    } else {
      updateTlPlayBtn(false);
    }
  });
  v.addEventListener('click', () => {
    const now = Date.now();
    if (now - tlLastVideoTap < 340) {
      tlLastVideoTap = 0;
      toggleTlFullscreen();
    } else {
      tlLastVideoTap = now;
      toggleTlPlayPause();
    }
  });

  const track = document.getElementById('tlTrack');
  const knob = document.getElementById('tlPlayheadKnob');
  const tip = document.getElementById('tlScrubTip');
  const ph = document.getElementById('tlPlayhead');

  function clientXToSec(clientX) {
    const rect = track.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
    return Math.floor(ratio * 86400);
  }

  // Real-time throttled video preview seek while dragging the bottom scrubber bar
  let scrubSec = 0;
  let lastLivePreviewMs = 0;
  function scrubLivePreview(sec) {
    const idx = findSegmentAt(sec);
    if (idx < 0) return;
    const now = Date.now();
    if (now - lastLivePreviewMs < 140) return;
    lastLivePreviewMs = now;
    const seg = tlVideos[idx];
    const offset = Math.max(0, sec - seg.start_sec);
    if (tlCurrentIdx === idx && v.dataset.url === seg.url && v.readyState >= 1) {
      const dur = isFinite(v.duration) && v.duration > 0 ? v.duration : Math.max(1, seg.end_sec - seg.start_sec);
      try { v.currentTime = Math.min(offset, Math.max(0, dur - 0.25)); } catch (e) {}
    } else {
      playTimelineSegment(idx, offset, false);
    }
  }

  knob.addEventListener('pointerdown', (e) => {
    e.stopPropagation();
    e.preventDefault();
    tlScrubbing = true;
    knob.setPointerCapture(e.pointerId);
    scrubSec = tlCurrentSec;
    tip.classList.add('show');
  });
  knob.addEventListener('pointermove', (e) => {
    if (!tlScrubbing) return;
    e.preventDefault();
    scrubSec = clientXToSec(e.clientX);
    ph.style.left = ((scrubSec / 86400) * 100).toFixed(4) + '%';
    const hasClip = findSegmentAt(scrubSec) >= 0;
    tip.textContent = hasClip ? fmtSec(scrubSec) : (fmtSec(scrubSec) + ' ไม่มีคลิป');
    tip.classList.toggle('empty', !hasClip);
    const oc = document.getElementById('tlOverlayClock');
    if (oc) oc.textContent = fmtSec(scrubSec);
    if (hasClip) scrubLivePreview(scrubSec);
  });
  function finishScrub() {
    if (!tlScrubbing) return;
    tlScrubbing = false;
    tip.classList.remove('show', 'empty');
    seekTimelineToSec(scrubSec, true);
  }
  knob.addEventListener('pointerup', finishScrub);
  knob.addEventListener('pointercancel', finishScrub);

  // Tap ONLY on bright recorded bars; dimmed empty zones are unclickable
  let downX = 0;
  let moved = false;
  track.addEventListener('pointerdown', (e) => { downX = e.clientX; moved = false; });
  track.addEventListener('pointermove', (e) => { if (Math.abs(e.clientX - downX) > 8) moved = true; });
  track.addEventListener('click', (e) => {
    if (moved || tlScrubbing) return;
    const sec = clientXToSec(e.clientX);
    if (findSegmentAt(sec) < 0) {
      // Dimmed empty period — ignore click (cannot press)
      return;
    }
    seekTimelineToSec(sec, true);
  });
})();

loadStatus(false);
setInterval(() => {
  if (!document.hidden && activeTab === 'Cams' && currentLiveIdx < 0) loadStatus(false);
}, 15000);
</script>
</body>
</html>"""


def is_mp4_playable(fp: str) -> bool:
    """Fast check (<0.2ms) that an MP4 has a valid moov atom so incomplete files never show black screens."""
    try:
        sz = os.path.getsize(fp)
        if sz < 1024:
            return False
        with open(fp, "rb") as f:
            head = f.read(min(65536, sz))
            if b"moov" in head:
                return True
            if sz > 65536:
                f.seek(max(0, sz - 65536))
                tail = f.read(65536)
                if b"moov" in tail:
                    return True
        return False
    except OSError:
        return False


def parse_recording_meta(fp, rel, st):
    fn = os.path.basename(fp)
    parts = rel.split("/")
    date_str = parts[0] if (parts and re.match(r"^\d{4}-\d{2}-\d{2}$", parts[0])) else datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d")

    m_cam = re.search(r"cam(\d+)", fn, re.I)
    cam_idx = max(0, int(m_cam.group(1)) - 1) if m_cam else 0

    if "บันทึกตลอดเวลา" in rel or "continuous" in rel.lower():
        cat = "continuous"
    elif "แจ้งเตือน" in rel or "alert" in rel.lower() or "person" in fn.lower():
        cat = "alert"
    else:
        cat = "alert" if fn.lower().endswith((".mp4", ".jpg")) else "other"

    def _to_sec(h, m, s):
        return max(0, min(86399, int(h) * 3600 + int(m) * 60 + int(s)))

    start_sec = None
    end_sec = None

    # Pattern 1: Thai format เวลา_HH-MM-SS_ถึง_HH-MM-SS
    m_thai = re.search(r"เวลา_(\d{2})-(\d{2})-(\d{2})(?:_ถึง_(\d{2})-(\d{2})-(\d{2}))?", fn)
    if m_thai:
        start_sec = _to_sec(m_thai.group(1), m_thai.group(2), m_thai.group(3))
        if m_thai.group(4) is not None:
            end_sec = _to_sec(m_thai.group(4), m_thai.group(5), m_thai.group(6))
    else:
        # Pattern 2: cam1_YYYYMMDD_HHMMSS
        m_leg_full = re.search(r"(\d{8})_(\d{2})(\d{2})(\d{2})", fn)
        # Pattern 3: cam1_HHMMSS
        m_leg_short = re.search(r"cam\d+_(\d{2})(\d{2})(\d{2})", fn, re.I)
        if m_leg_full:
            start_sec = _to_sec(m_leg_full.group(2), m_leg_full.group(3), m_leg_full.group(4))
        elif m_leg_short:
            start_sec = _to_sec(m_leg_short.group(1), m_leg_short.group(2), m_leg_short.group(3))

    mtime_dt = datetime.datetime.fromtimestamp(st.st_mtime)
    mtime_sec = mtime_dt.hour * 3600 + mtime_dt.minute * 60 + mtime_dt.second
    if start_sec is None:
        start_sec = max(0, mtime_sec - (600 if cat == "continuous" else 10))
    if end_sec is None:
        if mtime_dt.strftime("%Y-%m-%d") == date_str and mtime_sec > start_sec and (mtime_sec - start_sec) <= 1200:
            end_sec = mtime_sec
        else:
            end_sec = min(86400, start_sec + (600 if cat == "continuous" else 12))
    if end_sec < start_sec:
        end_sec = 86400
    if end_sec == start_sec:
        end_sec = min(86400, start_sec + 10)
    # If continuous segment is actively recording right now, clamp end_sec to current real mtime
    if cat == "continuous" and mtime_dt.strftime("%Y-%m-%d") == date_str and (time.time() - st.st_mtime) < 25.0:
        if start_sec < mtime_sec < end_sec:
            end_sec = max(start_sec + 5, mtime_sec)

    def _fmt(sec):
        sec = max(0, min(86399, int(sec)))
        return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"

    return {
        "name": fn,
        "rel": rel,
        "date": date_str,
        "cam": cam_idx,
        "category": cat,
        "is_video": fn.lower().endswith(".mp4"),
        "start_sec": int(start_sec),
        "end_sec": int(end_sec),
        "start_str": _fmt(start_sec),
        "end_str": _fmt(end_sec if end_sec < 86400 else 86399),
        "url": "/media/" + urllib.parse.quote(rel),
        "mtime": st.st_mtime,
        "mtime_str": mtime_dt.strftime("%d/%m/%Y %H:%M:%S"),
        "size_kb": max(1, int(st.st_size / 1024)),
    }


_ptz_cache = {}
_ptz_lock = threading.Lock()
ONVIF_CANDIDATE_PORTS = (2020, 8899, 80, 8000, 8080, 5000, 8888)


def _xml_escape(s):
    return (
        str(s or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _onvif_wsse_header(user, password, time_offset_sec=0):
    if not user:
        return ""
    nonce = os.urandom(16)
    now_utc = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=time_offset_sec)
    created = now_utc.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    digest_raw = hashlib.sha1(nonce + created.encode("utf-8") + (password or "").encode("utf-8")).digest()
    digest_b64 = base64.b64encode(digest_raw).decode("ascii")
    nonce_b64 = base64.b64encode(nonce).decode("ascii")
    return (
        '<s:Header>'
        '<Security s:mustUnderstand="1" xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
        '<UsernameToken>'
        f'<Username>{_xml_escape(user)}</Username>'
        f'<Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{digest_b64}</Password>'
        f'<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{nonce_b64}</Nonce>'
        f'<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">{created}</Created>'
        '</UsernameToken>'
        '</Security>'
        '</s:Header>'
    )


def _onvif_soap_call(url, body_xml, user="", password="", soap_action="", soap11=False, timeout=2.5, time_offset_sec=0):
    ns_env = "http://schemas.xmlsoap.org/soap/envelope/" if soap11 else "http://www.w3.org/2003/05/soap-envelope"
    hdr_xml = _onvif_wsse_header(user, password, time_offset_sec)
    payload = (
        f'<?xml version="1.0" encoding="utf-8"?>'
        f'<s:Envelope xmlns:s="{ns_env}">'
        f'{hdr_xml}<s:Body>{body_xml}</s:Body></s:Envelope>'
    ).encode("utf-8")
    ctype = (
        "text/xml; charset=utf-8"
        if soap11
        else (f'application/soap+xml; charset=utf-8; action="{soap_action}"' if soap_action else "application/soap+xml; charset=utf-8")
    )
    headers = {"Content-Type": ctype, "User-Agent": f"CCTVMonitor/{APP_VERSION}"}
    if soap11 and soap_action:
        headers["SOAPAction"] = f'"{soap_action}"'
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.getcode(), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as he:
        err_body = ""
        try:
            err_body = he.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return he.code, err_body
    except Exception as ex:
        return 0, str(ex)


def _extract_xaddr(xml_text, tag_hint):
    try:
        root = ET.fromstring(xml_text)
        for el in root.iter():
            ln = el.tag.split("}")[-1].lower()
            if ln == tag_hint.lower():
                for ch in el.iter():
                    if ch.tag.split("}")[-1].lower() == "xaddr" and (ch.text or "").strip().startswith("http"):
                        return ch.text.strip()
        for el in root.iter():
            if el.tag.split("}")[-1].lower() == "service":
                ns_txt = ""
                xa_txt = ""
                for ch in el:
                    cln = ch.tag.split("}")[-1].lower()
                    if cln == "namespace":
                        ns_txt = (ch.text or "").lower()
                    elif cln == "xaddr":
                        xa_txt = (ch.text or "").strip()
                if tag_hint.lower() in ns_txt and xa_txt.startswith("http"):
                    return xa_txt
    except Exception:
        pass
    return ""


def _extract_profile_token(xml_text):
    first_tok = ""
    try:
        root = ET.fromstring(xml_text)
        for el in root.iter():
            if el.tag.split("}")[-1].lower() == "profiles":
                tok = el.attrib.get("token") or ""
                if not tok:
                    continue
                if not first_tok:
                    first_tok = tok
                for ch in el.iter():
                    if "ptzconfiguration" in ch.tag.split("}")[-1].lower():
                        return tok
    except Exception:
        pass
    return first_tok


def _rewrite_host_if_needed(xaddr, cam_ip):
    if not xaddr:
        return ""
    try:
        u = urllib.parse.urlsplit(xaddr)
        if u.hostname and u.hostname != cam_ip:
            port_part = f":{u.port}" if u.port else ""
            return urllib.parse.urlunsplit((u.scheme, f"{cam_ip}{port_part}", u.path, u.query, u.fragment))
    except Exception:
        pass
    return xaddr


def _get_onvif_clock_offset(dev_url, soap11=False):
    code, xml_txt = _onvif_soap_call(
        dev_url,
        '<GetSystemDateAndTime xmlns="http://www.onvif.org/ver10/device/wsdl"/>',
        soap_action="http://www.onvif.org/ver10/device/wsdl/GetSystemDateAndTime",
        soap11=soap11,
        timeout=1.6,
    )
    if code != 200 or not xml_txt:
        return 0
    try:
        root = ET.fromstring(xml_txt)
        for el in root.iter():
            if el.tag.split("}")[-1].lower() == "utcdatetime":
                vals = {}
                for sub in el.iter():
                    k = sub.tag.split("}")[-1].lower()
                    if k in ("year", "month", "day", "hour", "minute", "second") and sub.text:
                        vals[k] = int(sub.text.strip())
                if len(vals) == 6:
                    cam_dt = datetime.datetime(
                        vals["year"], vals["month"], vals["day"],
                        vals["hour"], vals["minute"], vals["second"],
                        tzinfo=datetime.timezone.utc,
                    )
                    return int((cam_dt - datetime.datetime.now(datetime.timezone.utc)).total_seconds())
    except Exception:
        pass
    return 0


def _discover_onvif_ptz(cam):
    ip = (cam.get("Ip") or "").strip()
    user = (cam.get("User") or "").strip()
    pw = cam.get("Pass") or ""
    if not ip:
        return None
    cache_key = (ip, user)
    now_s = time.time()
    with _ptz_lock:
        cached = _ptz_cache.get(cache_key)
        if cached and (now_s - cached["ts"]) < 300.0:
            return cached

    custom_port = cam.get("PtzPort")
    cand_ports = []
    if custom_port:
        try:
            cand_ports.append(int(custom_port))
        except Exception:
            pass
    for p in ONVIF_CANDIDATE_PORTS:
        if p not in cand_ports:
            cand_ports.append(p)

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(cand_ports)) as ex:
        futs = [(p, ex.submit(tcp_open, ip, p, 0.45)) for p in cand_ports]
        open_ports = [p for p, f in futs if f.result()]

    cap_body = '<GetCapabilities xmlns="http://www.onvif.org/ver10/device/wsdl"><Category>All</Category></GetCapabilities>'
    prof_body = '<GetProfiles xmlns="http://www.onvif.org/ver10/media/wsdl"/>'

    for port in open_ports:
        dev_url = f"http://{ip}:{port}/onvif/device_service"
        for soap11 in (False, True):
            t_off = 0
            code, xml_txt = _onvif_soap_call(
                dev_url, cap_body, user, pw,
                soap_action="http://www.onvif.org/ver10/device/wsdl/GetCapabilities",
                soap11=soap11, timeout=1.8, time_offset_sec=t_off,
            )
            if code in (400, 401, 500) and ("NotAuthorized" in xml_txt or "Fault" in xml_txt or code == 401):
                t_off = _get_onvif_clock_offset(dev_url, soap11=soap11)
                if t_off:
                    code, xml_txt = _onvif_soap_call(
                        dev_url, cap_body, user, pw,
                        soap_action="http://www.onvif.org/ver10/device/wsdl/GetCapabilities",
                        soap11=soap11, timeout=1.8, time_offset_sec=t_off,
                    )
            if code != 200 or ("Capabilities" not in xml_txt and "XAddr" not in xml_txt):
                continue

            ptz_url = _rewrite_host_if_needed(_extract_xaddr(xml_txt, "PTZ"), ip) or f"http://{ip}:{port}/onvif/ptz_service"
            media_url = _rewrite_host_if_needed(_extract_xaddr(xml_txt, "Media"), ip) or f"http://{ip}:{port}/onvif/media_service"
            pcode, pxml = _onvif_soap_call(
                media_url, prof_body, user, pw,
                soap_action="http://www.onvif.org/ver10/media/wsdl/GetProfiles",
                soap11=soap11, timeout=1.8, time_offset_sec=t_off,
            )
            tok = _extract_profile_token(pxml) if pcode == 200 else ""
            if not tok:
                tok = "profile_1"
            info = {
                "ok": True,
                "ptz_url": ptz_url,
                "token": tok,
                "soap11": soap11,
                "time_offset": t_off,
                "port": port,
                "ts": time.time(),
            }
            with _ptz_lock:
                _ptz_cache[cache_key] = info
            return info

    return None


def _save_cfg(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=4)
    except Exception:
        pass


def _extract_preset_token(xml_text):
    try:
        root = ET.fromstring(xml_text)
        for el in root.iter():
            if el.tag.split("}")[-1].lower() == "presettoken" and (el.text or "").strip():
                return el.text.strip()
    except Exception:
        pass
    return ""


def ptz_control_camera(cam, action, x=0.0, y=0.0, z=0.0, cfg=None, cam_idx=-1):
    locked = bool(cam.get("PtzLocked", False))
    saved_preset = str(cam.get("PtzLockPreset") or "").strip()

    if action == "unlock":
        cam["PtzLocked"] = False
        if cfg is not None:
            _save_cfg(cfg)
        return {"ok": True, "locked": False, "message": "ปลดล็อกมุมกล้องแล้ว"}

    info = _discover_onvif_ptz(cam)
    if action == "probe":
        if info:
            return {"ok": True, "port": info["port"], "token": info["token"], "locked": locked, "has_preset": bool(saved_preset), "message": "จอยสติ๊ก PTZ พร้อมใช้งาน"}
        return {"ok": False, "locked": locked, "has_preset": bool(saved_preset), "message": "ไม่พบพอร์ต ONVIF PTZ (เช็กรหัสผ่านหรือเปิด ONVIF ในแอปกล้อง)"}

    if action == "lock_here":
        preset_tok = saved_preset
        preset_saved_on_cam = False
        if info:
            user = (cam.get("User") or "").strip()
            pw = cam.get("Pass") or ""
            tok = _xml_escape(info["token"])
            pt_tag = f'<PresetToken>{_xml_escape(saved_preset)}</PresetToken>' if saved_preset else ""
            body = (
                '<SetPreset xmlns="http://www.onvif.org/ver20/ptz/wsdl">'
                f'<ProfileToken>{tok}</ProfileToken>'
                '<PresetName>CCTV_LOCK</PresetName>'
                f'{pt_tag}'
                '</SetPreset>'
            )
            code, resp_txt = _onvif_soap_call(
                info["ptz_url"], body, user, pw,
                soap_action="http://www.onvif.org/ver20/ptz/wsdl/SetPreset",
                soap11=info["soap11"], timeout=2.2, time_offset_sec=info["time_offset"],
            )
            if code == 200 and "Fault" not in resp_txt:
                preset_saved_on_cam = True
                new_tok = _extract_preset_token(resp_txt)
                if new_tok:
                    preset_tok = new_tok
        cam["PtzLocked"] = True
        if preset_tok:
            cam["PtzLockPreset"] = preset_tok
        if cfg is not None:
            _save_cfg(cfg)
        msg = "บันทึกตำแหน่งมุมกล้องและล็อกมุมนี้เรียบร้อยแล้ว" if preset_saved_on_cam else "ล็อกปุ่มจอยสติ๊กไว้ที่มุมนี้แล้ว (กันเผลอโดนหมุน)"
        return {"ok": True, "locked": True, "preset": preset_tok, "message": msg}

    if locked and action == "move":
        return {"ok": False, "locked": True, "message": "ล็อกมุมกล้องไว้อยู่ — กดปุ่ม 'ปลดล็อกมุมกล้อง' ก่อนหมุน"}

    if not info:
        return {"ok": False, "locked": locked, "message": "ไม่พบพอร์ต ONVIF PTZ (เช็กรหัสผ่านกล้อง หรือเปิด ONVIF ในแอปกล้อง)"}

    user = (cam.get("User") or "").strip()
    pw = cam.get("Pass") or ""
    tok = _xml_escape(info["token"])
    ptz_url = info["ptz_url"]
    soap11 = info["soap11"]
    t_off = info["time_offset"]

    if action == "goto_lock":
        if saved_preset:
            body = (
                '<GotoPreset xmlns="http://www.onvif.org/ver20/ptz/wsdl">'
                f'<ProfileToken>{tok}</ProfileToken>'
                f'<PresetToken>{_xml_escape(saved_preset)}</PresetToken>'
                '</GotoPreset>'
            )
            soap_act = "http://www.onvif.org/ver20/ptz/wsdl/GotoPreset"
            code, resp_txt = _onvif_soap_call(ptz_url, body, user, pw, soap_action=soap_act, soap11=soap11, timeout=2.2, time_offset_sec=t_off)
            if code == 200 and "Fault" not in resp_txt:
                return {"ok": True, "locked": locked, "message": "หมุนกล้องกลับมุมที่ล็อกไว้เรียบร้อยแล้ว"}
        action = "home"

    if action == "move":
        vx = max(-1.0, min(1.0, float(x or 0.0)))
        vy = max(-1.0, min(1.0, float(y or 0.0)))
        vz = max(-1.0, min(1.0, float(z or 0.0)))
        vel_parts = []
        if abs(vx) > 0.01 or abs(vy) > 0.01:
            vel_parts.append(f'<tt:PanTilt x="{vx:.2f}" y="{vy:.2f}"/>')
        if abs(vz) > 0.01:
            vel_parts.append(f'<tt:Zoom x="{vz:.2f}"/>')
        if not vel_parts:
            action = "stop"
        else:
            body = (
                '<ContinuousMove xmlns="http://www.onvif.org/ver20/ptz/wsdl" '
                'xmlns:tt="http://www.onvif.org/ver10/schema">'
                f'<ProfileToken>{tok}</ProfileToken>'
                f'<Velocity>{"".join(vel_parts)}</Velocity>'
                '</ContinuousMove>'
            )
            soap_act = "http://www.onvif.org/ver20/ptz/wsdl/ContinuousMove"
    if action == "stop":
        body = (
            '<Stop xmlns="http://www.onvif.org/ver20/ptz/wsdl">'
            f'<ProfileToken>{tok}</ProfileToken>'
            '<PanTilt>true</PanTilt><Zoom>true</Zoom>'
            '</Stop>'
        )
        soap_act = "http://www.onvif.org/ver20/ptz/wsdl/Stop"
    elif action == "home":
        body = (
            '<GotoHomePosition xmlns="http://www.onvif.org/ver20/ptz/wsdl">'
            f'<ProfileToken>{tok}</ProfileToken>'
            '</GotoHomePosition>'
        )
        soap_act = "http://www.onvif.org/ver20/ptz/wsdl/GotoHomePosition"

    code, resp_txt = _onvif_soap_call(ptz_url, body, user, pw, soap_action=soap_act, soap11=soap11, timeout=2.0, time_offset_sec=t_off)
    if code == 200 and "Fault" not in resp_txt:
        return {"ok": True, "locked": locked}
    if action == "home":
        return {"ok": False, "locked": locked, "message": "ยังไม่ได้ตั้งจุดล็อกไว้ — กด 'ล็อกมุมกล้องตรงนี้' เพื่อบันทึกตำแหน่งก่อน"}
    return {"ok": False, "locked": locked, "message": "กล้องรุ่นนี้อาจไม่รองรับการหมุน PTZ หรือชื่อผู้ใช้ไม่มีสิทธิ์"}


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
        m_ptz = re.match(r"^/api/ptz/(\d+)$", self.path)
        if m_ptz:
            idx = int(m_ptz.group(1))
            cfg = load_cfg()
            cams = cfg.get("Cameras", [])
            if idx < 0 or idx >= len(cams):
                self._send_json({"ok": False, "message": "ไม่พบกล้อง"}, 404)
                return
            try:
                clen = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(min(clen, 4096)) if clen > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8", errors="replace") or "{}")
            except Exception:
                payload = {}
            res = ptz_control_camera(
                cams[idx],
                str(payload.get("action") or "stop").lower(),
                payload.get("x", 0.0),
                payload.get("y", 0.0),
                payload.get("z", 0.0),
                cfg=cfg,
                cam_idx=idx,
            )
            self._send_json(res)
            return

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
            lan_cached, ts_cached = get_cached_net_info()
            self._send_json({
                "ok": True,
                "version": APP_VERSION,
                "platform": "Windows" if os.name == "nt" else "Linux",
                "hostname": socket.gethostname(),
                "lan_ip": lan_cached,
                "tailscale_ip": ts_cached,
                "telegram_url": get_telegram_bot_url(),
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

        if path in ("/download/apk", "/download/app.apk"):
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

        if path in ("/download/ios-profile", "/download/cctv.mobileconfig"):
            import base64
            host_hdr = (self.headers.get("Host") or "").strip()
            lan_cached, _ = get_cached_net_info()
            target_url = f"http://{host_hdr}/" if host_hdr else f"http://{lan_cached}:8088/"
            icon_b64 = ""
            for cand in (os.path.join(SCRIPT_DIR, "ios_icon.png"), os.path.join(SCRIPT_DIR, "app.png")):
                if os.path.isfile(cand):
                    try:
                        with open(cand, "rb") as f:
                            icon_b64 = base64.b64encode(f.read()).decode("ascii")
                        break
                    except Exception:
                        pass
            icon_xml = f"\n\t\t\t<key>Icon</key>\n\t\t\t<data>{icon_b64}</data>" if icon_b64 else ""
            profile_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
\t<key>PayloadContent</key>
\t<array>
\t\t<dict>
\t\t\t<key>FullScreen</key>
\t\t\t<true/>{icon_xml}
\t\t\t<key>IgnoreManifestScope</key>
\t\t\t<true/>
\t\t\t<key>IsRemovable</key>
\t\t\t<true/>
\t\t\t<key>Label</key>
\t\t\t<string>CCTV บ้าน</string>
\t\t\t<key>PayloadDescription</key>
\t\t\t<string>ติดตั้งทางลัดแอป CCTV บ้าน แบบเต็มจอบนหน้าจอโฮม iPhone / iPad</string>
\t\t\t<key>PayloadDisplayName</key>
\t\t\t<string>CCTV บ้าน WebClip</string>
\t\t\t<key>PayloadIdentifier</key>
\t\t\t<string>com.cctv.monitor.ios.webclip</string>
\t\t\t<key>PayloadType</key>
\t\t\t<string>com.apple.webClip.managed</string>
\t\t\t<key>PayloadUUID</key>
\t\t\t<string>A1B2C3D4-E5F6-4789-ABCD-000000001701</string>
\t\t\t<key>PayloadVersion</key>
\t\t\t<integer>1</integer>
\t\t\t<key>Precomposed</key>
\t\t\t<true/>
\t\t\t<key>URL</key>
\t\t\t<string>{_xml_escape(target_url)}</string>
\t\t</dict>
\t</array>
\t<key>PayloadDescription</key>
\t<string>ติดตั้งแอป CCTV บ้าน (เต็มจอ พร้อมจอยคุมกล้องและดูย้อนหลัง 24 ชม.)</string>
\t<key>PayloadDisplayName</key>
\t<string>CCTV บ้าน (iOS)</string>
\t<key>PayloadIdentifier</key>
\t<string>com.cctv.monitor.ios.profile</string>
\t<key>PayloadOrganization</key>
\t<string>CCTV Router Monitor</string>
\t<key>PayloadRemovalDisallowed</key>
\t<false/>
\t<key>PayloadType</key>
\t<string>Configuration</string>
\t<key>PayloadUUID</key>
\t<string>A1B2C3D4-E5F6-4789-ABCD-000000001700</string>
\t<key>PayloadVersion</key>
\t<integer>1</integer>
</dict>
</plist>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/x-apple-aspen-config")
            self.send_header("Content-Disposition", 'attachment; filename="CCTV-Monitor-iOS.mobileconfig"')
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(profile_xml)))
            self.end_headers()
            self.wfile.write(profile_xml)
            return

        if path == "/manifest.json":
            self._send_json({
                "name": "CCTV & Router Monitor",
                "short_name": "CCTV บ้าน",
                "start_url": "/",
                "display": "standalone",
                "background_color": "#0B1120",
                "theme_color": "#111827",
                "icons": [{"src": "/icon.png", "sizes": "192x192", "type": "image/png"}],
            })
            return

        if path == "/icon.png":
            for cand in (os.path.join(SCRIPT_DIR, "ios_icon.png"), os.path.join(SCRIPT_DIR, "app.png"), os.path.join(SCRIPT_DIR, "app.ico")):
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
                "telegram_url": get_telegram_bot_url(cfg),
                "online_count": sum(1 for x in c_ons if x),
                "cameras": cam_list,
            }
            _status_cache["ts"] = now_s
            _status_cache["data"] = payload
            self._send_json(payload)
            return

        if path == "/api/timeline":
            qs = urllib.parse.parse_qs(parsed.query)
            req_date = (qs.get("date") or [""])[0].strip()
            req_cam_s = (qs.get("cam") or [""])[0].strip()
            cfg = load_cfg()
            rec_root = get_rec_root(cfg)
            all_entries = []
            dates_set = set()
            for dp, _, fns in os.walk(rec_root):
                for fn in fns:
                    if not fn.lower().endswith((".mp4", ".jpg", ".jpeg", ".png")):
                        continue
                    fp = os.path.join(dp, fn)
                    rel = os.path.relpath(fp, rec_root).replace("\\", "/")
                    try:
                        st = os.stat(fp)
                    except OSError:
                        continue
                    if st.st_size < 128:
                        continue
                    if fn.lower().endswith(".mp4") and not is_mp4_playable(fp):
                        continue
                    ent = parse_recording_meta(fp, rel, st)
                    dates_set.add(ent["date"])
                    all_entries.append(ent)

            dates = sorted(dates_set, reverse=True)
            active_date = req_date if req_date in dates_set else (dates[0] if dates else datetime.date.today().strftime("%Y-%m-%d"))
            cams_cfg = cfg.get("Cameras", [])
            cameras = [
                {"idx": i, "name": c.get("Name") or f"กล้อง {i + 1}"}
                for i, c in enumerate(cams_cfg)
                if (c.get("Ip") or "").strip() or i == 0
            ]
            if not cameras:
                cameras = [{"idx": 0, "name": "กล้อง 1"}]
            try:
                active_cam = int(req_cam_s) if req_cam_s != "" else cameras[0]["idx"]
            except ValueError:
                active_cam = cameras[0]["idx"]

            segs = [e for e in all_entries if e["date"] == active_date and e["cam"] == active_cam]
            segs.sort(key=lambda x: (x["start_sec"], 0 if x["category"] == "continuous" else 1))
            self._send_json({
                "dir": rec_root,
                "date": active_date,
                "cam": active_cam,
                "dates": dates,
                "cameras": cameras,
                "segments": segs,
            })
            return

        if path == "/api/recordings":
            cfg = load_cfg()
            rec_root = get_rec_root(cfg)
            cams_cfg = cfg.get("Cameras", [])
            cam_names = {i: (c.get("Name") or f"กล้อง {i + 1}") for i, c in enumerate(cams_cfg)}
            items = []
            dates_map = {}
            cams_seen = {}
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
                    if fn.lower().endswith(".mp4") and not is_mp4_playable(fp):
                        continue
                    ent = parse_recording_meta(fp, rel, st)
                    cam_idx = ent["cam"]
                    cam_label = cam_names.get(cam_idx, f"กล้อง {cam_idx + 1}")
                    cams_seen[cam_idx] = cam_label
                    date_iso = ent["date"]
                    try:
                        y, m_s, d_s = date_iso.split("-")
                        date_th = f"{d_s}/{m_s}/{y}"
                    except Exception:
                        date_th = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y")
                    dates_map[date_iso] = date_th
                    if ent["is_video"] and ent["end_sec"] > ent["start_sec"]:
                        time_range = f"{ent['start_str']} – {ent['end_str']}"
                    else:
                        time_range = f"เวลา {ent['start_str']}"
                    items.append({
                        "name": fn,
                        "rel": rel,
                        "category": ent["category"],
                        "media_type": "video" if ent["is_video"] else "photo",
                        "cam": cam_idx,
                        "cam_name": cam_label,
                        "date_iso": date_iso,
                        "date_th": date_th,
                        "time_range": time_range,
                        "url": ent["url"],
                        "is_video": ent["is_video"],
                        "mtime": st.st_mtime,
                        "date": f"{date_th} {ent['start_str']}",
                        "size_kb": ent["size_kb"],
                    })
            items.sort(key=lambda x: x["mtime"], reverse=True)
            dates_list = [{"iso": k, "th": dates_map[k]} for k in sorted(dates_map.keys(), reverse=True)]
            cams_list = [{"idx": k, "name": cams_seen[k]} for k in sorted(cams_seen.keys())]
            self._send_json({"dir": rec_root, "dates": dates_list, "cameras": cams_list, "files": items[:180]})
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
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self.wfile.write(b"--frame\r\n")
                self.wfile.flush()
            except Exception:
                return
            # Instant Frame 0 with closing boundary so Chromium WebView paints immediately (<0.1s)!
            live_jpg = os.path.join(SCRIPT_DIR, "logs", f"cam{idx + 1}_live.jpg")
            try:
                if os.path.isfile(live_jpg) and (time.time() - os.path.getmtime(live_jpg)) < 12.0:
                    with open(live_jpg, "rb") as f:
                        init_jpg = f.read()
                    if init_jpg:
                        self.wfile.write(
                            b"Content-Type: image/jpeg\r\nContent-Length: "
                            + str(len(init_jpg)).encode()
                            + b"\r\n\r\n"
                            + init_jpg
                            + b"\r\n--frame\r\n"
                        )
                        self.wfile.flush()
            except Exception:
                pass
            cap, first, _, _ = ai_worker.resolve_camera_stream(cfg["Cameras"][idx], CONFIG_PATH, idx)
            if cap is None:
                return
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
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
                            b"Content-Type: image/jpeg\r\nContent-Length: "
                            + str(len(data)).encode()
                            + b"\r\n\r\n"
                            + data
                            + b"\r\n--frame\r\n"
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
    _refresh_net_cache_async()
    print(f"MOBILE_SERVER_READY=http://{get_lan_ip()}:{args.port}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
