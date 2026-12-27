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
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
VENV_PY = os.path.join(SCRIPT_DIR, ".venv", "bin", "python")
PYTHON_BIN = VENV_PY if os.path.exists(VENV_PY) else sys.executable
WORKER_PY = os.path.join(SCRIPT_DIR, "ai_worker.py")
REC_DIR = os.path.join(SCRIPT_DIR, "recordings")
LOG_DIR = os.path.join(SCRIPT_DIR, "logs")
os.makedirs(REC_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)

CAM_HINT_PORTS = (554, 8899, 8000, 37777, 34567)

COL_BG = "#F4F6FA"
COL_WHITE = "#FFFFFF"
COL_TEXT = "#141D2B"
COL_SUB = "#526075"
COL_BLUE = "#2563EB"
COL_TEAL = "#0D9488"
COL_GREEN = "#16A34A"
COL_GREEN_BG = "#DCFCE7"
COL_RED = "#DC2626"
COL_RED_BG = "#FEE2E2"
COL_GRAY = "#94A3B8"
COL_GRAY_BG = "#EEF2F6"
COL_LOG_BG = "#161E2C"
COL_LOG_FG = "#D2FFDC"


def default_config():
    return {
        "RouterIp": "192.168.0.1",
        "AutoCheck": True,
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


class CctvLinuxApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.workers = {}
        self.log_pos = {}
        self.prev_state = {}
        self.busy = False
        self.cards = []

        self.title("CCTV & Router Monitor v1.1.0 (Linux) — ระบบตรวจจับคนและเราเตอร์ 4 กล้อง")
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.compact = sh <= 820
        win_w = min(1080, max(900, sw - 40))
        win_h = min(740, max(540, sh - 84))
        pos_x = max(0, (sw - win_w) // 2)
        pos_y = max(0, (sh - win_h - 40) // 2)
        self.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
        self.minsize(880, 520)
        self.configure(bg=COL_BG)

        icon_png = os.path.join(SCRIPT_DIR, "app.png")
        if os.path.exists(icon_png):
            try:
                self._icon = tk.PhotoImage(file=icon_png)
                self.iconphoto(True, self._icon)
            except Exception:
                pass

        self.f_title = ("Sans", 14 if self.compact else 15, "bold")
        self.f_card = ("Sans", 11 if self.compact else 12, "bold")
        self.f_bold = ("Sans", 9 if self.compact else 10, "bold")
        self.f_norm = ("Sans", 9 if self.compact else 10)
        self.f_status = ("Sans", 10 if self.compact else 11, "bold")
        self.f_mono = ("Monospace", 10)

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.log("เปิดระบบ CCTV & Router Monitor v1.1.0 (Linux) แล้ว — กำลังตรวจเราเตอร์และค้นหากล้องอัตโนมัติ...")
        self.after(300, self.refresh_all_async)
        self.after(1200, self.auto_discover_async)
        self.after(1500, self._poll_logs)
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

    def _build_ui(self):
        pad_y = 7 if self.compact else 12
        btn_py = 6 if self.compact else 8
        # Header
        hdr = tk.Frame(self, bg=COL_WHITE, height=(64 if self.compact else 76), padx=16, pady=(8 if self.compact else 12))
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        left = tk.Frame(hdr, bg=COL_WHITE)
        left.pack(side="left", fill="y")
        tk.Label(left, text="ระบบกล้องวงจรปิดและเราเตอร์ (Linux v1.1.0)", font=self.f_title, bg=COL_WHITE, fg=COL_TEXT).pack(anchor="w")
        self.lbl_sub = tk.Label(left, text="กำลังตรวจสอบสถานะ...", font=self.f_norm, bg=COL_WHITE, fg=COL_SUB)
        self.lbl_sub.pack(anchor="w")

        btns = tk.Frame(hdr, bg=COL_WHITE)
        btns.pack(side="right")
        self.btn_scan = tk.Button(btns, text="ค้นหากล้องอัตโนมัติ", command=self.auto_discover_async, bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=12, pady=btn_py, cursor="hand2")
        self.btn_scan.pack(side="left", padx=3)
        tk.Button(btns, text="แจ้งเตือน Telegram", command=self.open_telegram_dialog, bg=COL_TEAL, fg="white", font=self.f_bold, relief="flat", padx=12, pady=btn_py, cursor="hand2").pack(side="left", padx=3)
        tk.Button(btns, text="ไฟล์ที่บันทึก", command=self.open_rec_dialog, bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_norm, relief="flat", padx=10, pady=btn_py, cursor="hand2").pack(side="left", padx=3)
        tk.Button(btns, text="VPN / 24 ชม.", command=self.open_vpn_dialog, bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_norm, relief="flat", padx=10, pady=btn_py, cursor="hand2").pack(side="left", padx=3)
        tk.Button(btns, text="คู่มือใช้งาน", command=self.open_help_dialog, bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=10, pady=btn_py, cursor="hand2").pack(side="left", padx=3)

        body = tk.Frame(self, bg=COL_BG, padx=14, pady=pad_y)
        body.pack(fill="both", expand=True)

        # Router banner (top)
        rframe = tk.Frame(body, bg=COL_WHITE, highlightthickness=1, highlightbackground="#E2E8F0")
        rframe.pack(side="top", fill="x", pady=(0, 8 if self.compact else 10))
        self.r_strip = tk.Frame(rframe, bg=COL_GRAY, width=8)
        self.r_strip.pack(side="left", fill="y")
        rmid = tk.Frame(rframe, bg=COL_WHITE, padx=12, pady=(6 if self.compact else 9))
        rmid.pack(side="left", fill="both", expand=True)
        rtop = tk.Frame(rmid, bg=COL_WHITE)
        rtop.pack(fill="x")
        tk.Label(rtop, text="เราเตอร์หลัก (Router)", font=self.f_card, bg=COL_WHITE, fg=COL_TEXT).pack(side="left")
        self.r_pill = tk.Label(rtop, text="● กำลังเช็ก", font=self.f_bold, bg=COL_GRAY_BG, fg=COL_SUB, padx=10, pady=2)
        self.r_pill.pack(side="left", padx=10)
        self.r_info, self.r_info_var = self._make_selectable_field(rmid, "กำลังตรวจสอบการเชื่อมต่อเราเตอร์...", self.f_norm, COL_SUB, COL_WHITE)
        self.r_info.pack(fill="x", pady=(3, 0))
        tk.Button(rframe, text="เปิดหน้าเราเตอร์", command=self.open_router_web, bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_norm, relief="flat", padx=12, pady=btn_py, cursor="hand2").pack(side="right", padx=12)

        # Big readable status log — pack at BOTTOM BEFORE grid so it is NEVER clipped on small screens
        log_wrap = tk.Frame(body, bg=COL_LOG_BG)
        log_wrap.pack(side="bottom", fill="x")
        self.txt_log = tk.Text(
            log_wrap,
            height=(4 if self.compact else 5),
            bg=COL_LOG_BG,
            fg=COL_LOG_FG,
            font=self.f_status,
            relief="flat",
            padx=10,
            pady=6,
            state="disabled",
            wrap="word",
            selectbackground="#2563EB",
            selectforeground="#FFFFFF",
        )
        sb = tk.Scrollbar(log_wrap, command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self._bind_copy_menu(self.txt_log, get_all_fn=lambda: self.txt_log.get("1.0", "end-1c"))

        shdr = tk.Frame(body, bg=COL_BG)
        shdr.pack(side="bottom", fill="x", pady=(6, 3))
        tk.Label(shdr, text="สถานะการทำงานล่าสุด (เฝ้าระวังอัตโนมัติทุก 10 วินาที • คลุมดำคัดลอกได้)", font=self.f_bold, bg=COL_BG, fg=COL_TEXT).pack(side="left")

        # 2x2 camera cards (fills remaining center area cleanly)
        grid = tk.Frame(body, bg=COL_BG)
        grid.pack(side="top", fill="both", expand=True)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        grid.rowconfigure(0, weight=1)
        grid.rowconfigure(1, weight=1)

        card_gap = 6 if self.compact else 8
        card_py = 8 if self.compact else 11
        for i in range(4):
            r, c = divmod(i, 2)
            card = tk.Frame(grid, bg=COL_WHITE, highlightthickness=1, highlightbackground="#E2E8F0")
            card.grid(row=r, column=c, sticky="nsew", padx=(0 if c == 0 else card_gap, card_gap if c == 0 else 0), pady=(0 if r == 0 else card_gap, card_gap if r == 0 else 0))
            strip = tk.Frame(card, bg=COL_GRAY, height=5)
            strip.pack(fill="x")
            inner = tk.Frame(card, bg=COL_WHITE, padx=14, pady=card_py)
            inner.pack(fill="both", expand=True)
            top = tk.Frame(inner, bg=COL_WHITE)
            top.pack(fill="x")
            lbl_name = tk.Label(top, text=self.cfg["Cameras"][i]["Name"], font=self.f_card, bg=COL_WHITE, fg=COL_TEXT)
            lbl_name.pack(side="left")
            pill = tk.Label(top, text="● รอเช็ก", font=self.f_bold, bg=COL_GRAY_BG, fg=COL_SUB, padx=9, pady=2)
            pill.pack(side="right")

            lbl_info, info_var = self._make_selectable_field(inner, "กำลังตรวจสอบ...", self.f_norm, COL_TEXT, COL_WHITE)
            lbl_info.pack(fill="x", pady=(5, 2))
            lbl_hint = tk.Label(inner, text="", font=self.f_norm, bg=COL_WHITE, fg=COL_SUB)
            lbl_hint.pack(anchor="w")

            brow = tk.Frame(inner, bg=COL_WHITE)
            brow.pack(fill="x", side="bottom", pady=(6, 0))
            b_live = tk.Button(brow, text="ดูภาพสด", command=lambda idx=i: self.open_live(idx), bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=12, pady=btn_py, cursor="hand2")
            b_live.pack(side="left", fill="x", expand=True, padx=(0, 6))
            b_ai = tk.Button(brow, text="ตรวจจับคน", command=lambda idx=i: self.toggle_ai(idx), bg=COL_GREEN, fg="white", font=self.f_bold, relief="flat", padx=12, pady=btn_py, cursor="hand2")
            b_ai.pack(side="left", fill="x", expand=True, padx=(0, 6))
            b_edit = tk.Button(brow, text="ตั้งค่า", command=lambda idx=i: self.open_cam_dialog(idx), bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_norm, relief="flat", padx=10, pady=btn_py, cursor="hand2")
            b_edit.pack(side="left")

            self.cards.append({"strip": strip, "name": lbl_name, "pill": pill, "info": lbl_info, "info_var": info_var, "hint": lbl_hint, "live": b_live, "ai": b_ai})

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
        if r_res and r_res["online"]:
            self.r_strip.configure(bg=COL_GREEN)
            self.r_pill.configure(text="● ออนไลน์", bg=COL_GREEN_BG, fg=COL_GREEN)
            self.r_info_var.set(f"IP {r_ip}  •  {signal_text(r_res['ms'])}  •  เครื่องนี้: {local_ip or '-'}")
            self.r_info.configure(fg=COL_SUB)
        else:
            self.r_strip.configure(bg=COL_RED)
            self.r_pill.configure(text="● ออฟไลน์", bg=COL_RED_BG, fg=COL_RED)
            self.r_info_var.set(f"ติดต่อเราเตอร์ {r_ip} ไม่ได้ — เช็กสาย LAN หรือ Wi-Fi")
            self.r_info.configure(fg=COL_RED)

        online_cnt = 0
        ai_cnt = 0
        for i, res in enumerate(c_res):
            cam = self.cfg["Cameras"][i]
            ui = self.cards[i]
            ui["name"].configure(text=cam.get("Name") or f"กล้อง {i + 1}")
            running = self._is_running(i)
            if running:
                ai_cnt += 1
            if not cam.get("Ip"):
                ui["strip"].configure(bg=COL_GRAY)
                ui["pill"].configure(text="● รอเชื่อมต่อ", bg=COL_GRAY_BG, fg=COL_SUB)
                ui["info_var"].set("ยังไม่ได้เชื่อมกล้องในช่องนี้")
                ui["info"].configure(fg=COL_SUB)
                ui["hint"].configure(text="เสียบปลั๊กและต่อสาย LAN เข้าเราเตอร์ ระบบจะเจอให้อัตโนมัติ", fg=COL_SUB)
                ui["live"].configure(state="disabled", bg=COL_GRAY_BG, fg=COL_SUB)
                ui["ai"].configure(state="disabled", text="ตรวจจับคน", bg=COL_GRAY_BG, fg=COL_SUB)
                continue
            ui["live"].configure(state="normal", bg=COL_BLUE, fg="white")
            ui["ai"].configure(state="normal", text=("หยุดตรวจจับ" if running else "ตรวจจับคน"), bg=(COL_RED if running else COL_GREEN), fg="white")
            if res and res["online"]:
                online_cnt += 1
                ui["strip"].configure(bg=COL_GREEN)
                ui["pill"].configure(text="● ออนไลน์", bg=COL_GREEN_BG, fg=COL_GREEN)
                ui["info_var"].set(f"IP: {cam['Ip']}  •  {signal_text(res['ms'])}")
                ui["info"].configure(fg=COL_TEXT)
                ui["hint"].configure(text=("กำลังตรวจจับคน + บันทึกอัตโนมัติ" if running else "พร้อมดูภาพสด และตรวจจับคน AI"), fg=(COL_BLUE if running else COL_GREEN))
            else:
                ui["strip"].configure(bg=COL_RED)
                ui["pill"].configure(text="● ออฟไลน์", bg=COL_RED_BG, fg=COL_RED)
                ui["info_var"].set(f"IP: {cam['Ip']}  •  ไม่พบสัญญาณ")
                ui["info"].configure(fg=COL_RED)
                ui["hint"].configure(text="เช็กปลั๊กไฟกล้อง หรือสาย LAN", fg=COL_SUB)

        r_txt = "เราเตอร์ปกติ" if (r_res and r_res["online"]) else "เราเตอร์ออฟไลน์"
        tg = self.cfg.get("Telegram", {})
        tg_txt = "Telegram พร้อม" if (tg.get("BotToken") and tg.get("ChatId")) else "ยังไม่ตั้ง Telegram"
        self.lbl_sub.configure(text=f"{r_txt} • กล้องออนไลน์ {online_cnt}/4 • AI ทำงาน {ai_cnt} ตัว • {tg_txt}")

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
            self.after(0, lambda: self.btn_scan.configure(state="normal", text="ค้นหากล้องอัตโนมัติ"))
            self.after(100, self.refresh_all_async)

    def open_live(self, idx):
        save_config(self.cfg)
        self.log(f"เปิดหน้าต่างภาพสด {self.cfg['Cameras'][idx]['Name']} (กด Q เพื่อปิดหน้าต่างภาพ)")
        subprocess.Popen([PYTHON_BIN, WORKER_PY, "--config", CONFIG_PATH, "--cam", str(idx), "--mode", "live"], cwd=SCRIPT_DIR)

    def toggle_ai(self, idx):
        if self._is_running(idx):
            try:
                self.workers[idx].terminate()
            except Exception:
                pass
            self.workers[idx] = None
            self.log(f"หยุดตรวจจับคนของ {self.cfg['Cameras'][idx]['Name']} แล้ว")
            self.refresh_all_async()
            return
        save_config(self.cfg)
        log_file = os.path.join(LOG_DIR, f"cam{idx + 1}.log")
        open(log_file, "w", encoding="utf-8").close()
        self.log_pos[idx] = 0
        self.workers[idx] = subprocess.Popen(
            [PYTHON_BIN, WORKER_PY, "--config", CONFIG_PATH, "--cam", str(idx), "--mode", "watch", "--log", log_file],
            cwd=SCRIPT_DIR,
        )
        self.log(f"เริ่มตรวจจับคน + บันทึกวิดีโอ: {self.cfg['Cameras'][idx]['Name']}...")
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
        d.geometry("620x250")
        d.configure(bg=COL_WHITE)
        d.transient(self)
        d.grab_set()

        def _open_now():
            p = (self.cfg.get("RecordDir") or "").strip() or REC_DIR
            os.makedirs(p, exist_ok=True)
            subprocess.Popen(["xdg-open", p])

        tk.Button(d, text="เปิดโฟลเดอร์ดูภาพและคลิปที่บันทึกไว้ตอนนี้", command=_open_now, bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=14, pady=10).pack(fill="x", padx=20, pady=(18, 14))
        tk.Label(d, text="ตำแหน่งโฟลเดอร์ที่ใช้เก็บไฟล์บันทึก:", bg=COL_WHITE, fg=COL_TEXT, font=self.f_bold).pack(anchor="w", padx=20)
        rf = tk.Frame(d, bg=COL_WHITE, padx=20)
        rf.pack(fill="x", pady=8)
        e_rec = tk.Entry(rf, font=self.f_norm)
        e_rec.insert(0, (self.cfg.get("RecordDir") or "").strip() or REC_DIR)
        e_rec.pack(side="left", fill="x", expand=True)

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
                save_config(self.cfg)
                self.log(f"เปลี่ยนโฟลเดอร์เก็บไฟล์เป็น: {p}")
            d.destroy()

        tk.Button(rf, text="เปลี่ยนโฟลเดอร์...", command=_pick, bg=COL_TEAL, fg="white", font=self.f_bold, relief="flat", padx=10, pady=4).pack(side="left", padx=6)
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
                if self._is_running(idx):
                    try:
                        self.workers[idx].terminate()
                    except Exception:
                        pass
                    self.workers[idx] = None
                    self.toggle_ai(idx)
                elif cam["ContinuousRecord"] and cam.get("Ip"):
                    log_file = os.path.join(LOG_DIR, f"cam{idx + 1}.log")
                    open(log_file, "w", encoding="utf-8").close()
                    self.log_pos[idx] = 0
                    self.workers[idx] = subprocess.Popen(
                        [PYTHON_BIN, WORKER_PY, "--config", CONFIG_PATH, "--cam", str(idx), "--mode", "record", "--continuous", "--log", log_file],
                        cwd=SCRIPT_DIR,
                    )
                    self.log(f"เริ่มบันทึกตลอดเวลา (แยกโฟลเดอร์ บันทึกตลอดเวลา ระบุช่วงเวลาทุก 10 นาที): {cam['Name']}")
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
        dw = min(740, max(580, sw - 60))
        dh = min(470, max(380, sh - 100))
        d.geometry(f"{dw}x{dh}")
        d.minsize(560, 360)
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
            text="คำสั่งสำหรับเครื่อง Linux (คลุมดำคัดลอก หรือกดปุ่ม 'คัดลอก' ไปวางใน Terminal ได้ทันที):",
            bg=COL_WHITE,
            fg=COL_TEXT,
            font=self.f_bold,
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        lbl_copied = tk.Label(wrap, text="เคล็ดลับ: ใน Terminal กด Ctrl+Shift+V เพื่อวางคำสั่งแล้วกด Enter", bg=COL_WHITE, fg=COL_SUB, font=self.f_norm, anchor="w")
        lbl_copied.pack(fill="x", pady=(0, 8))

        commands = [
            (
                "1. ติดตั้ง VPN เข้าบ้าน (Tailscale ฟรี ทะลุเราเตอร์ NT):",
                f"{cd_prefix}./setup-vpn.sh",
            ),
            (
                "2. เปิดระบบตรวจจับคนอัตโนมัติ 24 ชม. ทันทีที่เปิดเครื่อง (systemd):",
                f"{cd_prefix}./install-service.sh",
            ),
            (
                "3. ดูสถานะการทำงานเบื้องหลัง:",
                "systemctl status cctv-monitor",
            ),
            (
                "4. อัปเดตโปรแกรม Linux เป็นเวอร์ชันล่าสุด (v1.1.0 • เก็บค่าตั้งค่าเดิมไว้ครบ):",
                "wget -qO cctv-install.run https://github.com/kittithonghuang/cctv-router-monitor/releases/download/v1.1.0/CCTV-Monitor-Linux-Installer.run && bash cctv-install.run",
            ),
        ]

        def _make_copy_handler(cmd_text, btn_widget):
            def _do():
                self._copy_to_clipboard(cmd_text)
                lbl_copied.configure(text="คัดลอกคำสั่งแล้ว! นำไปวางใน Terminal (Ctrl+Shift+V) แล้วกด Enter ได้เลย", fg=COL_GREEN)
                btn_widget.configure(text="คัดลอกแล้ว ✓", bg=COL_GREEN)
                d.after(1800, lambda: btn_widget.winfo_exists() and btn_widget.configure(text="คัดลอก", bg=COL_BLUE))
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

            btn_cp = tk.Button(row, text="คัดลอก", bg=COL_BLUE, fg="white", font=self.f_bold, relief="flat", padx=12, pady=6, cursor="hand2")
            btn_cp.configure(command=_make_copy_handler(cmd_txt, btn_cp))
            btn_cp.pack(side="left", padx=(8, 0))

        bf = tk.Frame(wrap, bg=COL_WHITE)
        bf.pack(fill="x", side="bottom", pady=(10, 0))
        tk.Button(bf, text="ปิด", command=d.destroy, bg=COL_GRAY_BG, fg=COL_TEXT, font=self.f_bold, relief="flat", padx=20, pady=7, cursor="hand2").pack(side="right")

    def _on_close(self):
        for p in self.workers.values():
            if p is not None and p.poll() is None:
                try:
                    p.terminate()
                except Exception:
                    pass
        save_config(self.cfg)
        self.destroy()


if __name__ == "__main__":
    app = CctvLinuxApp()
    app.mainloop()
