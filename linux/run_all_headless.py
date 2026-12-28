#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Headless 24/7 Runner for Linux (systemd service):
รันระบบตรวจจับคน + บันทึกวิดีโอ + แจ้งเตือน Telegram ทุกกล้องที่ตั้ง IP ไว้อัตโนมัติเมื่อเปิดเครื่อง
"""
import json
import os
import signal
import subprocess
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
VENV_PY = os.path.join(SCRIPT_DIR, ".venv", "bin", "python")
PYTHON_BIN = VENV_PY if os.path.exists(VENV_PY) else sys.executable
WORKER_PY = os.path.join(SCRIPT_DIR, "ai_worker.py")
MOBILE_PY = os.path.join(SCRIPT_DIR, "mobile_server.py")
LOG_DIR = os.path.join(SCRIPT_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)

procs = {}
mobile_proc = None
running = True


def handle_sig(signum, frame):
    global running
    running = False
    for p in procs.values():
        if p and p.poll() is None:
            p.terminate()
    if mobile_proc and mobile_proc.poll() is None:
        mobile_proc.terminate()
    # Wait briefly so FFmpeg finishes writing MP4 moov atoms cleanly on SIGTERM
    deadline = time.time() + 5.0
    for p in list(procs.values()) + ([mobile_proc] if mobile_proc else []):
        if p and p.poll() is None:
            rem = max(0.1, deadline - time.time())
            try:
                p.wait(timeout=rem)
            except Exception:
                pass


signal.signal(signal.SIGTERM, handle_sig)
signal.signal(signal.SIGINT, handle_sig)


def main():
    global mobile_proc
    with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
        cfg = json.load(f)

    cams = cfg.get("Cameras", [])
    active_indices = [i for i, c in enumerate(cams) if (c.get("Ip") or "").strip()]
    if not active_indices:
        print("ยังไม่ได้ตั้งค่า IP กล้องใน config.json", flush=True)
        sys.exit(1)

    print(f"เริ่มรัน CCTV Monitor 24/7 + เว็บแอปมือถือ (พอร์ต 8088) สำหรับ {len(active_indices)} กล้อง...", flush=True)
    while running:
        if os.path.exists(MOBILE_PY) and (mobile_proc is None or mobile_proc.poll() is not None):
            mobile_proc = subprocess.Popen([PYTHON_BIN, MOBILE_PY, "--port", "8088"], cwd=SCRIPT_DIR)
        for idx in active_indices:
            p = procs.get(idx)
            if p is None or p.poll() is not None:
                log_file = os.path.join(LOG_DIR, f"cam{idx + 1}.log")
                print(f"เปิด worker กล้อง {idx + 1} ({cams[idx].get('Ip')})", flush=True)
                procs[idx] = subprocess.Popen(
                    [PYTHON_BIN, WORKER_PY, "--config", CONFIG_PATH, "--cam", str(idx), "--mode", "watch", "--log", log_file],
                    cwd=SCRIPT_DIR,
                )
        time.sleep(5)

    for p in procs.values():
        if p and p.poll() is None:
            p.terminate()
    if mobile_proc and mobile_proc.poll() is None:
        mobile_proc.terminate()


if __name__ == "__main__":
    main()
