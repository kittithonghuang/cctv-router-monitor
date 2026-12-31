#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CCTV & Router Monitor — Linux Desktop GUI (Tkinter)
รองรับ Ubuntu / Debian / Linux Mint / Raspberry Pi OS / Fedora / Arch
"""
import collections
import concurrent.futures
import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import urllib.parse
import urllib.request

APP_VERSION = "1.7.0"
GITHUB_LATEST_API = "https://api.github.com/repos/kittithonghuang/cctv-router-monitor/releases/latest"
FALLBACK_LIN_RUN_URL = "https://github.com/kittithonghuang/cctv-router-monitor/releases/latest/download/CCTV-Monitor-Linux-Installer.run"

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
VENV_PY = os.path.join(SCRIPT_DIR, ".venv", "bin", "python")
PYTHON_BIN = VENV_PY if os.path.exists(VENV_PY) else sys.executable
WORKER_PY = os.path.join(SCRIPT_DIR, "ai_worker.py")
MOBILE_PY = os.path.join(SCRIPT_DIR, "mobile_server.py")
REC_DIR = os.path.join(SCRIPT_DIR, "recordings")
LOG_DIR = os.path.join(SCRIPT_DIR, "logs")
os.makedirs(REC_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)

CAM_HINT_PORTS = (554, 8899, 8000, 37777, 34567)

# UX/UI Pro Max Semantic Desktop Palettes (Midnight Slate Pro Max Dark / Security Sky Blue Light)
THEMES = {
    "dark": {
        "bg": "#0B1120",
        "head": "#111827",
        "head_ink": "#F8FAFC",
        "head_sub": "#94A3B8",
        "head_pri_bg": "#0EA5E9",
        "head_pri_fg": "#082F49",
        "head_btn_bg": "#1E293B",
        "head_btn_fg": "#E2E8F0",
        "card": "#162032",
        "border": "#334155",
        "text": "#F8FAFC",
        "sub": "#94A3B8",
        "primary": "#0EA5E9",
        "primary_fg": "#082F49",
        "green": "#22C55E",
        "green_fg": "#052E16",
        "green_bg": "#0E2F24",
        "green_txt": "#4ADE80",
        "amber": "#F59E0B",
        "amber_fg": "#1C1917",
        "teal": "#14B8A6",
        "teal_fg": "#042F2E",
        "red": "#DC2626",
        "red_bg": "#33141B",
        "red_txt": "#F87171",
        "gray": "#475569",
        "gray_bg": "#1E293B",
        "sec_bg": "#1E293B",
        "sec_fg": "#E2E8F0",
        "log_bg": "#070D19",
        "log_fg": "#86EFAC",
    },
    "light": {
        "bg": "#F0F9FF",
        "head": "#0369A1",
        "head_ink": "#FFFFFF",
        "head_sub": "#E0F2FE",
        "head_pri_bg": "#FFFFFF",
        "head_pri_fg": "#0369A1",
        "head_btn_bg": "#075985",
        "head_btn_fg": "#FFFFFF",
        "card": "#FFFFFF",
        "border": "#BAE6FD",
        "text": "#0C4A6E",
        "sub": "#475569",
        "primary": "#0275B8",
        "primary_fg": "#FFFFFF",
        "green": "#16A34A",
        "green_fg": "#FFFFFF",
        "green_bg": "#DCFCE7",
        "green_txt": "#15803D",
        "amber": "#F59E0B",
        "amber_fg": "#1C1917",
        "teal": "#0F766E",
        "teal_fg": "#FFFFFF",
        "red": "#DC2626",
        "red_bg": "#FEE2E2",
        "red_txt": "#B91C1C",
        "gray": "#94A3B8",
        "gray_bg": "#E0F2FE",
        "sec_bg": "#E0F2FE",
        "sec_fg": "#0369A1",
        "log_bg": "#0F172A",
        "log_fg": "#86EFAC",
    },
}

COL_BG = "#F0F9FF"
COL_WHITE = "#FFFFFF"
COL_TEXT = "#0C4A6E"
COL_SUB = "#475569"
COL_BLUE = "#0275B8"
COL_TEAL = "#0F766E"
COL_GREEN = "#16A34A"
COL_GREEN_BG = "#DCFCE7"
COL_RED = "#DC2626"
COL_RED_BG = "#FEE2E2"
COL_GRAY = "#94A3B8"
COL_GRAY_BG = "#E0F2FE"
COL_LOG_BG = "#0F172A"
COL_LOG_FG = "#86EFAC"


def compare_versions(a, b):
    pa = [int(x) for x in re.findall(r"\d+", str(a or ""))]
    pb = [int(x) for x in re.findall(r"\d+", str(b or ""))]
    n = max(len(pa), len(pb))
    for i in range(n):
        va = pa[i] if i < len(pa) else 0
        vb = pb[i] if i < len(pb) else 0
        if va != vb:
            return 1 if va > vb else -1
    return 0


def fetch_latest_linux_release(timeout=8):
    try:
        req = urllib.request.Request(
            GITHUB_LATEST_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"CCTVMonitorLinux/{APP_VERSION}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        tag = str(data.get("tag_name") or "").strip()
        ver = re.sub(r"^[vV]", "", tag)
        run_url = ""
        for asset in data.get("assets") or []:
            if str(asset.get("name") or "") == "CCTV-Monitor-Linux-Installer.run":
                run_url = str(asset.get("browser_download_url") or "")
                break
        if not run_url:
            run_url = FALLBACK_LIN_RUN_URL
        if ver:
            return {"ok": True, "version": ver, "tag": tag, "run_url": run_url}
    except Exception:
        pass
    return {"ok": False, "version": "", "tag": "", "run_url": ""}


def default_config():
    return {
        "RouterIp": "192.168.0.1",
        "AutoCheck": True,
        "AutoUpdate": True,
        "DesktopTheme": "light",
        "SoundAlert": True,
        "Telegram": {"BotToken": "", "ChatId": "", "CooldownSec": 30},
        "Cameras": [
            {"Name": "กล้อง 1 (หน้าบ้าน)", "Ip": "192.168.0.13", "User": "admin", "Pass": "", "Path": "stream1", "ContinuousRecord": False},
            {"Name": "กล้อง 2 (หลังบ้าน)", "Ip": "", "User": "admin", "Pass": "", "Path": "stream1", "ContinuousRecord": False},
            {"Name": "กล้อง 3 (โรงรถ)", "Ip": "", "User": "admin", "Pass": "", "Path": "stream1", "ContinuousRecord": False},
            {"Name": "กล้อง 4 (ข้างบ้าน)", "Ip": "", "User": "admin", "Pass": "", "Path": "stream1", "ContinuousRecord": False},
        ],
    }


def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
                cfg = json.load(f)
            if cfg and len(cfg.get("Cameras", [])) == 4:
                cfg.setdefault("AutoUpdate", True)
                cfg.setdefault("DesktopTheme", "light")
                cfg.setdefault("Telegram", {"BotToken": "", "ChatId": "", "CooldownSec": 30})
                for c in cfg["Cameras"]:
                    c.setdefault("ContinuousRecord", False)
                return cfg
        except Exception:
            pass
    return default_config()


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=4)


def detect_router_and_local_ip():
    router_ip = ""
    local_ip = ""
    try:
        out = subprocess.check_output(["ip", "route", "show", "default"], text=True, timeout=2)
        m = re.search(r"default via (\d+\.\d+\.\d+\.\d+)", out)
        if m:
            router_ip = m.group(1)
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    return router_ip, local_ip


def ping_host(ip):
    try:
        out = subprocess.check_output(["ping", "-c", "1", "-W", "1", ip], text=True, stderr=subprocess.DEVNULL, timeout=2.5)
        m = re.search(r"time[=<]([\d.]+)\s*ms", out)
        return True, (int(round(float(m.group(1)))) if m else 1)
    except Exception:
        return False, -1


def check_port(ip, port, timeout=0.6):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    except Exception:
        return False
    finally:
        s.close()


def probe_ip(ip, ports):
    if not re.match(r"^\d{1,3}(\.\d{1,3}){3}$", ip or ""):
        return None
    ping_ok, ms = ping_host(ip)
    open_ports = [p for p in ports if check_port(ip, p, 0.5)]
    return {"online": ping_ok or bool(open_ports), "ping_ok": ping_ok, "ms": ms, "ports": open_ports}


def onvif_discover():
    found = set()
    probe = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
        'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
        'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
        'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
        '<e:Header><w:MessageID>uuid:12345678-1234-1234-1234-123456789abc</w:MessageID>'
        '<w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04/discovery</w:To>'
        '<w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>'
        '<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>'
    ).encode("utf-8")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.settimeout(1.2)
    try:
        sock.sendto(probe, ("239.255.255.250", 3702))
        t_end = time.time() + 1.5
        while time.time() < t_end:
            try:
                _, addr = sock.recvfrom(4096)
                found.add(addr[0])
            except socket.timeout:
                break
    except Exception:
        pass
    finally:
        sock.close()
    return found


def signal_text(ms):
    if ms < 0:
        return "เชื่อมต่อได้"
    if ms <= 5:
        return f"สัญญาณดีมาก ({ms} ms)"
    if ms <= 25:
        return f"สัญญาณปกติ ({ms} ms)"
    return f"สัญญาณค่อนข้างช้า ({ms} ms)"


def get_tailscale_ip():
    for exe in ("tailscale", "/usr/bin/tailscale", "/usr/local/bin/tailscale"):
        try:
            out = subprocess.check_output([exe, "ip", "-4"], text=True, stderr=subprocess.DEVNULL, timeout=2)
            ip = out.strip().splitlines()[0].strip()
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip):
                return ip
        except Exception:
            continue
    return ""


def build_rtsp_url(cam):
    ip = (cam.get("Ip") or "").strip()
    user = (cam.get("User") or "").strip()
    pw = cam.get("Pass") or ""
    path = (cam.get("Path") or "stream1").strip().lstrip("/")
    if user:
        u = urllib.parse.quote(user, safe="")
        auth = f"{u}:{urllib.parse.quote(pw, safe='')}@" if pw else f"{u}@"
    else:
        auth = ""
    return f"rtsp://{auth}{ip}:554/{path}"


class CctvLinuxApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.workers = {}
        self.worker_modes = {}
        self.mobile_proc = None
        self.log_pos = {}
        self.prev_state = {}
        self.busy = False
        self.cards = []
        self.latest_release = None
        self.theme_name = "dark" if self.cfg.get("DesktopTheme") == "dark" else "light"
        self.pal = THEMES[self.theme_name]

        self.title(f"CCTV & Router Monitor v{APP_VERSION} (Linux) — ระบบตรวจจับคน บันทึก 24 ชม. และดูผ่านมือถือ")
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.compact = sh <= 820
        win_w = min(1140, max(960, sw - 40))
        win_h = min(750, max(540, sh - 84))
        pos_x = max(0, (sw - win_w) // 2)
        pos_y = max(0, (sh - win_h - 40) // 2)
        self.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
        self.minsize(920, 520)
        self.configure(bg=self.pal["bg"])

        icon_png = os.path.join(SCRIPT_DIR, "app.png")
        if os.path.exists(icon_png):
            try:
                self._icon = tk.PhotoImage(file=icon_png)
                self.iconphoto(True, self._icon)
            except Exception:
                pass

        self.f_title = ("Sans", 13 if self.compact else 15, "bold")
        self.f_card = ("Sans", 11 if self.compact else 12, "bold")
        self.f_bold = ("Sans", 9 if self.compact else 10, "bold")
        self.f_norm = ("Sans", 9 if self.compact else 10)
        self.f_status = ("Sans", 10 if self.compact else 11, "bold")
        self.f_mono = ("Monospace", 10)

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.log(f"เปิดระบบ CCTV & Router Monitor v{APP_VERSION} (Linux) แล้ว — กำลังตรวจเราเตอร์และค้นหากล้องอัตโนมัติ...")
        self.after(300, self.refresh_all_async)
        self.after(600, self.start_mobile_server)
        self.after(1200, self.auto_discover_async)
        self.after(1500, self._poll_logs)
        self.after(1800, self._auto_start_continuous)
        self.after(2600, self._check_update_silent)
        self.after(10000, self._periodic_refresh)

    def _copy_to_clipboard(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()

    def _bind_copy_menu(self, widget, get_all_fn=None):
        menu = tk.Menu(widget, tearoff=0)

        def _copy_sel():
            try:
                sel = widget.selection_get()
            except Exception:
                sel = get_all_fn() if get_all_fn else ""
            if sel:
                self._copy_to_clipboard(sel)

        def _select_all():
            if isinstance(widget, tk.Entry):
                widget.selection_range(0, "end")
                widget.icursor("end")
            elif isinstance(widget, tk.Text):
                widget.tag_add("sel", "1.0", "end")

        menu.add_command(label="คัดลอก", command=_copy_sel)
        if get_all_fn:
            menu.add_command(label="คัดลอกทั้งหมด", command=lambda: self._copy_to_clipboard(get_all_fn()))
        menu.add_command(label="เลือกทั้งหมด", command=_select_all)

        def _popup(ev):
            try:
                menu.tk_popup(ev.x_root, ev.y_root)
            finally:
                menu.grab_release()

        widget.bind("<Button-3>", _popup)

    def _make_selectable_field(self, parent, text, font, fg, bg):
        var = tk.StringVar(value=text)
        ent = tk.Entry(
            parent,
            textvariable=var,
            font=font,
            fg=fg,
            bg=bg,
            readonlybackground=bg,
            relief="flat",
            bd=0,
            highlightthickness=0,
            state="readonly",
            selectbackground="#BFDBFE",
            selectforeground=COL_TEXT,
            cursor="xterm",
        )
        self._bind_copy_menu(ent, get_all_fn=var.get)
        return ent, var

    def _hover_shift(self, hex_c):
        try:
            h = hex_c.lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            d = -16 if (0.299 * r + 0.587 * g + 0.114 * b) > 140 else 18
            return f"#{max(0, min(255, r + d)):02x}{max(0, min(255, g + d)):02x}{max(0, min(255, b + d)):02x}"
        except Exception:
            return hex_c

    def _bind_hover(self, btn, base_bg):
        hov = self._hover_shift(base_bg)
        btn._base_bg = base_bg
        btn.configure(activebackground=hov, activeforeground=btn.cget("fg"))
        btn.bind("<Enter>", lambda _e, b=btn: str(b.cget("state")) != "disabled" and b.configure(bg=self._hover_shift(getattr(b, "_base_bg", base_bg))))
        btn.bind("<Leave>", lambda _e, b=btn: str(b.cget("state")) != "disabled" and b.configure(bg=getattr(b, "_base_bg", base_bg)))

    def _set_btn_colors(self, btn, bg, fg):
        btn._base_bg = bg
        btn.configure(bg=bg, fg=fg, activebackground=self._hover_shift(bg), activeforeground=fg)

    def _build_ui(self):
        p = self.pal
        pad_y = 8 if self.compact else 12
        btn_py = 6 if self.compact else 8
        # Header (UX/UI Pro Max Branded Security Bar: Forest Emerald Dark / Sky Blue Light)
        self.hdr = tk.Frame(self, bg=p["head"], height=(66 if self.compact else 78), padx=16, pady=(8 if self.compact else 12))
        self.hdr.pack(fill="x")
        self.hdr.pack_propagate(False)
        self.hdr_div = tk.Frame(self, bg=p["border"], height=2)
        self.hdr_div.pack(fill="x")

        self.hdr_left = tk.Frame(self.hdr, bg=p["head"])
        self.hdr_left.pack(side="left", fill="y")
        self.lbl_title = tk.Label(self.hdr_left, text=f"ระบบกล้องวงจรปิดและเราเตอร์ (Linux v{APP_VERSION})", font=self.f_title, bg=p["head"], fg=p["head_ink"])
        self.lbl_title.pack(anchor="w")
        self.lbl_sub = tk.Label(self.hdr_left, text="กำลังตรวจสอบสถานะ...", font=self.f_norm, bg=p["head"], fg=p["head_sub"])
        self.lbl_sub.pack(anchor="w")

        self.hdr_btns = tk.Frame(self.hdr, bg=p["head"])
        self.hdr_btns.pack(side="right")
        self.btn_scan = tk.Button(self.hdr_btns, text="ค้นหากล้อง", command=self.auto_discover_async, bg=p["head_pri_bg"], fg=p["head_pri_fg"], font=self.f_bold, relief="flat", bd=0, padx=11, pady=btn_py, cursor="hand2")
        self.btn_scan.pack(side="left", padx=3)
        self.btn_mobile = tk.Button(self.hdr_btns, text="เปิดดูบนมือถือ", command=self.open_mobile_dialog, bg=p["amber"], fg=p["amber_fg"], font=self.f_bold, relief="flat", bd=0, padx=11, pady=btn_py, cursor="hand2")
        self.btn_mobile.pack(side="left", padx=3)
        self.btn_tg = tk.Button(self.hdr_btns, text="Telegram", command=self.open_telegram_dialog, bg=p["head_btn_bg"], fg=p["head_btn_fg"], font=self.f_bold, relief="flat", bd=0, padx=10, pady=btn_py, cursor="hand2")
        self.btn_tg.pack(side="left", padx=3)
        self.btn_rec = tk.Button(self.hdr_btns, text="ไฟล์ที่บันทึก", command=self.open_rec_dialog, bg=p["head_btn_bg"], fg=p["head_btn_fg"], font=self.f_norm, relief="flat", bd=0, padx=9, pady=btn_py, cursor="hand2")
        self.btn_rec.pack(side="left", padx=3)
        self.btn_vpn = tk.Button(self.hdr_btns, text="VPN / 24 ชม.", command=self.open_vpn_dialog, bg=p["head_btn_bg"], fg=p["head_btn_fg"], font=self.f_norm, relief="flat", bd=0, padx=9, pady=btn_py, cursor="hand2")
        self.btn_vpn.pack(side="left", padx=3)
        self.btn_theme = tk.Button(self.hdr_btns, text=("โหมดสว่าง" if self.theme_name == "dark" else "โหมดมืด"), command=self.toggle_theme, bg=p["head_btn_bg"], fg=p["head_btn_fg"], font=self.f_bold, relief="flat", bd=0, padx=9, pady=btn_py, cursor="hand2")
        self.btn_theme.pack(side="left", padx=3)
        self.btn_help = tk.Button(self.hdr_btns, text="คู่มือ", command=self.open_help_dialog, bg=p["head_btn_bg"], fg=p["head_btn_fg"], font=self.f_bold, relief="flat", bd=0, padx=9, pady=btn_py, cursor="hand2")
        self.btn_help.pack(side="left", padx=3)
        for b in (self.btn_scan, self.btn_mobile, self.btn_tg, self.btn_rec, self.btn_vpn, self.btn_theme, self.btn_help):
            self._bind_hover(b, b.cget("bg"))

        self.body = tk.Frame(self, bg=p["bg"], padx=14, pady=pad_y)
        self.body.pack(fill="both", expand=True)

        # Router banner (top)
        self.rframe = tk.Frame(self.body, bg=p["card"], highlightthickness=1, highlightbackground=p["border"])
        self.rframe.pack(side="top", fill="x", pady=(0, 8 if self.compact else 10))
        self.r_strip = tk.Frame(self.rframe, bg=p["gray"], width=6)
        self.r_strip.pack(side="left", fill="y")
        self.rmid = tk.Frame(self.rframe, bg=p["card"], padx=12, pady=(7 if self.compact else 10))
        self.rmid.pack(side="left", fill="both", expand=True)
        self.rtop = tk.Frame(self.rmid, bg=p["card"])
        self.rtop.pack(fill="x")
        self.r_title_lbl = tk.Label(self.rtop, text="เราเตอร์หลัก (Router)", font=self.f_card, bg=p["card"], fg=p["text"])
        self.r_title_lbl.pack(side="left")
        self.r_pill = tk.Label(self.rtop, text="● กำลังเช็ก", font=self.f_bold, bg=p["gray_bg"], fg=p["sub"], padx=10, pady=2)
        self.r_pill.pack(side="left", padx=10)
        self.r_info, self.r_info_var = self._make_selectable_field(self.rmid, "กำลังตรวจสอบการเชื่อมต่อเราเตอร์...", self.f_norm, p["sub"], p["card"])
        self.r_info.pack(fill="x", pady=(3, 0))
        self.btn_router = tk.Button(self.rframe, text="เปิดหน้าเราเตอร์", command=self.open_router_web, bg=p["sec_bg"], fg=p["sec_fg"], font=self.f_bold, relief="flat", bd=0, padx=12, pady=btn_py, cursor="hand2")
        self.btn_router.pack(side="right", padx=12)
        self._bind_hover(self.btn_router, p["sec_bg"])

        # Big readable status log — pack at BOTTOM BEFORE grid so it is NEVER clipped on small screens
        self.log_wrap = tk.Frame(self.body, bg=p["log_bg"], highlightthickness=1, highlightbackground=p["border"])
        self.log_wrap.pack(side="bottom", fill="x")
        self.txt_log = tk.Text(
            self.log_wrap,
            height=(4 if self.compact else 5),
            bg=p["log_bg"],
            fg=p["log_fg"],
            font=self.f_status,
            relief="flat",
            padx=10,
            pady=6,
            state="disabled",
            wrap="word",
            selectbackground=p["primary"],
            selectforeground=p["primary_fg"],
        )
        sb = tk.Scrollbar(self.log_wrap, command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self._bind_copy_menu(self.txt_log, get_all_fn=lambda: self.txt_log.get("1.0", "end-1c"))

        self.shdr = tk.Frame(self.body, bg=p["bg"])
        self.shdr.pack(side="bottom", fill="x", pady=(7, 4))
        self.lbl_log_hdr = tk.Label(self.shdr, text="สถานะการทำงานล่าสุด (เฝ้าระวังอัตโนมัติทุก 10 วินาที • คลุมดำคัดลอกได้)", font=self.f_bold, bg=p["bg"], fg=p["text"])
        self.lbl_log_hdr.pack(side="left")
        self.btn_update = tk.Button(
            self.shdr,
            text=f"อัปเดตอัตโนมัติ (v{APP_VERSION})",
            command=lambda: self.open_update_dialog(auto_countdown=False),
            bg=p["green"],
            fg=p["green_fg"],
            font=self.f_bold,
            relief="flat",
            bd=0,
            padx=12,
            pady=4,
            cursor="hand2",
        )
        self.btn_update.pack(side="right")
        self._bind_hover(self.btn_update, p["green"])

        # 2x2 camera cards (fills remaining center area cleanly)
        self.grid_wrap = tk.Frame(self.body, bg=p["bg"])
        self.grid_wrap.pack(side="top", fill="both", expand=True)
        self.grid_wrap.columnconfigure(0, weight=1)
        self.grid_wrap.columnconfigure(1, weight=1)
        self.grid_wrap.rowconfigure(0, weight=1)
        self.grid_wrap.rowconfigure(1, weight=1)

        card_gap = 6 if self.compact else 8
        card_py = 8 if self.compact else 12
        for i in range(4):
            r, c = divmod(i, 2)
            card = tk.Frame(self.grid_wrap, bg=p["card"], highlightthickness=1, highlightbackground=p["border"])
            card.grid(row=r, column=c, sticky="nsew", padx=(0 if c == 0 else card_gap, card_gap if c == 0 else 0), pady=(0 if r == 0 else card_gap, card_gap if r == 0 else 0))
            strip = tk.Frame(card, bg=p["gray"], height=5)
            strip.pack(fill="x")
            inner = tk.Frame(card, bg=p["card"], padx=14, pady=card_py)
            inner.pack(fill="both", expand=True)
            top = tk.Frame(inner, bg=p["card"])
            top.pack(fill="x")
            lbl_name = tk.Label(top, text=self.cfg["Cameras"][i]["Name"], font=self.f_card, bg=p["card"], fg=p["text"])
            lbl_name.pack(side="left")
            pill = tk.Label(top, text="● รอเช็ก", font=self.f_bold, bg=p["gray_bg"], fg=p["sub"], padx=10, pady=2)
            pill.pack(side="right")

            lbl_info, info_var = self._make_selectable_field(inner, "กำลังตรวจสอบ...", self.f_norm, p["text"], p["card"])
            lbl_info.pack(fill="x", pady=(6, 2))
            lbl_hint = tk.Label(inner, text="", font=self.f_norm, bg=p["card"], fg=p["sub"])
            lbl_hint.pack(anchor="w")

            brow = tk.Frame(inner, bg=p["card"])
            brow.pack(fill="x", side="bottom", pady=(6, 0))
            b_live = tk.Button(brow, text="ดูภาพสด", command=lambda idx=i: self.open_live(idx), bg=p["primary"], fg=p["primary_fg"], font=self.f_bold, relief="flat", bd=0, padx=12, pady=btn_py, cursor="hand2")
            b_live.pack(side="left", fill="x", expand=True, padx=(0, 6))
            b_ai = tk.Button(brow, text="ตรวจจับคน", command=lambda idx=i: self.toggle_ai(idx), bg=p["green"], fg=p["green_fg"], font=self.f_bold, relief="flat", bd=0, padx=12, pady=btn_py, cursor="hand2")
            b_ai.pack(side="left", fill="x", expand=True, padx=(0, 6))
            b_edit = tk.Button(brow, text="ตั้งค่า", command=lambda idx=i: self.open_cam_dialog(idx), bg=p["sec_bg"], fg=p["sec_fg"], font=self.f_bold, relief="flat", bd=0, padx=11, pady=btn_py, cursor="hand2")
            b_edit.pack(side="left")
            for b in (b_live, b_ai, b_edit):
                self._bind_hover(b, b.cget("bg"))

            self.cards.append({"card": card, "inner": inner, "top": top, "brow": brow, "strip": strip, "name": lbl_name, "pill": pill, "info": lbl_info, "info_var": info_var, "hint": lbl_hint, "live": b_live, "ai": b_ai, "edit": b_edit})

    def toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.pal = THEMES[self.theme_name]
        self.cfg["DesktopTheme"] = self.theme_name
        save_config(self.cfg)
        self._apply_theme_widgets()
        self.log("เปลี่ยนธีมหน้าจอเป็น: " + ("โหมดกลางคืน (สีเขียวเข้มถนอมสายตา)" if self.theme_name == "dark" else "โหมดสว่าง (สีฟ้าคมชัด)"))
        self.refresh_all_async()

    def _apply_theme_widgets(self):
        p = self.pal
        self.configure(bg=p["bg"])
        self.hdr.configure(bg=p["head"])
        self.hdr_div.configure(bg=p["border"])
        self.hdr_left.configure(bg=p["head"])
        self.hdr_btns.configure(bg=p["head"])
        self.lbl_title.configure(bg=p["head"], fg=p["head_ink"])
        self.lbl_sub.configure(bg=p["head"], fg=p["head_sub"])
        self._set_btn_colors(self.btn_scan, p["head_pri_bg"], p["head_pri_fg"])
        self._set_btn_colors(self.btn_mobile, p["amber"], p["amber_fg"])
        for b in (self.btn_tg, self.btn_rec, self.btn_vpn, self.btn_theme, self.btn_help):
            self._set_btn_colors(b, p["head_btn_bg"], p["head_btn_fg"])
        self.btn_theme.configure(text=("โหมดสว่าง" if self.theme_name == "dark" else "โหมดมืด"))

        self.body.configure(bg=p["bg"])
        self.grid_wrap.configure(bg=p["bg"])
        self.rframe.configure(bg=p["card"], highlightbackground=p["border"])
        self.rmid.configure(bg=p["card"])
        self.rtop.configure(bg=p["card"])
        self.r_title_lbl.configure(bg=p["card"], fg=p["text"])
        self.r_info.configure(bg=p["card"], readonlybackground=p["card"], fg=p["sub"])
        self._set_btn_colors(self.btn_router, p["sec_bg"], p["sec_fg"])

        self.shdr.configure(bg=p["bg"])
        self.lbl_log_hdr.configure(bg=p["bg"], fg=p["text"])
        self._set_btn_colors(self.btn_update, p["green"], p["green_fg"])
        self.log_wrap.configure(bg=p["log_bg"], highlightbackground=p["border"])
        self.txt_log.configure(bg=p["log_bg"], fg=p["log_fg"])

        for ui in self.cards:
            ui["card"].configure(bg=p["card"], highlightbackground=p["border"])
            ui["inner"].configure(bg=p["card"])
            ui["top"].configure(bg=p["card"])
            ui["brow"].configure(bg=p["card"])
            ui["name"].configure(bg=p["card"], fg=p["text"])
            ui["info"].configure(bg=p["card"], readonlybackground=p["card"])
            ui["hint"].configure(bg=p["card"])
            self._set_btn_colors(ui["edit"], p["sec_bg"], p["sec_fg"])

    def log(self, msg):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self._append_raw(f"[{ts}]  {msg}")

    def _append_raw(self, line):
        def _do():
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", line + "\n")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")
        self.after(0, _do)

    def _is_running(self, idx):
        p = self.workers.get(idx)
        return p is not None and p.poll() is None

    def _periodic_refresh(self):
        self.refresh_all_async()
        self.after(10000, self._periodic_refresh)

    def refresh_all_async(self):
        if self.busy:
            return
        threading.Thread(target=self._refresh_worker, daemon=True).start()

    def _refresh_worker(self):
        self.busy = True
        try:
            gw, local_ip = detect_router_and_local_ip()
            if gw:
                self.cfg["RouterIp"] = gw
            r_ip = self.cfg.get("RouterIp", "192.168.0.1")
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                f_router = ex.submit(probe_ip, r_ip, (80, 443))
                f_cams = [ex.submit(probe_ip, c.get("Ip", ""), (554, 8899, 80, 8000, 37777, 34567)) for c in self.cfg["Cameras"]]
                r_res = f_router.result()
                c_res = [f.result() for f in f_cams]
            self.after(0, lambda: self._apply_status(r_ip, local_ip, r_res, c_res))
        finally:
            self.busy = False

    def _apply_status(self, r_ip, local_ip, r_res, c_res):
        p = self.pal
        if r_res and r_res["online"]:
            self.r_strip.configure(bg=p["green"])
            self.r_pill.configure(text="● ออนไลน์", bg=p["green_bg"], fg=p["green_txt"])
            self.r_info_var.set(f"IP {r_ip}  •  {signal_text(r_res['ms'])}  •  เครื่องนี้: {local_ip or '-'}")
            self.r_info.configure(fg=p["sub"])
        else:
            self.r_strip.configure(bg=p["red"])
            self.r_pill.configure(text="● ออฟไลน์", bg=p["red_bg"], fg=p["red_txt"])
            self.r_info_var.set(f"ติดต่อเราเตอร์ {r_ip} ไม่ได้ — เช็กสาย LAN หรือ Wi-Fi")
            self.r_info.configure(fg=p["red_txt"])

        online_cnt = 0
        ai_cnt = 0
        rec_cnt = 0
        for i, res in enumerate(c_res):
            cam = self.cfg["Cameras"][i]
            ui = self.cards[i]
            ui["name"].configure(text=cam.get("Name") or f"กล้อง {i + 1}")
            running = self._is_running(i)
            wmode = self.worker_modes.get(i, "") if running else ""
            ai_running = running and wmode == "watch"
            rec_only = running and wmode == "record"
            cont_on = bool(cam.get("ContinuousRecord", False))
            if ai_running:
                ai_cnt += 1
            if rec_only or (ai_running and cont_on):
                rec_cnt += 1
            if not cam.get("Ip"):
                ui["strip"].configure(bg=p["gray"])
                ui["pill"].configure(text="● รอเชื่อมต่อ", bg=p["gray_bg"], fg=p["sub"])
                ui["info_var"].set("ยังไม่ได้เชื่อมกล้องในช่องนี้")
                ui["info"].configure(fg=p["sub"])
                ui["hint"].configure(text="เสียบปลั๊กและต่อสาย LAN เข้าเราเตอร์ ระบบจะเจอให้อัตโนมัติ", fg=p["sub"])
                ui["live"].configure(state="disabled")
                self._set_btn_colors(ui["live"], p["gray_bg"], p["sub"])
                ui["ai"].configure(state="disabled", text="ตรวจจับคน")
                self._set_btn_colors(ui["ai"], p["gray_bg"], p["sub"])
                continue
            ui["live"].configure(state="normal")
            self._set_btn_colors(ui["live"], p["primary"], p["primary_fg"])
            ui["ai"].configure(state="normal", text=("หยุดตรวจจับ" if ai_running else "ตรวจจับคน"))
            if ai_running:
                self._set_btn_colors(ui["ai"], p["red"], "#FFFFFF")
            else:
                self._set_btn_colors(ui["ai"], p["green"], p["green_fg"])
            if res and res["online"]:
                online_cnt += 1
                ui["strip"].configure(bg=p["green"])
                ui["pill"].configure(text="● ออนไลน์", bg=p["green_bg"], fg=p["green_txt"])
                ui["info_var"].set(f"IP: {cam['Ip']}  •  {signal_text(res['ms'])}")
                ui["info"].configure(fg=p["text"])
                if ai_running and cont_on:
                    hint_txt, hint_fg = "กำลังตรวจจับคน + บันทึกต่อเนื่องทุก 10 นาที", p["amber"]
                elif ai_running:
                    hint_txt, hint_fg = "กำลังตรวจจับคน + บันทึกเหตุการณ์อัตโนมัติ", p["amber"]
                elif rec_only:
                    hint_txt, hint_fg = "กำลังบันทึกตลอด 24 ชม. (แบ่งไฟล์ทุก 10 นาที)", p["teal"]
                else:
                    hint_txt, hint_fg = "พร้อมดูภาพสด และตรวจจับคน AI", p["green_txt"]
                ui["hint"].configure(text=hint_txt, fg=hint_fg)
            else:
                ui["strip"].configure(bg=p["red"])
                ui["pill"].configure(text="● ออฟไลน์", bg=p["red_bg"], fg=p["red_txt"])
                ui["info_var"].set(f"IP: {cam['Ip']}  •  ไม่พบสัญญาณ")
                ui["info"].configure(fg=p["red_txt"])
                ui["hint"].configure(text="เช็กปลั๊กไฟกล้อง หรือสาย LAN", fg=p["sub"])

        r_txt = "เราเตอร์ปกติ" if (r_res and r_res["online"]) else "เราเตอร์ออฟไลน์"
        tg = self.cfg.get("Telegram", {})
        tg_txt = "Telegram พร้อม" if (tg.get("BotToken") and tg.get("ChatId")) else "ยังไม่ตั้ง Telegram"
        rec_txt = f" • บันทึก 24 ชม. {rec_cnt} ตัว" if rec_cnt else ""
        self.lbl_sub.configure(text=f"{r_txt} • กล้องออนไลน์ {online_cnt}/4 • AI {ai_cnt} ตัว{rec_txt} • {tg_txt}")

    def auto_discover_async(self):
        if self.busy:
            return
        self.btn_scan.configure(state="disabled", text="กำลังค้นหา...")
        threading.Thread(target=self._discover_worker, daemon=True).start()

    def _discover_worker(self):
        self.busy = True
        try:
            gw, local_ip = detect_router_and_local_ip()
            if gw:
                self.cfg["RouterIp"] = gw
            ref = gw or local_ip or self.cfg.get("RouterIp", "192.168.0.1")
            prefix = ".".join(ref.split(".")[:3])
            self.log(f"กำลังค้นหากล้องในวง {prefix}.1-254 และ ONVIF อัตโนมัติ...")

            alive = set(onvif_discover())
            with concurrent.futures.ThreadPoolExecutor(max_workers=64) as ex:
                futs = {ex.submit(ping_host, f"{prefix}.{i}"): f"{prefix}.{i}" for i in range(1, 255)}
                for fut, ip in futs.items():
                    ok, _ = fut.result()
                    if ok:
                        alive.add(ip)

            alive.discard(local_ip)
            alive.discard(self.cfg.get("RouterIp", ""))
            found_cams = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
                futs = {ex.submit(probe_ip, ip, CAM_HINT_PORTS): ip for ip in sorted(alive, key=lambda x: int(x.split(".")[-1]))}
                for fut, ip in futs.items():
                    r = fut.result()
                    if r and r["ports"]:
                        found_cams.append(ip)

            existing = {c.get("Ip") for c in self.cfg["Cameras"] if c.get("Ip")}
            added = 0
            for ip in found_cams:
                if ip in existing:
                    continue
                for c in self.cfg["Cameras"]:
                    if not c.get("Ip"):
                        c["Ip"] = ip
                        existing.add(ip)
                        added += 1
                        self.log(f"เพิ่มกล้องใหม่อัตโนมัติ: {ip} -> {c['Name']}")
                        break
            if added:
                save_config(self.cfg)
            self.log(f"ค้นหาเสร็จแล้ว: เจอกล้อง {len(found_cams)} ตัว (เพิ่มใหม่อัตโนมัติ {added} ตัว)")
        finally:
            self.busy = False
            self.after(0, lambda: self.btn_scan.configure(state="normal", text="ค้นหากล้อง"))
            self.after(100, self.refresh_all_async)

    def start_mobile_server(self):
        if self.mobile_proc is not None and self.mobile_proc.poll() is None:
            return
        if check_port("127.0.0.1", 8088, 0.3):
            return
        if not os.path.exists(MOBILE_PY):
            return
        try:
            self.mobile_proc = subprocess.Popen(
                [PYTHON_BIN, MOBILE_PY, "--port", "8088"],
                cwd=SCRIPT_DIR,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _, lan = detect_router_and_local_ip()
            if lan:
                self.log(f"เปิดเซิร์ฟเวอร์ดูผ่านมือถือพร้อมแล้ว: http://{lan}:8088/")
        except Exception as ex:
            self.log(f"เปิดเซิร์ฟเวอร์ดูผ่านมือถือไม่สำเร็จ: {ex}")

    def _stop_worker(self, idx, wait=False):
        p = self.workers.get(idx)
        self.workers[idx] = None
        self.worker_modes.pop(idx, None)
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass
            if wait:
                try:
                    p.wait(timeout=3.5)
                except Exception:
                    try:
                        p.kill()
                    except Exception:
                        pass
            else:
                def _reap(proc):
                    try:
                        proc.wait(timeout=5.0)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                threading.Thread(target=_reap, args=(p,), daemon=True).start()

    def _start_worker(self, idx, mode):
        save_config(self.cfg)
        log_file = os.path.join(LOG_DIR, f"cam{idx + 1}.log")
        open(log_file, "w", encoding="utf-8").close()
        self.log_pos[idx] = 0
        cmd = [PYTHON_BIN, WORKER_PY, "--config", CONFIG_PATH, "--cam", str(idx), "--mode", mode, "--seg-sec", "600", "--log", log_file]
        if mode == "record":
            cmd.append("--continuous")
        self.workers[idx] = subprocess.Popen(cmd, cwd=SCRIPT_DIR)
        self.worker_modes[idx] = mode

    def _auto_start_continuous(self):
        started = 0
        for idx, cam in enumerate(self.cfg.get("Cameras", [])):
            if cam.get("Ip") and cam.get("ContinuousRecord") and not self._is_running(idx):
                self._start_worker(idx, "record")
                started += 1
        if started:
            self.log(f"เริ่มบันทึกตลอด 24 ชม. อัตโนมัติ (แบ่งไฟล์ทุก 10 นาที) จำนวน {started} กล้อง")
            self.refresh_all_async()

    def open_live(self, idx):
        save_config(self.cfg)
        cam = self.cfg["Cameras"][idx]
        vlc = shutil.which("vlc")
        if vlc:
            rtsp = build_rtsp_url(cam)
            self.log(f"เปิดภาพสดผ่าน VLC: {cam['Name']}")
            subprocess.Popen([vlc, "--rtsp-tcp", "--network-caching=300", rtsp], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        self.log(f"เปิดหน้าต่างภาพสด {cam['Name']} (กด Q เพื่อปิดหน้าต่างภาพ)")
        subprocess.Popen([PYTHON_BIN, WORKER_PY, "--config", CONFIG_PATH, "--cam", str(idx), "--mode", "live"], cwd=SCRIPT_DIR)

    def toggle_ai(self, idx):
        cam = self.cfg["Cameras"][idx]
        running = self._is_running(idx)
        wmode = self.worker_modes.get(idx, "") if running else ""
        if running and wmode == "watch":
            self._stop_worker(idx, wait=False)
            self.log(f"หยุดตรวจจับคนของ {cam['Name']} แล้ว (กำลังบันทึกไฟล์วิดีโอช่วงสุดท้ายให้สมบูรณ์)")
            if cam.get("ContinuousRecord") and cam.get("Ip"):
                self.after(600, lambda i=idx: (not self._is_running(i)) and self._start_worker(i, "record"))
                self.log(f"{cam['Name']}: คงโหมดบันทึกตลอด 24 ชม. (แบ่งไฟล์ทุก 10 นาที) ทำงานต่อ")
            self.refresh_all_async()
            return
        if running and wmode == "record":
            self._stop_worker(idx, wait=False)
        self._start_worker(idx, "watch")
        if cam.get("ContinuousRecord"):
            self.log(f"เริ่มตรวจจับคน + บันทึกตลอด 24 ชม. (แบ่งไฟล์ทุก 10 นาที): {cam['Name']}...")
        else:
            self.log(f"เริ่มตรวจจับคน + บันทึกวิดีโอ: {cam['Name']}...")
        self.refresh_all_async()

    def _poll_logs(self):
        for i in range(4):
            lf = os.path.join(LOG_DIR, f"cam{i + 1}.log")
            if os.path.exists(lf):
                try:
                    with open(lf, "rb") as f:
                        data = f.read()
                    pos = self.log_pos.get(i, 0)
                    if len(data) > pos:
                        self.log_pos[i] = len(data)
                        for line in data[pos:].decode("utf-8", errors="replace").splitlines():
                            if line.strip():
                                self._append_raw(line)
                except Exception:
                    pass
        self.after(1200, self._poll_logs)

    def open_rec_dialog(self):
        d = tk.Toplevel(self)
        d.title("ไฟล์ที่บันทึก และตำแหน่งจัดเก็บ")
        d.geometry("620x300")
        d.configure(bg=COL_WHITE)
        d.transient(self)
        d.grab_set()

        def _open_now():
            p = (self.cfg.get("RecordDir") or "").strip() or REC_DIR
            os.makedirs(p, exist_ok=True)
            subprocess.Popen(["xdg-open", p])

        tk.Button(d, text="เปิดโฟลเดอร์ดูภาพและคลิปที่บันทึกไว้ตอนนี้", command=_open_now, bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=14, pady=10, cursor="hand2").pack(fill="x", padx=20, pady=(16, 12))
        tk.Label(d, text="ตำแหน่งโฟลเดอร์ที่ใช้เก็บไฟล์บันทึก (แยกอัตโนมัติ: แจ้งเตือนตรวจพบคน / บันทึกตลอดเวลา):", bg=COL_WHITE, fg=COL_TEXT, font=self.f_bold).pack(anchor="w", padx=20)
        rf = tk.Frame(d, bg=COL_WHITE, padx=20)
        rf.pack(fill="x", pady=8)
        e_rec = tk.Entry(rf, font=self.f_norm)
        e_rec.insert(0, (self.cfg.get("RecordDir") or "").strip() or REC_DIR)
        e_rec.pack(side="left", fill="x", expand=True)

        kf = tk.Frame(d, bg=COL_WHITE, padx=20)
        kf.pack(fill="x", pady=6)
        tk.Label(kf, text="ลบไฟล์เก่าอัตโนมัติ (วัน, 0 = เก็บตลอด):", bg=COL_WHITE, fg=COL_TEXT, font=self.f_norm).pack(side="left")
        e_days = tk.Entry(kf, font=self.f_norm, width=8)
        e_days.insert(0, str(self.cfg.get("RetentionDays", 0)))
        e_days.pack(side="left", padx=8)

        def _pick():
            chosen = filedialog.askdirectory(initialdir=e_rec.get().strip() or REC_DIR, title="เลือกโฟลเดอร์เก็บไฟล์กล้อง")
            if chosen:
                e_rec.delete(0, "end")
                e_rec.insert(0, chosen)

        def _save_rec():
            p = e_rec.get().strip()
            if p:
                os.makedirs(p, exist_ok=True)
                self.cfg["RecordDir"] = p
            try:
                self.cfg["RetentionDays"] = max(0, int(e_days.get().strip() or "0"))
            except Exception:
                self.cfg["RetentionDays"] = 0
            save_config(self.cfg)
            self.log(f"บันทึกตำแหน่งเก็บไฟล์: {self.cfg.get('RecordDir') or REC_DIR} (ลบอัตโนมัติ: {self.cfg['RetentionDays']} วัน)")
            d.destroy()

        tk.Button(rf, text="เปลี่ยนโฟลเดอร์...", command=_pick, bg=COL_TEAL, fg="white", font=self.f_bold, relief="flat", padx=10, pady=4, cursor="hand2").pack(side="left", padx=6)
        bf = tk.Frame(d, bg=COL_WHITE, padx=20)
        bf.pack(fill="x", side="bottom", pady=14)
        tk.Button(bf, text="ปิด", command=d.destroy, bg=COL_GRAY_BG, relief="flat", padx=16, pady=6).pack(side="right", padx=4)
        tk.Button(bf, text="บันทึกการตั้งค่า", command=_save_rec, bg=COL_GREEN, fg="white", font=self.f_bold, relief="flat", padx=16, pady=6).pack(side="right", padx=4)

    def open_help_dialog(self):
        html_p = os.path.join(SCRIPT_DIR, "manual.html")
        if os.path.exists(html_p):
            self.log("เปิดคู่มือแบบมีภาพประกอบ (manual.html) ในเบราว์เซอร์แล้ว")
            subprocess.Popen(["xdg-open", html_p])
            return
        messagebox.showinfo("คู่มือใช้งาน", "ไม่พบไฟล์ manual.html")

    def open_router_web(self):
        subprocess.Popen(["xdg-open", f"http://{self.cfg.get('RouterIp', '192.168.0.1')}/"])

    def open_cam_dialog(self, idx):
        cam = self.cfg["Cameras"][idx]
        d = tk.Toplevel(self)
        d.title(f"ตั้งค่า — {cam['Name']}")
        d.geometry("460x360")
        d.configure(bg=COL_WHITE)
        d.transient(self)
        d.grab_set()

        fields = {}
        for r, (lbl, key, hide) in enumerate([
            ("ชื่อกล้อง:", "Name", False),
            ("เลข IP กล้อง:", "Ip", False),
            ("ชื่อผู้ใช้กล้อง:", "User", False),
            ("รหัสผ่านกล้อง:", "Pass", True),
            ("เส้นทางภาพ (RTSP):", "Path", False),
        ]):
            tk.Label(d, text=lbl, bg=COL_WHITE, font=self.f_norm).grid(row=r, column=0, sticky="w", padx=16, pady=8)
            e = tk.Entry(d, font=self.f_norm, width=30, show=("*" if hide else ""))
            e.insert(0, str(cam.get(key, "")))
            e.grid(row=r, column=1, padx=10, pady=8)
            fields[key] = e

        var_cont = tk.BooleanVar(value=bool(cam.get("ContinuousRecord", False)))
        tk.Checkbutton(d, text="บันทึกวิดีโอต่อเนื่องตลอดเวลา (แบ่งไฟล์ทุก 10 นาที)", variable=var_cont, bg=COL_WHITE, font=self.f_norm).grid(row=5, column=0, columnspan=2, sticky="w", padx=16, pady=8)

        def _save():
            prev_cont = bool(cam.get("ContinuousRecord", False))
            for k, e in fields.items():
                cam[k] = e.get().strip() if k != "Pass" else e.get()
            cam["ContinuousRecord"] = var_cont.get()
            save_config(self.cfg)
            self.log(f"บันทึกการตั้งค่า {cam['Name']} แล้ว")
            if prev_cont != cam["ContinuousRecord"]:
                running = self._is_running(idx)
                wmode = self.worker_modes.get(idx, "") if running else ""
                if running and wmode == "watch":
                    self._stop_worker(idx, wait=False)
                    self.after(500, lambda i=idx: self._start_worker(i, "watch"))
                    self.log(f"รีสตาร์ตโหมดตรวจจับคนของ {cam['Name']} เพื่อปรับโหมดบันทึกตลอดเวลาทุก 10 นาที")
                elif running and wmode == "record" and not cam["ContinuousRecord"]:
                    self._stop_worker(idx, wait=False)
                    self.log(f"หยุดบันทึกตลอด 24 ชม. ของ {cam['Name']} แล้ว (กำลังปิดไฟล์ช่วงสุดท้ายให้สมบูรณ์)")
                elif not running and cam["ContinuousRecord"] and cam.get("Ip"):
                    self._start_worker(idx, "record")
                    self.log(f"เริ่มบันทึกตลอด 24 ชม. (แยกโฟลเดอร์ บันทึกตลอดเวลา แบ่งไฟล์ทุก 10 นาที): {cam['Name']}")
            d.destroy()
            self.refresh_all_async()

        bf = tk.Frame(d, bg=COL_WHITE)
        bf.grid(row=6, column=0, columnspan=2, pady=16)
        tk.Button(bf, text="ล้างช่องนี้", command=lambda: fields["Ip"].delete(0, "end"), bg=COL_RED_BG, fg=COL_RED, relief="flat", padx=12, pady=6).pack(side="left", padx=6)
        tk.Button(bf, text="บันทึก", command=_save, bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=18, pady=6).pack(side="left", padx=6)
        tk.Button(bf, text="ยกเลิก", command=d.destroy, bg=COL_GRAY_BG, relief="flat", padx=14, pady=6).pack(side="left", padx=6)

    def open_telegram_dialog(self):
        tg = self.cfg.setdefault("Telegram", {"BotToken": "", "ChatId": "", "CooldownSec": 30})
        d = tk.Toplevel(self)
        d.title("ตั้งค่าแจ้งเตือน Telegram")
        d.geometry("620x390")
        d.configure(bg=COL_WHITE)
        d.transient(self)
        d.grab_set()

        tk.Label(
            d,
            text="1. เปิดแอป Telegram ค้นหา @BotFather -> พิมพ์ /newbot -> ตั้งชื่อบอท\n"
                 "   คัดลอกรหัส 'HTTP API Token' (เช่น 123456:AAF...) มาวางในช่องด้านล่างนี้\n"
                 "2. กดเข้าแชตบอทที่สร้างแล้วกด Start หรือพิมพ์ทัก 1 ครั้ง\n"
                 "3. กด 'ดึง Chat ID อัตโนมัติ' แล้วกด 'ทดสอบส่งรูป+คลิป'",
            bg=COL_WHITE, fg=COL_SUB, font=self.f_norm, justify="left"
        ).pack(anchor="w", padx=18, pady=12)

        frm = tk.Frame(d, bg=COL_WHITE, padx=18)
        frm.pack(fill="x")
        tk.Label(frm, text="HTTP API Token:", bg=COL_WHITE, font=self.f_norm).grid(row=0, column=0, sticky="w", pady=6)
        e_tok = tk.Entry(frm, font=self.f_norm, width=48)
        e_tok.insert(0, str(tg.get("BotToken", "")))
        e_tok.grid(row=0, column=1, columnspan=2, sticky="ew", padx=8, pady=6)

        tk.Label(frm, text="Chat ID:", bg=COL_WHITE, font=self.f_norm).grid(row=1, column=0, sticky="w", pady=6)
        e_cid = tk.Entry(frm, font=self.f_norm, width=26)
        e_cid.insert(0, str(tg.get("ChatId", "")))
        e_cid.grid(row=1, column=1, sticky="ew", padx=8, pady=6)

        lbl_msg = tk.Label(d, text="", bg=COL_WHITE, fg=COL_BLUE, font=self.f_norm, wraplength=580, justify="left")

        def _fetch_id():
            tok = e_tok.get().strip()
            if not tok:
                lbl_msg.configure(text="กรุณาวาง Bot Token ก่อนค่ะ", fg=COL_RED)
                return
            try:
                with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/getUpdates", timeout=10) as r:
                    data = json.loads(r.read().decode("utf-8"))
                if data.get("ok") and data.get("result"):
                    last = data["result"][-1]
                    chat = (last.get("message") or last.get("my_chat_member") or {}).get("chat")
                    if chat:
                        e_cid.delete(0, "end")
                        e_cid.insert(0, str(chat["id"]))
                        lbl_msg.configure(text=f"พบ Chat ID แล้ว: {chat['id']}", fg=COL_GREEN)
                        return
                lbl_msg.configure(text="ยังไม่พบข้อความ — กด Start หรือพิมพ์ทักบอทในแอป Telegram ก่อน 1 ครั้งค่ะ", fg=COL_RED)
            except Exception as ex:
                lbl_msg.configure(text=f"เชื่อมต่อไม่ได้: {ex}", fg=COL_RED)

        tk.Button(frm, text="ดึง Chat ID อัตโนมัติ", command=_fetch_id, bg=COL_TEAL, fg="white", font=self.f_bold, relief="flat", padx=10, pady=4).grid(row=1, column=2, padx=4)

        tk.Label(frm, text="หน่วงเวลาส่งซ้ำ (วิ):", bg=COL_WHITE, font=self.f_norm).grid(row=2, column=0, sticky="w", pady=6)
        e_cool = tk.Entry(frm, font=self.f_norm, width=10)
        e_cool.insert(0, str(tg.get("CooldownSec", 30)))
        e_cool.grid(row=2, column=1, sticky="w", padx=8, pady=6)

        lbl_msg.pack(anchor="w", padx=18, pady=10)

        def _save_tg():
            tg["BotToken"] = e_tok.get().strip()
            tg["ChatId"] = e_cid.get().strip()
            try:
                tg["CooldownSec"] = max(10, int(e_cool.get().strip()))
            except Exception:
                tg["CooldownSec"] = 30
            save_config(self.cfg)
            self.log("บันทึกการตั้งค่า Telegram แล้ว")
            self.refresh_all_async()

        def _test_media():
            _save_tg()
            lbl_msg.configure(text="กำลังถ่ายภาพและอัดคลิป 5 วินาทีจากกล้อง 1 ส่งเข้า Telegram...", fg=COL_BLUE)
            def _run():
                p = subprocess.run([PYTHON_BIN, WORKER_PY, "--config", CONFIG_PATH, "--cam", "0", "--mode", "test-alert"], cwd=SCRIPT_DIR)
                if p.returncode == 0:
                    self.after(0, lambda: lbl_msg.configure(text="ส่งภาพนิ่งและคลิปวิดีโอเข้า Telegram สำเร็จ! เช็กมือถือได้เลยค่ะ", fg=COL_GREEN))
                else:
                    self.after(0, lambda: lbl_msg.configure(text="ส่งไม่สำเร็จ เช็กสถานะกล้อง 1 และ Bot Token ค่ะ", fg=COL_RED))
            threading.Thread(target=_run, daemon=True).start()

        bf = tk.Frame(d, bg=COL_WHITE, padx=18)
        bf.pack(fill="x", side="bottom", pady=14)
        tk.Button(bf, text="ทดสอบส่งรูป+คลิป", command=_test_media, bg=COL_GREEN, fg="white", font=self.f_bold, relief="flat", padx=14, pady=8).pack(side="left")
        tk.Button(bf, text="ยกเลิก", command=d.destroy, bg=COL_GRAY_BG, relief="flat", padx=14, pady=8).pack(side="right", padx=4)
        tk.Button(bf, text="บันทึก", command=lambda: (_save_tg(), d.destroy()), bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=18, pady=8).pack(side="right", padx=4)

    def open_vpn_dialog(self):
        d = tk.Toplevel(self)
        d.title("VPN เข้าบ้าน (Tailscale) และรันอัตโนมัติ 24 ชม.")
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        dw = min(780, max(620, sw - 60))
        dh = min(435, max(350, sh - 100))
        d.geometry(f"{dw}x{dh}")
        d.minsize(600, 340)
        d.configure(bg=COL_WHITE)
        d.transient(self)
        d.grab_set()

        home = os.path.expanduser("~")
        if os.path.normpath(SCRIPT_DIR) == os.path.normpath(os.path.join(home, "CCTV-Monitor")):
            cd_prefix = "cd ~/CCTV-Monitor && "
        else:
            cd_prefix = f'cd "{SCRIPT_DIR}" && '

        wrap = tk.Frame(d, bg=COL_WHITE, padx=18, pady=14)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap,
            text="คำสั่งสำหรับเครื่อง Linux (กดปุ่ม 'รันอัตโนมัติ' หรือ 'คัดลอก' ไปวางใน Terminal ได้ทันที):",
            bg=COL_WHITE,
            fg=COL_TEXT,
            font=self.f_bold,
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        lbl_copied = tk.Label(wrap, text="เคล็ดลับ: กด 'รันอัตโนมัติ' เพื่อเปิด Terminal และเริ่มรันให้ทันที (หรือคัดลอกวางด้วย Ctrl+Shift+V)", bg=COL_WHITE, fg=COL_SUB, font=self.f_norm, anchor="w")
        lbl_copied.pack(fill="x", pady=(0, 8))

        commands = [
            (
                "1. ติดตั้ง VPN เข้าบ้าน (Tailscale ฟรี ทะลุเราเตอร์ NT):",
                f"{cd_prefix}./setup-vpn.sh",
            ),
            (
                "2. รันเบื้องหลังอัตโนมัติ 24 ชม. + กันเครื่องหลับ/พับฝาไม่ดับ (systemd):",
                f"{cd_prefix}./install-service.sh",
            ),
            (
                "3. ดูสถานะการทำงานเบื้องหลัง:",
                "systemctl status cctv-monitor",
            ),
        ]

        def _make_copy_handler(cmd_text, btn_widget):
            def _do():
                self._copy_to_clipboard(cmd_text)
                lbl_copied.configure(text="คัดลอกคำสั่งแล้ว! นำไปวางใน Terminal (Ctrl+Shift+V) แล้วกด Enter ได้เลย", fg=COL_GREEN)
                btn_widget.configure(text="คัดลอกแล้ว ✓", bg=COL_GREEN)
                d.after(1800, lambda: btn_widget.winfo_exists() and btn_widget.configure(text="คัดลอก", bg=COL_BLUE))
            return _do

        def _make_run_handler(cmd_text):
            def _do():
                shell_cmd = f'{cmd_text}; echo ""; read -rp "เสร็จสิ้น — กด Enter เพื่อปิดหน้าต่างนี้..." _'
                launched = False
                for term, args in (
                    ("x-terminal-emulator", ["-e", "bash", "-lc", shell_cmd]),
                    ("gnome-terminal", ["--", "bash", "-lc", shell_cmd]),
                    ("xfce4-terminal", ["-x", "bash", "-lc", shell_cmd]),
                    ("konsole", ["-e", "bash", "-lc", shell_cmd]),
                    ("mate-terminal", ["-x", "bash", "-lc", shell_cmd]),
                    ("xterm", ["-e", "bash", "-lc", shell_cmd]),
                ):
                    if shutil.which(term):
                        try:
                            subprocess.Popen([term] + args, cwd=SCRIPT_DIR)
                            launched = True
                            break
                        except Exception:
                            continue
                if launched:
                    lbl_copied.configure(text="เปิด Terminal รันคำสั่งให้อัตโนมัติแล้ว! (ใส่รหัสผ่านเครื่องหากระบบถาม)", fg=COL_GREEN)
                    self.log(f"สั่งรันอัตโนมัติใน Terminal: {cmd_text}")
                else:
                    self._copy_to_clipboard(cmd_text)
                    lbl_copied.configure(text="ไม่พบโปรแกรม Terminal อัตโนมัติ — คัดลอกคำสั่งให้แล้ว นำไปวางได้เลย", fg=COL_BLUE)
            return _do

        for title_txt, cmd_txt in commands:
            tk.Label(wrap, text=title_txt, bg=COL_WHITE, fg=COL_TEXT, font=self.f_bold, anchor="w").pack(fill="x", pady=(6, 3))
            row = tk.Frame(wrap, bg=COL_WHITE)
            row.pack(fill="x", pady=(0, 4))

            var = tk.StringVar(value=cmd_txt)
            ent = tk.Entry(
                row,
                textvariable=var,
                font=self.f_mono,
                fg="#A7F3D0",
                bg="#0F172A",
                readonlybackground="#0F172A",
                selectbackground="#2563EB",
                selectforeground="#FFFFFF",
                relief="flat",
                bd=6,
                highlightthickness=1,
                highlightbackground="#334155",
                state="readonly",
                cursor="xterm",
            )
            ent.pack(side="left", fill="x", expand=True)
            self._bind_copy_menu(ent, get_all_fn=var.get)

            btn_run = tk.Button(row, text="รันอัตโนมัติ", bg=COL_GREEN, fg="white", font=self.f_bold, relief="flat", padx=11, pady=6, cursor="hand2")
            btn_run.configure(command=_make_run_handler(cmd_txt))
            btn_run.pack(side="left", padx=(8, 0))

            btn_cp = tk.Button(row, text="คัดลอก", bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=11, pady=6, cursor="hand2")
            btn_cp.configure(command=_make_copy_handler(cmd_txt, btn_cp))
            btn_cp.pack(side="left", padx=(6, 0))

        tk.Label(
            wrap,
            text="หมายเหตุ: ข้อ 2 จะปิดโหมด Sleep/พับฝาและรันเบื้องหลังอัตโนมัติเมื่อเปิดเครื่อง (หากสั่ง Shutdown ปิดเครื่องดับไฟ โปรแกรมจะหยุดจนกว่าจะเปิดเครื่องใหม่)",
            bg=COL_WHITE,
            fg=COL_SUB,
            font=self.f_norm,
            wraplength=dw - 40,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(10, 0))

        bf = tk.Frame(wrap, bg=COL_WHITE)
        bf.pack(fill="x", side="bottom", pady=(10, 0))
        tk.Button(bf, text="ปิด", command=d.destroy, bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_bold, relief="flat", padx=20, pady=7, cursor="hand2").pack(side="right")

    def open_mobile_dialog(self):
        self.start_mobile_server()
        _, lan = detect_router_and_local_ip()
        lan = lan or "127.0.0.1"
        ts_ip = get_tailscale_ip()

        lan_url = f"http://{lan}:8088/"
        apk_url = f"http://{lan}:8088/download/apk"
        ios_url = f"http://{lan}:8088/download/ios-profile"
        vpn_url = f"http://{ts_ip}:8088/" if ts_ip else "(ยังไม่ได้เปิด Tailscale — กดปุ่ม VPN / 24 ชม. เพื่อติดตั้ง)"
        qr_payload = f"http://{lan}:8088/?lan={lan}&vpn={ts_ip}&port=8088"

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        compact_dlg = sh <= 820
        qr_px = 160 if compact_dlg else 185
        dw = min(940, max(780, sw - 40))
        dh = min(580 if not compact_dlg else 540, max(490, sh - 60))

        qr_apk_png = os.path.join(SCRIPT_DIR, "qr_apk.png")
        qr_conn_png = os.path.join(SCRIPT_DIR, "qr_mobile.png")
        qr_ios_png = os.path.join(SCRIPT_DIR, "qr_ios.png")
        qr_err = ""
        try:
            import qrcode
            from PIL import Image
            resample = getattr(getattr(Image, "Resampling", Image), "NEAREST")
            for data_str, out_p in ((apk_url, qr_apk_png), (qr_payload, qr_conn_png), (ios_url, qr_ios_png)):
                img = qrcode.make(data_str, box_size=8, border=2).convert("RGB")
                img = img.resize((qr_px, qr_px), resample)
                img.save(out_p, format="PNG")
        except Exception as ex:
            qr_err = str(ex)

        d = tk.Toplevel(self)
        d.title("เปิดดูกล้องบนมือถือ — QR Code สำหรับ Android และ iPhone / iPad (iOS)")
        px = max(0, (sw - dw) // 2)
        py = max(0, (sh - dh - 40) // 2)
        d.geometry(f"{dw}x{dh}+{px}+{py}")
        d.minsize(720, 480)
        d.configure(bg=COL_WHITE)
        d.transient(self)
        d.grab_set()
        d._qr_imgs = []

        wrap = tk.Frame(d, bg=COL_WHITE, padx=16, pady=12)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap,
            text="สแกน QR เพื่อติดตั้งและเชื่อมต่อมือถือ (ต่อ Wi-Fi บ้านเดียวกัน + เปิดพอร์ต Firewall 8088 ด้านล่าง)",
            bg=COL_WHITE,
            fg=COL_BLUE,
            font=self.f_card,
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        # Side-by-side 3 QR Code Cards (Android APK, Android Sync, iPhone/iPad iOS)
        qr_row = tk.Frame(wrap, bg=COL_WHITE)
        qr_row.pack(fill="x", pady=(0, 10))
        qr_row.columnconfigure(0, weight=1)
        qr_row.columnconfigure(1, weight=1)
        qr_row.columnconfigure(2, weight=1)

        def _make_qr_panel(col_idx, title_txt, title_fg, png_path, sub_txt, sub_fg):
            pnl = tk.Frame(qr_row, bg=COL_GRAY_BG, highlightthickness=1, highlightbackground="#CBD5E1", padx=8, pady=8)
            pnl.grid(row=0, column=col_idx, sticky="nsew", padx=(0 if col_idx == 0 else 6, 0 if col_idx == 2 else 6))
            tk.Label(pnl, text=title_txt, bg=COL_GRAY_BG, fg=title_fg, font=self.f_bold).pack(pady=(0, 6))
            pic_box = tk.Frame(pnl, bg=COL_WHITE, width=qr_px + 8, height=qr_px + 8, padx=4, pady=4)
            pic_box.pack()
            pic_box.pack_propagate(False)
            if not qr_err and os.path.exists(png_path):
                try:
                    photo = tk.PhotoImage(file=png_path)
                    d._qr_imgs.append(photo)
                    tk.Label(pic_box, image=photo, bg=COL_WHITE).pack(expand=True)
                except Exception as ex2:
                    tk.Label(pic_box, text=f"แสดง QR ไม่ได้:\n{ex2}", bg=COL_WHITE, fg=COL_RED, font=self.f_norm, wraplength=qr_px).pack(expand=True)
            else:
                tk.Label(pic_box, text=f"ยังไม่ได้ติดตั้ง qrcode/Pillow\n{qr_err}", bg=COL_WHITE, fg=COL_RED, font=self.f_norm, wraplength=qr_px).pack(expand=True)
            tk.Label(pnl, text=sub_txt, bg=COL_GRAY_BG, fg=sub_fg, font=self.f_norm, wraplength=qr_px + 40).pack(pady=(6, 0))

        _make_qr_panel(
            0,
            "Android (1): โหลดแอป .apk",
            COL_BLUE,
            qr_apk_png,
            "ส่องกล้อง Android โหลดไฟล์ติดตั้งแอป",
            COL_SUB,
        )
        _make_qr_panel(
            1,
            "Android (2): ซิงก์เชื่อมต่อกล้อง",
            COL_GREEN,
            qr_conn_png,
            'เปิดแอป "CCTV บ้าน" กด "QR" ส่องอันนี้',
            COL_GREEN,
        )
        _make_qr_panel(
            2,
            "iPhone / iPad (iOS): ติดตั้ง 1 แตะ",
            COL_TEAL,
            qr_ios_png,
            "ส่องกล้อง iPhone เปิด Safari โหลดโปรไฟล์เต็มจอ",
            COL_TEAL,
        )

        # Bottom URL rows (selectable & copyable)
        r1 = tk.Frame(wrap, bg=COL_WHITE)
        r1.pack(fill="x", pady=4)
        tk.Label(r1, text="ในบ้าน (Wi-Fi):", bg=COL_WHITE, fg=COL_TEXT, font=self.f_bold, width=14, anchor="w").pack(side="left")
        v_lan = tk.StringVar(value=lan_url)
        e_lan = tk.Entry(r1, textvariable=v_lan, font=self.f_norm, state="readonly", readonlybackground="#F8FAFC", relief="solid", bd=1)
        e_lan.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._bind_copy_menu(e_lan, get_all_fn=v_lan.get)

        def _cp_lan():
            self._copy_to_clipboard(lan_url)
            self.log(f"คัดลอกลิงก์มือถือแล้ว: {lan_url}")
            lbl_fw_msg.configure(text=f"คัดลอกลิงก์ Wi-Fi แล้ว: {lan_url}", fg=COL_GREEN)

        tk.Button(r1, text="คัดลอก", command=_cp_lan, bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_norm, relief="flat", padx=12, pady=5, cursor="hand2").pack(side="left", padx=(0, 4))
        tk.Button(r1, text="เปิดดู", command=lambda: subprocess.Popen(["xdg-open", lan_url]), bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=12, pady=5, cursor="hand2").pack(side="left")

        r2 = tk.Frame(wrap, bg=COL_WHITE)
        r2.pack(fill="x", pady=4)
        tk.Label(r2, text="นอกบ้าน (VPN):", bg=COL_WHITE, fg=COL_TEXT, font=self.f_bold, width=14, anchor="w").pack(side="left")
        v_vpn = tk.StringVar(value=vpn_url)
        e_vpn = tk.Entry(r2, textvariable=v_vpn, font=self.f_norm, state="readonly", readonlybackground="#F8FAFC", relief="solid", bd=1)
        e_vpn.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._bind_copy_menu(e_vpn, get_all_fn=v_vpn.get)

        def _cp_vpn():
            if ts_ip:
                self._copy_to_clipboard(vpn_url)
                self.log(f"คัดลอกลิงก์ VPN แล้ว: {vpn_url}")
                lbl_fw_msg.configure(text=f"คัดลอกลิงก์ VPN แล้ว: {vpn_url}", fg=COL_GREEN)

        b_cp_vpn = tk.Button(r2, text="คัดลอก", command=_cp_vpn, bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_norm, relief="flat", padx=12, pady=5, cursor="hand2", state=("normal" if ts_ip else "disabled"))
        b_cp_vpn.pack(side="left")

        lbl_fw_msg = tk.Label(wrap, text="หากมือถือสแกนไม่เข้า ให้กดปุ่มเปิดพอร์ต Firewall 8088 ด้านล่าง (ทำครั้งเดียว)", bg=COL_WHITE, fg=COL_SUB, font=self.f_norm, anchor="w")
        lbl_fw_msg.pack(fill="x", pady=(4, 6))

        def _open_fw_8088():
            if shutil.which("ufw"):
                if shutil.which("pkexec"):
                    r = subprocess.run(["pkexec", "ufw", "allow", "8088/tcp"], capture_output=True, text=True)
                    if r.returncode == 0:
                        self.log("เปิดพอร์ต Firewall 8088 (ufw) เรียบร้อยแล้ว — มือถือสแกน QR โหลดและเชื่อมต่อได้เลย")
                        lbl_fw_msg.configure(text="เปิดพอร์ต 8088 สำเร็จ! ตอนนี้สแกน QR ด้านซ้ายโหลดแอป และด้านขวาเชื่อมต่อได้เลย", fg=COL_GREEN)
                        messagebox.showinfo("สำเร็จ", "เปิดพอร์ต 8088 (ufw) เรียบร้อยแล้ว! สแกน QR จากมือถือได้เลยครับ", parent=d)
                        return
                cmd_fw = "sudo ufw allow 8088/tcp"
                self._copy_to_clipboard(cmd_fw)
                lbl_fw_msg.configure(text=f"คัดลอกคำสั่งเปิดพอร์ตแล้ว ({cmd_fw}) — วางใน Terminal ได้เลย", fg=COL_BLUE)
                messagebox.showinfo("เปิดพอร์ต 8088", f"คัดลอกคำสั่งไว้ให้แล้ว:\n{cmd_fw}\n\nนำไปวางใน Terminal แล้วกด Enter ได้เลยครับ", parent=d)
            elif shutil.which("firewall-cmd"):
                cmd_fw = "sudo firewall-cmd --permanent --add-port=8088/tcp && sudo firewall-cmd --reload"
                if shutil.which("pkexec"):
                    r = subprocess.run(["pkexec", "bash", "-c", "firewall-cmd --permanent --add-port=8088/tcp && firewall-cmd --reload"], capture_output=True, text=True)
                    if r.returncode == 0:
                        self.log("เปิดพอร์ต Firewall 8088 (firewalld) เรียบร้อยแล้ว")
                        lbl_fw_msg.configure(text="เปิดพอร์ต 8088 สำเร็จ! สแกน QR จากมือถือได้เลย", fg=COL_GREEN)
                        return
                self._copy_to_clipboard(cmd_fw)
                lbl_fw_msg.configure(text=f"คัดลอกคำสั่งเปิดพอร์ตแล้ว — วางใน Terminal ได้เลย", fg=COL_BLUE)
            else:
                lbl_fw_msg.configure(text="เครื่องนี้ไม่ได้เปิด Firewall บล็อกพอร์ต 8088 — มือถือสแกน QR เชื่อมต่อได้เลย!", fg=COL_GREEN)
                messagebox.showinfo("พร้อมใช้งานแล้ว", "ไม่พบ Firewall บล็อกพอร์ต 8088 บนเครื่องนี้ มือถือสามารถสแกน QR โหลดแอปและเชื่อมต่อได้เลยครับ", parent=d)

        bf = tk.Frame(wrap, bg=COL_WHITE)
        bf.pack(fill="x", side="bottom", pady=(4, 0))
        tk.Button(bf, text="เปิดพอร์ต Firewall (8088) ให้มือถือสแกนโหลดและเชื่อมต่อได้", command=_open_fw_8088, bg=COL_TEAL, fg="white", font=self.f_bold, relief="flat", padx=14, pady=8, cursor="hand2").pack(side="left")
        tk.Button(bf, text="ปิดหน้าต่าง", command=d.destroy, bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_bold, relief="flat", padx=18, pady=8, cursor="hand2").pack(side="right")

    def _stop_all_procs(self):
        procs = []
        for idx in list(self.workers.keys()):
            p = self.workers.get(idx)
            if p is not None and p.poll() is None:
                try:
                    p.terminate()
                    procs.append(p)
                except Exception:
                    pass
        if self.mobile_proc is not None and self.mobile_proc.poll() is None:
            try:
                self.mobile_proc.terminate()
                procs.append(self.mobile_proc)
            except Exception:
                pass
        deadline = time.time() + 3.0
        for p in procs:
            rem = max(0.05, deadline - time.time())
            try:
                p.wait(timeout=rem)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    def _check_update_silent(self):
        def _bg():
            rel = fetch_latest_linux_release(timeout=7)
            if not rel.get("ok"):
                return
            self.latest_release = rel
            if compare_versions(rel["version"], APP_VERSION) > 0:
                def _ui():
                    try:
                        self.btn_update.configure(text=f"มีอัปเดต v{rel['version']}!", bg="#15803D")
                        self.log(f"พบเวอร์ชันใหม่ v{rel['version']} บน GitHub (ปัจจุบัน v{APP_VERSION}) — กดปุ่ม 'มีอัปเดต' เพื่ออัปเดตได้เลย")
                        if self.cfg.get("AutoUpdate", True):
                            self.open_update_dialog(auto_countdown=True, prefetched=rel)
                    except Exception:
                        pass
                self.after(0, _ui)
        threading.Thread(target=_bg, daemon=True).start()

    def open_update_dialog(self, auto_countdown=False, prefetched=None):
        d = tk.Toplevel(self)
        d.title(f"อัปเดตโปรแกรมอัตโนมัติ (Linux v{APP_VERSION})")
        d.geometry("560x310")
        d.configure(bg=COL_WHITE)
        d.transient(self)

        wrap = tk.Frame(d, bg=COL_WHITE, padx=20, pady=16)
        wrap.pack(fill="both", expand=True)

        tk.Label(wrap, text=f"อัปเดต CCTV & Router Monitor อัตโนมัติ (ปัจจุบัน v{APP_VERSION})", font=self.f_card, bg=COL_WHITE, fg=COL_TEXT, anchor="w").pack(fill="x")
        lbl_status = tk.Label(wrap, text="กำลังตรวจสอบเวอร์ชันล่าสุดจาก GitHub Releases...", font=self.f_norm, bg=COL_WHITE, fg=COL_BLUE, anchor="w", justify="left", wraplength=510)
        lbl_status.pack(fill="x", pady=(8, 6))

        auto_var = tk.BooleanVar(value=bool(self.cfg.get("AutoUpdate", True)))

        def _toggle_auto():
            self.cfg["AutoUpdate"] = bool(auto_var.get())
            save_config(self.cfg)

        tk.Checkbutton(
            wrap,
            text="อัปเดตอัตโนมัติเมื่อมีเวอร์ชันใหม่ (เก็บ config.json, กล้อง, Telegram และคลิปเดิมครบ)",
            variable=auto_var,
            command=_toggle_auto,
            bg=COL_WHITE,
            fg=COL_TEXT,
            activebackground=COL_WHITE,
            font=self.f_norm,
            anchor="w",
        ).pack(fill="x", pady=(4, 10))

        pb = ttk.Progressbar(wrap, mode="determinate", maximum=100)
        pb.pack(fill="x", pady=(0, 6))
        lbl_prog = tk.Label(wrap, text="ไม่ต้องโหลดใหม่เอง — ระบบจะอัปเดตไฟล์และเปิดโปรแกรมใหม่ให้อัตโนมัติ", font=self.f_norm, bg=COL_WHITE, fg=COL_SUB, anchor="w", wraplength=510)
        lbl_prog.pack(fill="x", pady=(0, 12))

        state = {"rel": prefetched or self.latest_release, "busy": False, "closed": False, "countdown": 6}

        bf = tk.Frame(wrap, bg=COL_WHITE)
        bf.pack(fill="x", side="bottom")
        btn_now = tk.Button(bf, text="อัปเดตทันที", bg=COL_GREEN, fg="white", font=self.f_bold, relief="flat", padx=16, pady=8, cursor="hand2", state="disabled")
        btn_now.pack(side="left")
        btn_recheck = tk.Button(bf, text="ตรวจหาใหม่", bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_norm, relief="flat", padx=12, pady=8, cursor="hand2")
        btn_recheck.pack(side="left", padx=8)
        btn_close = tk.Button(bf, text="ปิด / ไว้ทีหลัง", bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_norm, relief="flat", padx=14, pady=8, cursor="hand2")
        btn_close.pack(side="right")

        def _cancel_close():
            state["closed"] = True
            d.destroy()

        btn_close.configure(command=_cancel_close)
        d.protocol("WM_DELETE_WINDOW", _cancel_close)

        def _start_install():
            if state["busy"] or state["closed"]:
                return
            state["busy"] = True
            rel = state["rel"] or {}
            run_url = rel.get("run_url") or FALLBACK_LIN_RUN_URL
            target_ver = rel.get("version") or "ล่าสุด"
            btn_now.configure(state="disabled")
            btn_recheck.configure(state="disabled")
            lbl_status.configure(text=f"กำลังดาวน์โหลดชุดอัปเดต Linux v{target_ver}...", fg=COL_BLUE)

            def _dl_worker():
                tmp_run = "/tmp/cctv-auto-update.run"
                try:
                    req = urllib.request.Request(run_url, headers={"User-Agent": f"CCTVMonitorLinux/{APP_VERSION}"})
                    with urllib.request.urlopen(req, timeout=30) as resp, open(tmp_run, "wb") as out:
                        total = int(resp.headers.get("Content-Length") or 0)
                        done = 0
                        last_ui = 0.0
                        while True:
                            if state["closed"]:
                                return
                            chunk = resp.read(16384)
                            if not chunk:
                                break
                            out.write(chunk)
                            done += len(chunk)
                            now = time.time()
                            if now - last_ui >= 0.15:
                                last_ui = now
                                pct = min(90, int(done * 90 / total)) if total > 0 else 40
                                msg = f"กำลังดาวน์โหลด {int(done * 100 / total)}% ({done/1048576:.2f} / {total/1048576:.2f} MB)" if total > 0 else f"กำลังดาวน์โหลด {done/1048576:.2f} MB..."
                                self.after(0, lambda p=pct, m=msg: (pb.configure(value=p), lbl_prog.configure(text=m)))

                    if os.path.getsize(tmp_run) < 100_000:
                        raise RuntimeError("ไฟล์ดาวน์โหลดไม่สมบูรณ์")
                    with open(tmp_run, "rb") as fchk:
                        if not fchk.read(20).startswith(b"#!/usr/bin/env bash"):
                            raise RuntimeError("รูปแบบไฟล์ตัวติดตั้งไม่ถูกต้อง")

                    self.after(0, lambda: (
                        pb.configure(value=94),
                        lbl_status.configure(text="กำลังหยุดกล้องอย่างปลอดภัยและอัปเดตไฟล์โปรแกรม (เก็บ config เดิมครบ)...", fg=COL_BLUE),
                        lbl_prog.configure(text="รอสักครู่ โปรแกรมจะเปิดเวอร์ชันใหม่ขึ้นมาเองโดยอัตโนมัติ"),
                    ))
                    self._stop_all_procs()
                    save_config(self.cfg)

                    env = os.environ.copy()
                    env["CCTV_INSTALL_DIR"] = SCRIPT_DIR
                    env["CCTV_IN_TERM"] = "1"
                    env["CCTV_NO_PROMPT"] = "1"
                    res = subprocess.run(
                        ["bash", tmp_run],
                        env=env,
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        timeout=180,
                    )
                    try:
                        os.remove(tmp_run)
                    except Exception:
                        pass
                    if res.returncode != 0:
                        tail = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
                        raise RuntimeError(" | ".join(tail) or f"exit {res.returncode}")

                    def _relaunch():
                        try:
                            pb.configure(value=100)
                            self.log(f"อัปเดตเป็นเวอร์ชัน v{target_ver} สำเร็จแล้ว กำลังเปิดโปรแกรมใหม่...")
                            start_sh = os.path.join(SCRIPT_DIR, "start.sh")
                            if os.path.exists(start_sh):
                                subprocess.Popen(["bash", start_sh], cwd=SCRIPT_DIR, start_new_session=True)
                            else:
                                subprocess.Popen([PYTHON_BIN, os.path.join(SCRIPT_DIR, "gui_linux.py")], cwd=SCRIPT_DIR, start_new_session=True)
                        finally:
                            d.destroy()
                            self.destroy()

                    self.after(0, _relaunch)
                except Exception as ex:
                    def _err(msg=str(ex)):
                        state["busy"] = False
                        if not state["closed"]:
                            btn_now.configure(state="normal")
                            btn_recheck.configure(state="normal")
                            pb.configure(value=0)
                            lbl_status.configure(text=f"อัปเดตไม่สำเร็จ: {msg}", fg=COL_RED)
                            lbl_prog.configure(text="กรุณาเช็กอินเทอร์เน็ตแล้วลองกดอัปเดตใหม่อีกครั้ง")
                    self.after(0, _err)

            threading.Thread(target=_dl_worker, daemon=True).start()

        def _tick_countdown():
            if state["closed"] or state["busy"] or not auto_var.get():
                if not state["closed"] and not state["busy"]:
                    lbl_prog.configure(text="ยกเลิกการนับถอยหลังแล้ว — กดปุ่ม 'อัปเดตทันที' เมื่อพร้อมได้เลย")
                return
            state["countdown"] -= 1
            if state["countdown"] <= 0:
                _start_install()
            else:
                lbl_prog.configure(text=f"โหมดอัปเดตอัตโนมัติเปิดอยู่ — จะเริ่มอัปเดตใน {state['countdown']} วินาที (กด 'ปิด / ไว้ทีหลัง' เพื่อยกเลิก)")
                d.after(1000, _tick_countdown)

        def _apply_rel(rel, allow_cd):
            if state["closed"]:
                return
            btn_recheck.configure(state="normal")
            if not rel or not rel.get("ok"):
                lbl_status.configure(text="ตรวจสอบเวอร์ชันจาก GitHub ไม่สำเร็จ — เช็กอินเทอร์เน็ตแล้วลองกดตรวจหาใหม่", fg=COL_RED)
                btn_now.configure(text="โหลดเวอร์ชันล่าสุด", state="normal")
                return
            self.latest_release = rel
            state["rel"] = rel
            if compare_versions(rel["version"], APP_VERSION) > 0:
                lbl_status.configure(text=f"พบเวอร์ชันใหม่ v{rel['version']}! (ปัจจุบัน v{APP_VERSION})\nกดปุ่มด้านล่างเพื่ออัปเดตอัตโนมัติทันที", fg=COL_GREEN)
                btn_now.configure(text=f"อัปเดตเป็น v{rel['version']}", bg=COL_GREEN, state="normal")
                if allow_cd and auto_var.get():
                    state["countdown"] = 6
                    lbl_prog.configure(text=f"โหมดอัปเดตอัตโนมัติเปิดอยู่ — จะเริ่มอัปเดตใน {state['countdown']} วินาที (กด 'ปิด / ไว้ทีหลัง' เพื่อยกเลิก)")
                    d.after(1000, _tick_countdown)
            else:
                lbl_status.configure(text=f"โปรแกรมเป็นเวอร์ชันล่าสุดแล้ว (v{APP_VERSION})\nหากต้องการดาวน์โหลดติดตั้งซ้ำทับอีกครั้ง สามารถกดปุ่มด้านล่างได้", fg=COL_GREEN)
                btn_now.configure(text=f"ติดตั้งทับ v{rel['version']}", bg=COL_BLUE, state="normal")

        def _run_check(allow_cd=False):
            btn_now.configure(state="disabled")
            btn_recheck.configure(state="disabled")
            lbl_status.configure(text="กำลังตรวจสอบเวอร์ชันล่าสุดจาก GitHub Releases...", fg=COL_BLUE)
            def _bg():
                rel = fetch_latest_linux_release(timeout=8)
                self.after(0, lambda: _apply_rel(rel, allow_cd))
            threading.Thread(target=_bg, daemon=True).start()

        btn_now.configure(command=_start_install)
        btn_recheck.configure(command=lambda: _run_check(False))

        if prefetched and prefetched.get("ok"):
            _apply_rel(prefetched, auto_countdown)
        else:
            _run_check(auto_countdown)

    def _on_close(self):
        self._stop_all_procs()
        save_config(self.cfg)
        self.destroy()


if __name__ == "__main__":
    app = CctvLinuxApp()
    app.mainloop()
