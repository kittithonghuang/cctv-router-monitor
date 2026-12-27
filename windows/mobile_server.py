#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CCTV Mobile Web App Server (PWA — ใช้งานได้ทั้ง Android & iPhone ผ่านเบราว์เซอร์ / เพิ่มเป็นไอคอนหน้าจอมือถือได้)
เปิดจากมือถือที่: http://<IP เครื่องคอม>:8088  (ในบ้านใช้ Wi-Fi, นอกบ้านเปิด Tailscale VPN แล้วเข้าลิงก์เดิม)
"""
import argparse
import concurrent.futures
import datetime
import gc
import io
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
    candidates = ["tailscale", r"C:\Program Files\Tailscale\tailscale.exe", r"C:\Program Files (x86)\Tailscale\tailscale.exe"]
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
<html lang="th">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta name="theme-color" content="#0F172A">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="CCTV บ้าน">
<link rel="manifest" href="/manifest.json">
<link rel="icon" href="/icon.png">
<link rel="apple-touch-icon" href="/icon.png">
<title>CCTV บ้าน</title>
<style>
  :root {
    --bg:#EEF2F7; --card:#FFFFFF; --ink:#0F172A; --sub:#64748B; --line:#E2E8F0;
    --blue:#2563EB; --navy:#0F172A; --green:#16A34A; --red:#DC2626; --teal:#0D9488;
  }
  * { box-sizing:border-box; -webkit-tap-highlight-color:transparent; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Noto Sans Thai',sans-serif; }
  body { margin:0; background:var(--bg); color:var(--ink); padding-bottom:78px; }
  body.in-app { padding-bottom:18px; }
  body.in-app header, body.in-app .tabs { display:none !important; }

  header {
    position:sticky; top:0; z-index:10;
    background:linear-gradient(135deg,#0F172A,#1E3A8A); color:#fff;
    padding:14px 16px; display:flex; justify-content:space-between; align-items:center;
    box-shadow:0 4px 14px rgba(15,23,42,.2);
  }
  header h1 { margin:0; font-size:18px; letter-spacing:-.2px; }
  header .sub { font-size:12px; color:#BFDBFE; margin-top:2px; }
  .btn-icon { background:rgba(255,255,255,.15); color:#fff; border:1px solid rgba(255,255,255,.18); border-radius:10px; padding:7px 12px; font-size:13px; font-weight:600; cursor:pointer; }

  .wrap { max-width:760px; margin:0 auto; padding:12px 14px; }

  /* Router Summary Banner */
  .router-bar {
    background:linear-gradient(135deg,#FFFFFF,#F8FAFC);
    border:1px solid var(--line); border-radius:18px; padding:14px 16px;
    margin-bottom:14px; box-shadow:0 2px 10px rgba(15,23,42,.05);
    display:flex; justify-content:space-between; align-items:center; gap:10px;
  }
  .r-title { font-size:15px; font-weight:700; display:flex; align-items:center; gap:8px; }
  .r-sub { font-size:12.5px; color:var(--sub); margin-top:3px; }
  .stat-chip { background:#EFF6FF; color:#1D4ED8; font-size:12px; font-weight:800; padding:6px 11px; border-radius:12px; white-space:nowrap; }

  /* Modern Smart-Home Camera Card */
  .cam-card {
    background:var(--card); border:1px solid var(--line); border-radius:20px;
    overflow:hidden; margin-bottom:14px; box-shadow:0 4px 14px rgba(15,23,42,.07);
  }
  .cam-preview {
    position:relative; width:100%; aspect-ratio:16/9; background:#0B1120;
    display:flex; align-items:center; justify-content:center; cursor:pointer; overflow:hidden;
  }
  .cam-preview img { width:100%; height:100%; object-fit:cover; display:block; }
  .cam-preview .placeholder { color:#94A3B8; font-size:13px; text-align:center; padding:16px; }
  .cam-badge {
    position:absolute; top:10px; left:10px; display:inline-flex; align-items:center; gap:6px;
    padding:5px 10px; border-radius:999px; font-size:12px; font-weight:700;
    backdrop-filter:blur(8px);
  }
  .b-live { background:rgba(22,163,74,.9); color:#fff; }
  .b-off  { background:rgba(220,38,38,.9); color:#fff; }
  .b-wait { background:rgba(71,85,105,.88); color:#fff; }
  .dot { width:8px; height:8px; border-radius:50%; background:#fff; display:inline-block; animation:pulse 1.5s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.35} }

  .play-fab {
    position:absolute; width:56px; height:56px; border-radius:50%;
    background:rgba(37,99,235,.88); border:2px solid rgba(255,255,255,.85);
    display:flex; align-items:center; justify-content:center;
    box-shadow:0 6px 18px rgba(0,0,0,.35);
  }
  .play-fab::after { content:''; margin-left:4px; border-style:solid; border-width:10px 0 10px 18px; border-color:transparent transparent transparent #fff; }

  .cam-body { padding:13px 15px 15px; }
  .cam-head { display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .cam-name { font-size:16px; font-weight:800; color:var(--ink); }
  .cam-ip { font-size:12.5px; color:var(--sub); font-weight:600; background:#F1F5F9; padding:3px 9px; border-radius:8px; }
  .actions { display:flex; gap:8px; margin-top:12px; }
  .btn { flex:1; border:none; border-radius:12px; padding:11px 10px; font-size:14px; font-weight:700; cursor:pointer; }
  .btn-blue { background:linear-gradient(135deg,#2563EB,#1D4ED8); color:#fff; box-shadow:0 3px 10px rgba(37,99,235,.25); }
  .btn-teal { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; }
  .btn-gray { background:#F1F5F9; color:var(--ink); }

  /* Compact Empty Slots */
  .empty-card {
    background:#fff; border:1px dashed #CBD5E1; border-radius:16px;
    padding:12px 15px; margin-bottom:10px; display:flex; justify-content:space-between; align-items:center;
  }

  /* Recordings Grid */
  .rec-card { background:#fff; border:1px solid var(--line); border-radius:18px; padding:14px; box-shadow:0 2px 8px rgba(15,23,42,.05); }
  .rec-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:10px; margin-top:12px; }
  .rec-tile {
    background:#F8FAFC; border:1px solid var(--line); border-radius:14px; overflow:hidden; cursor:pointer;
    display:flex; flex-direction:column;
  }
  .rec-thumb { position:relative; aspect-ratio:16/10; background:#0F172A; display:flex; align-items:center; justify-content:center; color:#fff; font-size:26px; overflow:hidden; }
  .rec-thumb img { width:100%; height:100%; object-fit:cover; }
  .rec-type { position:absolute; top:6px; left:6px; font-size:10.5px; font-weight:800; padding:3px 7px; border-radius:6px; color:#fff; background:rgba(37,99,235,.9); }
  .rec-type.vid { background:rgba(22,163,74,.92); }
  .rec-meta { padding:8px 9px; font-size:11.5px; color:var(--sub); }
  .rec-meta b { display:block; color:var(--ink); font-size:12px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }

  .tabs { position:fixed; bottom:0; left:0; right:0; background:#fff; border-top:1px solid var(--line); display:flex; z-index:20; box-shadow:0 -2px 10px rgba(15,23,42,.06); }
  .tab { flex:1; border:none; background:none; padding:12px 6px; font-size:13px; font-weight:700; color:var(--sub); cursor:pointer; }
  .tab.active { color:var(--blue); border-top:3px solid var(--blue); }

  .viewer { display:none; position:fixed; inset:0; background:#020617; z-index:50; flex-direction:column; }
  .viewer.open { display:flex; }
  .vhead { color:#fff; padding:12px 16px; display:flex; justify-content:space-between; align-items:center; background:rgba(15,23,42,.9); }
  .vbody { flex:1; display:flex; align-items:center; justify-content:center; padding:8px; overflow:auto; }
  .vbody img, .vbody video { max-width:100%; max-height:86vh; border-radius:12px; background:#000; }
  .toast { position:fixed; top:16px; left:50%; transform:translateX(-50%); background:#0F172A; color:#fff; padding:10px 18px; border-radius:999px; font-size:13px; font-weight:600; display:none; z-index:60; box-shadow:0 6px 20px rgba(0,0,0,.3); }
</style>
</head>
<body>
<header>
  <div>
    <h1>CCTV บ้าน</h1>
    <div class="sub" id="hdrSub">กำลังเชื่อมต่อ...</div>
  </div>
  <button class="btn-icon" onclick="loadStatus(true)">รีเฟรช</button>
</header>

<div class="toast" id="toast"></div>

<div class="wrap" id="pageCams">
  <div class="router-bar" id="routerCard">กำลังเช็กสถานะเราเตอร์...</div>
  <div id="camList"></div>
</div>

<div class="wrap" id="pageRecs" style="display:none">
  <div class="rec-card">
    <div style="display:flex;justify-content:space-between;align-items:center">
      <div>
        <div style="font-size:16px;font-weight:800">ภาพและคลิปเหตุการณ์ล่าสุด</div>
        <div style="font-size:12px;color:#64748B;margin-top:2px" id="recPath"></div>
      </div>
      <button class="btn-gray" style="border:none;border-radius:10px;padding:8px 14px;font-weight:700" onclick="loadRecs()">อัปเดต</button>
    </div>
    <div class="rec-grid" id="recList">กำลังโหลด...</div>
  </div>
</div>

<div class="viewer" id="viewer">
  <div class="vhead">
    <div id="vTitle" style="font-weight:700;font-size:15px">ภาพสด</div>
    <button class="btn-icon" onclick="closeViewer()">ปิด ✕</button>
  </div>
  <div class="vbody" id="vBody"></div>
</div>

<div class="tabs">
  <button class="tab active" id="tCams" onclick="showTab('Cams')">📹 ดูกล้องสด</button>
  <button class="tab" id="tRecs" onclick="showTab('Recs')">🎬 คลิปย้อนหลัง</button>
</div>

<script>
if (new URLSearchParams(location.search).get('app') === '1') {
  document.body.classList.add('in-app');
}
function toast(msg){ const t=document.getElementById('toast'); t.textContent=msg; t.style.display='block'; setTimeout(()=>t.style.display='none',3200); }
function showTab(name){
  ['Cams','Recs'].forEach(k=>{
    const pg = document.getElementById('page'+k);
    const tb = document.getElementById('t'+k);
    if(pg) pg.style.display=(k===name?'block':'none');
    if(tb) tb.classList.toggle('active', k===name);
  });
  if(name==='Recs') loadRecs();
}
function openLive(idx, name){
  document.getElementById('vTitle').textContent = 'กำลังดูสด — ' + name;
  document.getElementById('vBody').innerHTML = `<img src="/stream/${idx}?t=${Date.now()}" alt="Live">`;
  document.getElementById('viewer').classList.add('open');
}
function openMedia(url, name, isVid){
  document.getElementById('vTitle').textContent = name;
  document.getElementById('vBody').innerHTML = isVid
    ? `<video src="${url}" controls autoplay playsinline></video>`
    : `<img src="${url}" alt="Photo">`;
  document.getElementById('viewer').classList.add('open');
}
function closeViewer(){
  document.getElementById('viewer').classList.remove('open');
  document.getElementById('vBody').innerHTML = '';
}
async function sendTelegramTest(idx){
  toast('กำลังถ่ายรูปและอัดคลิป 5 วิ ส่งเข้า Telegram...');
  try {
    const r = await fetch('/api/test-telegram/' + idx, {method:'POST'});
    const d = await r.json();
    toast(d.ok ? 'ส่งรูปและคลิปเข้า Telegram เรียบร้อยแล้ว!' : 'ส่งไม่สำเร็จ กรุณาเช็กการตั้งค่า Telegram');
  } catch(e){ toast('ส่งไม่สำเร็จ กรุณาลองใหม่'); }
}
async function loadStatus(forceSnap){
  try {
    const r = await fetch('/api/status');
    const d = await r.json();
    const tq = forceSnap ? Date.now() : Math.floor(Date.now()/15000);
    document.getElementById('hdrSub').textContent =
      (d.router.online ? 'เราเตอร์ปกติ' : 'เราเตอร์ออฟไลน์') + ` • กล้องออนไลน์ ${d.online_count}/${d.cameras.length}`;
    document.getElementById('routerCard').innerHTML = `
      <div>
        <div class="r-title"><span style="color:${d.router.online?'#16A34A':'#DC2626'}">●</span> เราเตอร์หลัก (${d.router.ip})</div>
        <div class="r-sub">เซิร์ฟเวอร์บ้าน: ${d.lan_ip}${d.tailscale_ip ? ' • VPN: '+d.tailscale_ip : ''}</div>
      </div>
      <div class="stat-chip">ออนไลน์ ${d.online_count}/${d.cameras.length}</div>`;

    document.getElementById('camList').innerHTML = d.cameras.map((c,i)=>{
      const safeName = c.name.replace(/'/g,'');
      if (!c.ip) {
        return `<div class="empty-card">
          <div><div style="font-weight:700;font-size:15px">${c.name}</div><div style="font-size:12px;color:#64748B">รอเสียบสาย LAN เพิ่มกล้อง</div></div>
          <span style="font-size:12px;font-weight:700;color:#64748B;background:#F1F5F9;padding:5px 10px;border-radius:999px">ว่าง</span>
        </div>`;
      }
      const preview = c.online
        ? `<img src="/snapshot/${i}?t=${tq}" onerror="this.style.display='none'" alt="${safeName}">
           <span class="cam-badge b-live"><span class="dot"></span> ออนไลน์</span>
           <div class="play-fab"></div>`
        : `<div class="placeholder">ไม่พบสัญญาณจากกล้อง (${c.ip})<br>เช็กปลั๊กไฟหรือสาย LAN</div>
           <span class="cam-badge b-off">● ออฟไลน์</span>`;
      return `<div class="cam-card">
        <div class="cam-preview" onclick="${c.online ? `openLive(${i},'${safeName}')` : `toast('กล้องนี้กำลังออฟไลน์อยู่ค่ะ')`}">${preview}</div>
        <div class="cam-body">
          <div class="cam-head"><div class="cam-name">${c.name}</div><div class="cam-ip">${c.ip}</div></div>
          <div class="actions">
            <button class="btn btn-blue" onclick="openLive(${i},'${safeName}')">▶ ดูภาพสด</button>
            <button class="btn btn-teal" onclick="sendTelegramTest(${i})">✈ ส่งเข้า Telegram</button>
          </div>
        </div>
      </div>`;
    }).join('');
  } catch(e){ document.getElementById('hdrSub').textContent = 'เชื่อมต่อเครื่องหลักไม่ได้'; }
}
async function loadRecs(){
  try {
    const r = await fetch('/api/recordings');
    const d = await r.json();
    document.getElementById('recPath').textContent = d.dir;
    if(!d.files.length){ document.getElementById('recList').innerHTML = '<div style="grid-column:1/-1;color:#64748B;padding:16px 0">ยังไม่มีไฟล์ภาพหรือคลิปที่บันทึกไว้</div>'; return; }
    document.getElementById('recList').innerHTML = d.files.map(f=>`
      <div class="rec-tile" onclick="openMedia('${f.url}','${f.name}',${f.is_video})">
        <div class="rec-thumb">
          ${f.is_video ? '▶' : `<img src="${f.url}" loading="lazy" alt="">`}
          <span class="rec-type ${f.is_video?'vid':''}">${f.is_video?'วิดีโอ':'รูปภาพ'}</span>
        </div>
        <div class="rec-meta"><b>${f.name}</b>${f.date} • ${f.size_kb} KB</div>
      </div>`).join('');
  } catch(e){}
}
loadStatus(false);
setInterval(()=>loadStatus(false), 15000);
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

        if path == "/" or path == "/index.html":
            body = MOBILE_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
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
                "background_color": "#F3F5F9",
                "theme_color": "#2563EB",
                "icons": [{"src": "/icon.png", "sizes": "128x128", "type": "image/png"}],
            })
            return

        if path == "/icon.png":
            for cand in (os.path.join(SCRIPT_DIR, "app.png"), os.path.join(SCRIPT_DIR, "app.ico")):
                if os.path.exists(cand):
                    with open(cand, "rb") as f:
                        data = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png" if cand.endswith(".png") else "image/x-icon")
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
                    st = os.stat(fp)
                    items.append({
                        "name": fn,
                        "url": "/media/" + urllib.parse.quote(rel),
                        "is_video": fn.lower().endswith(".mp4"),
                        "mtime": st.st_mtime,
                        "date": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M:%S"),
                        "size_kb": max(1, int(st.st_size / 1024)),
                    })
            items.sort(key=lambda x: x["mtime"], reverse=True)
            self._send_json({"dir": rec_root, "files": items[:50]})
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
                        self.wfile.write(f.read(length))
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
            return

        m_snap = re.match(r"^/snapshot/(\d+)$", path)
        if m_snap:
            idx = int(m_snap.group(1))
            now_s = time.time()
            # Fast path: reuse live preview saved by ai_worker (0ms, no extra RTSP connection!)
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
                            sc = min(480.0 / max(w, 1), 480.0 / max(h, 1), 1.0)
                            sm = cv2.resize(fr, (int(w * sc), int(h * sc))) if sc < 1.0 else fr
                            ok_e, jpg = cv2.imencode(".jpg", sm, [cv2.IMWRITE_JPEG_QUALITY, 68])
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
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            frame = first
            try:
                while True:
                    h, w = frame.shape[:2]
                    sc = min(540.0 / max(w, 1), 540.0 / max(h, 1), 1.0)
                    small = cv2.resize(frame, (int(w * sc), int(h * sc))) if sc < 1.0 else frame
                    ok_enc, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 65])
                    if ok_enc:
                        data = jpg.tobytes()
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                    t_next = time.time() + 0.16
                    while time.time() < t_next:
                        if not cap.grab():
                            break
                        time.sleep(0.02)
                    ok, nf = cap.retrieve()
                    if not ok or nf is None:
                        break
                    frame = nf
            except Exception:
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
    lan = get_lan_ip()
    ts = get_tailscale_ip()
    print(f"MOBILE_SERVER_READY=http://{lan}:{args.port}/" + (f" (VPN: http://{ts}:{args.port}/)" if ts else ""), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
