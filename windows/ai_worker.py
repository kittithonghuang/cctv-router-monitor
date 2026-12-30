# -*- coding: utf-8 -*-
"""
CCTV AI Worker: Live Stream + Video Recording + YOLO Person Detection + Telegram Photo & Video Alerts
"""
import argparse
import base64
import collections
import datetime
import gc
import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000")
os.environ.setdefault("YOLO_VERBOSE", "False")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

import cv2
import numpy as np
import requests

cv2.setNumThreads(1)

THAI_DAYS = ["วันจันทร์", "วันอังคาร", "วันพุธ", "วันพฤหัสบดี", "วันศุกร์", "วันเสาร์", "วันอาทิตย์"]
THAI_MONTHS = [
    "", "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
    "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"
]

COMMON_RTSP_PATHS = [
    "stream1",
    "onvif1",
    "live/ch00_0",
    "live/ch00_1",
    "11",
    "12",
    "h264Preview_01_main",
    "h264/ch1/main/av_stream",
    "ch0_0.264",
    "cam/realmonitor?channel=1&subtype=0",
    "av0_0",
    "stream2",
    "onvif2",
    "",
]


LOG_FILE_PATH = ""
STOP_REQUESTED = False


def _handle_stop_signal(signum, frame):
    global STOP_REQUESTED
    STOP_REQUESTED = True


try:
    signal.signal(signal.SIGTERM, _handle_stop_signal)
    signal.signal(signal.SIGINT, _handle_stop_signal)
except Exception:
    pass


def log(msg: str) -> None:
    now = datetime.datetime.now().strftime("%H:%M:%S")
    line = f"[{now}] {msg}"
    print(line, flush=True)
    if LOG_FILE_PATH:
        try:
            with open(LOG_FILE_PATH, "a", encoding="utf-8") as lf:
                lf.write(line + "\n")
        except Exception:
            pass


def thai_date(dt: datetime.datetime) -> str:
    return f"{THAI_DAYS[dt.weekday()]}ที่ {dt.day} {THAI_MONTHS[dt.month]} {dt.year + 543}"


def build_rtsp_url(ip: str, user: str, password: str, path: str, port: int = 554) -> str:
    path_clean = (path or "").lstrip("/")
    if user:
        u = urllib.parse.quote(user, safe="")
        if password:
            p = urllib.parse.quote(password, safe="")
            auth = f"{u}:{p}@"
        else:
            auth = f"{u}@"
    else:
        auth = ""
    return f"rtsp://{auth}{ip}:{port}/{path_clean}"


def mask_rtsp(url: str) -> str:
    return re.sub(r"(rtsp://[^:@/]+):([^@/]+)@", r"\1:****@", url)


def query_onvif_rtsp(ip: str, user: str, password: str) -> list:
    """Query ONVIF media service for exact RTSP stream URIs."""
    urls = []
    for port in (8899, 80, 8080, 8000):
        endpoint = f"http://{ip}:{port}/onvif/media_service"
        try:
            # Build WS-Security UsernameToken digest header
            created = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            nonce_raw = os.urandom(16)
            nonce_b64 = base64.b64encode(nonce_raw).decode("ascii")
            digest = base64.b64encode(
                hashlib.sha1(nonce_raw + created.encode("utf-8") + (password or "").encode("utf-8")).digest()
            ).decode("ascii")
            sec_hdr = (
                f'<wsse:Security xmlns:wsse="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd" '
                f'xmlns:wsu="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">'
                f'<wsse:UsernameToken><wsse:Username>{user}</wsse:Username>'
                f'<wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{digest}</wsse:Password>'
                f'<wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{nonce_b64}</wsse:Nonce>'
                f'<wsu:Created>{created}</wsu:Created></wsse:UsernameToken></wsse:Security>'
            ) if user else ""

            profiles_body = (
                f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:trt="http://www.onvif.org/ver10/media/wsdl">'
                f'<s:Header>{sec_hdr}</s:Header><s:Body><trt:GetProfiles/></s:Body></s:Envelope>'
            )
            r = requests.post(
                endpoint, data=profiles_body.encode("utf-8"),
                headers={"Content-Type": "application/soap+xml; charset=utf-8"}, timeout=2.5
            )
            if r.status_code != 200:
                continue
            tokens = re.findall(r'Profiles[^>]*token="([^"]+)"', r.text)
            for tok in tokens[:2]:
                uri_body = (
                    f'<?xml version="1.0" encoding="UTF-8"?>'
                    f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
                    f'xmlns:trt="http://www.onvif.org/ver10/media/wsdl" xmlns:tt="http://www.onvif.org/ver10/schema">'
                    f'<s:Header>{sec_hdr}</s:Header><s:Body><trt:GetStreamUri>'
                    f'<trt:StreamSetup><tt:Stream>RTP-Unicast</tt:Stream><tt:Transport><tt:Protocol>RTSP</tt:Protocol></tt:Transport></trt:StreamSetup>'
                    f'<trt:ProfileToken>{tok}</trt:ProfileToken></trt:GetStreamUri></s:Body></s:Envelope>'
                )
                r2 = requests.post(
                    endpoint, data=uri_body.encode("utf-8"),
                    headers={"Content-Type": "application/soap+xml; charset=utf-8"}, timeout=2.5
                )
                for found in re.findall(r"rtsp://[^<\s]+", r2.text):
                    found = found.replace("&amp;", "&")
                    if found not in urls:
                        urls.append(found)
            if urls:
                break
        except Exception:
            continue
    return urls


def inject_auth(url: str, user: str, password: str) -> str:
    if not user or "@" in url.split("/", 3)[2]:
        return url
    parsed = urllib.parse.urlsplit(url)
    u = urllib.parse.quote(user, safe="")
    p = urllib.parse.quote(password, safe="") if password else ""
    auth = f"{u}:{p}@" if password else f"{u}@"
    return urllib.parse.urlunsplit((parsed.scheme, auth + parsed.netloc, parsed.path, parsed.query, parsed.fragment))


def try_open_rtsp(url: str, timeout_sec: float = 5.0):
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        cap.release()
        return None, None
    t0 = time.time()
    while time.time() - t0 < timeout_sec:
        ok, frame = cap.read()
        if ok and frame is not None and frame.size > 0:
            return cap, frame
        time.sleep(0.05)
    cap.release()
    return None, None


def resolve_camera_stream(cam: dict, config_path: str = "", cam_idx: int = -1):
    """Try configured path FIRST (fast!), then ONVIF GetStreamUri, then common RTSP paths."""
    ip = (cam.get("Ip") or "").strip()
    user = (cam.get("User") or "").strip()
    password = cam.get("Pass") or ""
    cfg_path = (cam.get("Path") or "stream1").strip().lstrip("/")

    # 1. Fast path: try configured path immediately without waiting on ONVIF ports!
    primary_url = build_rtsp_url(ip, user, password, cfg_path)
    log(f"กำลังลองเชื่อมต่อ: {mask_rtsp(primary_url)}")
    cap, frame = try_open_rtsp(primary_url, timeout_sec=4.0)
    if cap is not None:
        log(f"เชื่อมต่อภาพสำเร็จ: {mask_rtsp(primary_url)} ({frame.shape[1]}x{frame.shape[0]})")
        return cap, frame, primary_url, cfg_path

    candidates = []
    # 2. ONVIF discovered URIs (only if primary failed)
    for uri in query_onvif_rtsp(ip, user, password):
        full = inject_auth(uri, user, password)
        parsed = urllib.parse.urlsplit(full)
        rel = (parsed.path.lstrip("/") + (("?" + parsed.query) if parsed.query else ""))
        if full != primary_url:
            candidates.append((rel, full))
    # 3. Common paths
    for p in COMMON_RTSP_PATHS:
        u = build_rtsp_url(ip, user, password, p)
        if u != primary_url and all(x[1] != u for x in candidates):
            candidates.append((p, u))
    # 4. No-auth fallback on primary paths
    if user or password:
        for p in (cfg_path, "onvif1", "stream1", "live/ch00_0"):
            u = build_rtsp_url(ip, "", "", p)
            if all(x[1] != u for x in candidates):
                candidates.append((p, u))

    for rel_path, url in candidates:
        log(f"กำลังลองเชื่อมต่อ: {mask_rtsp(url)}")
        cap, frame = try_open_rtsp(url, timeout_sec=4.5)
        if cap is not None:
            log(f"เชื่อมต่อภาพสำเร็จ: {mask_rtsp(url)} ({frame.shape[1]}x{frame.shape[0]})")
            # Auto-save working path if different from config
            if config_path and cam_idx >= 0 and rel_path != cfg_path:
                try:
                    with open(config_path, "r", encoding="utf-8-sig") as f:
                        cfg = json.load(f)
                    if "Cameras" in cfg and cam_idx < len(cfg["Cameras"]):
                        cfg["Cameras"][cam_idx]["Path"] = rel_path
                        with open(config_path, "w", encoding="utf-8") as f:
                            json.dump(cfg, f, ensure_ascii=False, indent=4)
                        log(f"บันทึกเส้นทางภาพอัตโนมัติ: /{rel_path}")
                except Exception:
                    pass
            return cap, frame, url, rel_path
    return None, None, "", ""


def save_jpeg_unicode(out_path: str, img, quality: int = 90) -> bool:
    """Save JPEG safely to Unicode/Thai paths on Windows and Linux."""
    try:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            return False
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(buf.tobytes())
        return True
    except Exception as ex:
        log(f"บันทึกภาพไม่สำเร็จ ({os.path.basename(out_path)}): {ex}")
        return False


def get_ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.exists(p):
            return p
    except Exception:
        pass
    return shutil.which("ffmpeg") or ""


class ContinuousH264Writer:
    """Writes continuous H.264 MP4 segments via bundled/system FFmpeg (plays in mobile/web/VLC), with mp4v fallback."""

    def __init__(self, out_path: str, fps: float, width: int, height: int):
        self.out_path = out_path
        self.ew = max(2, (width // 2) * 2)
        self.eh = max(2, (height // 2) * 2)
        self.proc = None
        self.cv_writer = None
        self.frame_count = 0
        ffmpeg = get_ffmpeg_exe()
        if ffmpeg and os.path.exists(ffmpeg):
            try:
                cmd = [
                    ffmpeg, "-y",
                    "-f", "rawvideo", "-vcodec", "rawvideo",
                    "-pix_fmt", "bgr24", "-s", f"{self.ew}x{self.eh}",
                    "-r", f"{max(fps, 5.0):.2f}",
                    "-i", "-",
                    "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-crf", "28",
                    "-g", "20", "-keyint_min", "20",
                    "-pix_fmt", "yuv420p",
                    "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
                    out_path,
                ]
                self.proc = subprocess.Popen(
                    cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=0x08000000 if os.name == "nt" else 0,
                )
                return
            except Exception as ex:
                log(f"เปิดตัวบันทึก 24 ชม. H.264 ไม่สำเร็จ ใช้ mp4v แทน: {ex}")
                self.proc = None
        self.cv_writer = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*"mp4v"), max(fps, 5.0), (self.ew, self.eh))

    def is_alive(self) -> bool:
        if self.proc is not None:
            return self.proc.poll() is None and self.proc.stdin is not None
        return self.cv_writer is not None

    def write(self, frame) -> bool:
        if frame.shape[1] != self.ew or frame.shape[0] != self.eh:
            frame = cv2.resize(frame, (self.ew, self.eh))
        if self.proc is not None:
            try:
                if self.proc.poll() is None and self.proc.stdin is not None:
                    self.proc.stdin.write(frame.tobytes())
                    self.frame_count += 1
                    return True
            except Exception as ex:
                log(f"ตัวบันทึก H.264 หยุดกลางคัน จะเริ่มไฟล์ช่วงใหม่ให้อัตโนมัติ: {ex}")
                self.close()
                return False
        if self.cv_writer is not None:
            self.cv_writer.write(frame)
            self.frame_count += 1
            return True
        return False

    def close(self, final_path: str = ""):
        if self.proc is not None:
            p = self.proc
            self.proc = None
            try:
                if p.stdin:
                    p.stdin.flush()
                    p.stdin.close()
            except Exception:
                pass
            try:
                p.wait(timeout=15)
            except Exception:
                try:
                    p.terminate()
                    p.wait(timeout=3)
                except Exception:
                    try:
                        p.kill()
                    except Exception:
                        pass
        if self.cv_writer is not None:
            try:
                self.cv_writer.release()
            except Exception:
                pass
            self.cv_writer = None
        if final_path and final_path != self.out_path and os.path.exists(self.out_path) and os.path.getsize(self.out_path) > 0:
            try:
                os.replace(self.out_path, final_path)
                self.out_path = final_path
            except Exception as ex:
                log(f"เปลี่ยนชื่อไฟล์ช่วงเวลาไม่สำเร็จ: {ex}")
        return self.out_path


def write_mp4_clip(frames: list, out_path: str, fps: float = 10.0) -> bool:
    if not frames:
        return False
    h, w = frames[0].shape[:2]
    # Ensure even dimensions for H.264
    ew, eh = (w // 2) * 2, (h // 2) * 2
    ffmpeg = get_ffmpeg_exe()
    if ffmpeg and os.path.exists(ffmpeg):
        try:
            cmd = [
                ffmpeg, "-y",
                "-f", "rawvideo", "-vcodec", "rawvideo",
                "-pix_fmt", "bgr24", "-s", f"{ew}x{eh}",
                "-r", f"{max(fps, 5.0):.2f}",
                "-i", "-",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "27",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                out_path,
            ]
            proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=0x08000000 if os.name == "nt" else 0
            )
            for fr in frames:
                if fr.shape[1] != ew or fr.shape[0] != eh:
                    fr = cv2.resize(fr, (ew, eh))
                proc.stdin.write(fr.tobytes())
            proc.stdin.close()
            proc.wait(timeout=30)
            if proc.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 1000:
                return True
        except Exception as ex:
            log(f"เข้ารหัส H.264 ไม่สำเร็จ ใช้ mp4v แทน: {ex}")

    # Fallback: OpenCV mp4v
    try:
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(out_path, fourcc, max(fps, 5.0), (ew, eh))
        for fr in frames:
            if fr.shape[1] != ew or fr.shape[0] != eh:
                fr = cv2.resize(fr, (ew, eh))
            writer.write(fr)
        writer.release()
        return os.path.exists(out_path) and os.path.getsize(out_path) > 1000
    except Exception:
        return False


def send_telegram_photo(token: str, chat_id: str, photo_path: str, caption: str) -> bool:
    if not token or not chat_id:
        return False
    try:
        with open(photo_path, "rb") as f:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={"chat_id": chat_id, "caption": caption[:1024]},
                files={"photo": f},
                timeout=20,
            )
        if r.status_code == 200 and r.json().get("ok"):
            log("ส่งภาพแจ้งเตือนเข้า Telegram สำเร็จ")
            return True
        log(f"ส่งภาพเข้า Telegram ไม่สำเร็จ: {r.text[:160]}")
    except Exception as ex:
        log(f"เกิดข้อผิดพลาดส่งภาพ Telegram: {ex}")
    return False


def send_telegram_video(token: str, chat_id: str, video_path: str, caption: str, duration: int = 10) -> bool:
    if not token or not chat_id:
        return False
    try:
        with open(video_path, "rb") as f:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendVideo",
                data={"chat_id": chat_id, "caption": caption[:1024], "duration": max(1, int(duration)), "supports_streaming": "true"},
                files={"video": f},
                timeout=60,
            )
        if r.status_code == 200 and r.json().get("ok"):
            log("ส่งคลิปวิดีโอเข้า Telegram สำเร็จ")
            return True
        log(f"ส่งคลิปเข้า Telegram ไม่สำเร็จ: {r.text[:160]}")
    except Exception as ex:
        log(f"เกิดข้อผิดพลาดส่งคลิป Telegram: {ex}")
    return False


def describe_zone(cx_norm: float) -> str:
    if cx_norm < 0.35:
        return "ฝั่งซ้ายของภาพ"
    if cx_norm > 0.65:
        return "ฝั่งขวาของภาพ"
    return "บริเวณกลางภาพ"


def describe_movement(start_x: float, end_x: float) -> str:
    dx = end_x - start_x
    if dx > 0.12:
        return "เคลื่อนไหวจากซ้ายไปขวา"
    if dx < -0.12:
        return "เคลื่อนไหวจากขวาไปซ้าย"
    return f"เคลื่อนไหว/ปรากฏตัวอยู่{describe_zone(end_x)}"


def draw_overlay(frame, boxes, cam_label: str, is_recording: bool = False):
    img = frame.copy()
    h, w = img.shape[:2]
    # Top translucent bar
    overlay = img.copy()
    cv2.rectangle(overlay, (0, 0), (w, 34), (15, 23, 42), -1)
    cv2.addWeighted(overlay, 0.72, img, 0.28, 0, img)
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cv2.putText(img, f"{cam_label}  |  {ts}", (10, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (240, 248, 255), 2, cv2.LINE_AA)
    if is_recording:
        cv2.circle(img, (w - 68, 17), 6, (40, 40, 240), -1)
        cv2.putText(img, "REC", (w - 56, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (80, 90, 255), 2, cv2.LINE_AA)
    for (x1, y1, x2, y2, conf) in boxes:
        cv2.rectangle(img, (x1, y1), (x2, y2), (34, 197, 94), 2)
        lbl = f"PERSON {int(conf * 100)}%"
        (tw, th), _ = cv2.getTextSize(lbl, cv2.FONT_HERSHEY_SIMPLEX, 0.58, 2)
        ty = max(y1 - 8, th + 38)
        cv2.rectangle(img, (x1, ty - th - 6), (x1 + tw + 8, ty + 4), (22, 163, 74), -1)
        cv2.putText(img, lbl, (x1 + 4, ty - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 2, cv2.LINE_AA)
    return img


def load_yolo_model(script_dir: str):
    import torch
    torch.set_num_threads(1)
    try:
        torch.set_num_interop_threads(1)
    except Exception:
        pass
    from ultralytics import YOLO
    model_dir = os.path.join(script_dir, "models")
    os.makedirs(model_dir, exist_ok=True)
    model_path = os.path.join(model_dir, "yolo11n.pt")
    log("กำลังโหลดโมเดล AI ตรวจจับคน (YOLO11n — โหมดประหยัด CPU สูงสุด)...")
    model = YOLO(model_path)
    log("โหลดโมเดล AI ตรวจจับคนพร้อมใช้งานแล้ว (ตรวจความเคลื่อนไหวก่อนรัน AI)")
    return model


def get_record_root(cfg: dict, script_dir: str) -> str:
    custom = (cfg.get("RecordDir") or "").strip()
    rec_root = custom if custom else os.path.join(script_dir, "recordings")
    os.makedirs(rec_root, exist_ok=True)
    return rec_root


def cleanup_old_recordings(rec_root: str, keep_days: int) -> None:
    if keep_days <= 0:
        return
    cutoff = datetime.date.today() - datetime.timedelta(days=keep_days)
    try:
        for name in os.listdir(rec_root):
            full = os.path.join(rec_root, name)
            if os.path.isdir(full) and re.match(r"^\d{4}-\d{2}-\d{2}$", name):
                try:
                    d = datetime.date.fromisoformat(name)
                    if d < cutoff:
                        import shutil
                        shutil.rmtree(full, ignore_errors=True)
                        log(f"ลบโฟลเดอร์บันทึกเก่าอัตโนมัติ: {name}")
                except Exception:
                    pass
    except Exception:
        pass


def run_watch(cfg: dict, cam_idx: int, config_path: str, show_window: bool, detect_enabled: bool, continuous_rec: bool, seg_sec: int = 600):
    script_dir = os.path.dirname(os.path.abspath(config_path))
    cam = cfg["Cameras"][cam_idx]
    cam_name = cam.get("Name") or f"กล้อง {cam_idx + 1}"
    cam_ip = cam.get("Ip") or ""
    cam_ascii = f"CAM {cam_idx + 1} ({cam_ip})"
    tg = cfg.get("Telegram") or {}
    tg_token = (tg.get("BotToken") or "").strip()
    tg_chat = str(tg.get("ChatId") or "").strip()
    cooldown_sec = max(10, int(tg.get("CooldownSec") or 30))
    seg_sec = max(5, int(seg_sec or 600))
    seg_min_lbl = f"{seg_sec // 60} นาที" if seg_sec >= 60 else f"{seg_sec} วินาที"
    clip_post_sec = 7.0
    pre_buf_sec = 3.0

    rec_root = get_record_root(cfg, script_dir)
    keep_days = int(cfg.get("RetentionDays") or 0)
    cleanup_old_recordings(rec_root, keep_days)

    model = load_yolo_model(script_dir) if detect_enabled else None

    if detect_enabled and not (tg_token and tg_chat):
        log("หมายเหตุ: ยังไม่ได้ตั้งค่า Telegram (ระบบจะตรวจจับคนและบันทึกภาพ+คลิปลงเครื่องให้ก่อน)")

    while not STOP_REQUESTED:
        cap, first_frame, stream_url, _ = resolve_camera_stream(cam, config_path, cam_idx)
        if STOP_REQUESTED:
            if cap is not None:
                cap.release()
            break
        if cap is None:
            log(f"{cam_name}: เชื่อมต่อภาพไม่ได้ จะลองใหม่อีกครั้งใน 8 วินาที (เช็กรหัสผ่านกล้องหรือสาย LAN)")
            for _ in range(16):
                if STOP_REQUESTED:
                    break
                time.sleep(0.5)
            continue

        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        target_fps = 8.0
        pre_buf_sec = 2.5
        pre_buffer = collections.deque(maxlen=int(target_fps * pre_buf_sec))
        last_buf_time = 0.0
        last_snap_save_time = 0.0
        snap_preview_path = os.path.join(script_dir, "logs", f"cam{cam_idx + 1}_live.jpg")
        os.makedirs(os.path.dirname(snap_preview_path), exist_ok=True)
        last_infer_time = 0.0
        last_full_check_time = 0.0
        last_alert_time = 0.0
        last_boxes = []
        prev_tiny_gray = None

        # Event recording state
        event_active = False
        event_frames = []
        event_start_dt = None
        event_clip_start_dt = None
        event_last_seen_t = 0.0
        event_end_t = 0.0
        event_max_persons = 0
        event_best_conf = 0.0
        event_start_x = 0.5
        event_end_x = 0.5
        event_photo_path = ""

        # Continuous recording state
        cont_writer = None
        cont_seg_mono = 0.0
        cont_seg_start_dt = None
        cont_seg_dir = ""
        last_cleanup_time = time.monotonic()
        if continuous_rec:
            mode_lbl = "AI + บันทึกตลอดเวลา" if detect_enabled else "บันทึกตลอดเวลา (ประหยัด CPU)"
            log(f"{cam_name}: เริ่มทำงานโหมด {mode_lbl} (เก็บแยกในโฟลเดอร์ บันทึกตลอดเวลา แบ่งทุก {seg_min_lbl})")

        def finish_cont_segment(end_dt):
            nonlocal cont_writer, cont_seg_start_dt, cont_seg_dir
            if cont_writer is None:
                return
            w = cont_writer
            cont_writer = None
            s_dt = cont_seg_start_dt or end_dt
            day_str = s_dt.strftime("%Y-%m-%d")
            s_time = s_dt.strftime("%H-%M-%S")
            e_time = end_dt.strftime("%H-%M-%S")
            final_name = f"cam{cam_idx + 1}_บันทึกตลอดเวลา_วันที่_{day_str}_เวลา_{s_time}_ถึง_{e_time}.mp4"
            final_path = os.path.join(cont_seg_dir, final_name) if cont_seg_dir else ""
            saved = w.close(final_path)
            log(f"{cam_name}: บันทึกช่วงเวลาเสร็จสิ้น -> {day_str}/บันทึกตลอดเวลา/{os.path.basename(saved)}")

        win_title = f"CCTV Live - Cam {cam_idx + 1} ({cam_ip}) [Press Q to close]"
        frame = first_frame
        shared_state = {"frame": first_frame, "want_clip": False}
        stop_tg = threading.Event()

        # Remote Telegram commands (/status, /snap, /clip) on primary camera
        if detect_enabled and cam_idx == 0 and tg_token and tg_chat:
            def tg_command_loop():
                offset = 0
                try:
                    r0 = requests.get(f"https://api.telegram.org/bot{tg_token}/getUpdates", timeout=8).json()
                    if r0.get("ok") and r0.get("result"):
                        offset = r0["result"][-1]["update_id"] + 1
                except Exception:
                    pass
                while not stop_tg.is_set():
                    try:
                        resp = requests.get(
                            f"https://api.telegram.org/bot{tg_token}/getUpdates",
                            params={"offset": offset, "timeout": 15},
                            timeout=20,
                        ).json()
                        if resp.get("ok"):
                            for upd in resp.get("result", []):
                                offset = upd["update_id"] + 1
                                msg = upd.get("message") or {}
                                cid = str((msg.get("chat") or {}).get("id", ""))
                                text = (msg.get("text") or "").strip().lower()
                                if cid != tg_chat or not text:
                                    continue
                                now_c = datetime.datetime.now()
                                if text.startswith("/status"):
                                    requests.post(
                                        f"https://api.telegram.org/bot{tg_token}/sendMessage",
                                        data={"chat_id": tg_chat, "text": f"✅ ระบบทำงานปกติ\n📹 {cam_name} ({cam_ip})\n📅 {thai_date(now_c)}\n⏰ {now_c.strftime('%H:%M:%S')} น.\nคำสั่งที่ใช้ได้: /snap (ขอรูปสด), /clip (ขอคลิป 10 วิ), /status"},
                                        timeout=10,
                                    )
                                elif text.startswith("/snap") or text.startswith("/photo"):
                                    fr = shared_state.get("frame")
                                    if fr is not None:
                                        ddir = os.path.join(rec_root, now_c.strftime("%Y-%m-%d"), "แจ้งเตือนตรวจพบคน")
                                        os.makedirs(ddir, exist_ok=True)
                                        sp = os.path.join(ddir, f"snap_cam{cam_idx + 1}_{now_c.strftime('%H%M%S')}.jpg")
                                        save_jpeg_unicode(sp, draw_overlay(fr, [], cam_ascii, is_recording=False), 90)
                                        send_telegram_photo(tg_token, tg_chat, sp, f"📸 ภาพสดตามคำสั่ง — {cam_name}\n📅 {thai_date(now_c)} เวลา {now_c.strftime('%H:%M:%S')} น.")
                                elif text.startswith("/clip"):
                                    shared_state["want_clip"] = True
                                    requests.post(
                                        f"https://api.telegram.org/bot{tg_token}/sendMessage",
                                        data={"chat_id": tg_chat, "text": f"🎬 รับคำสั่งแล้ว กำลังบันทึกคลิปสด 10 วินาทีจาก {cam_name}..."},
                                        timeout=10,
                                    )
                    except Exception:
                        time.sleep(3)

            threading.Thread(target=tg_command_loop, daemon=True).start()

        if detect_enabled and continuous_rec:
            run_mode_txt = f"ตรวจจับคน + บันทึกตลอดเวลา (แบ่งไฟล์ทุก {seg_min_lbl}) + Telegram"
        elif detect_enabled:
            run_mode_txt = "ตรวจจับคน + บันทึกคลิป + Telegram"
        elif continuous_rec:
            run_mode_txt = f"บันทึกวิดีโอต่อเนื่องตลอดเวลา (แบ่งไฟล์ทุก {seg_min_lbl})"
        else:
            run_mode_txt = "ดูภาพสด"
        log(f"{cam_name}: เริ่มทำงานแล้ว ({run_mode_txt})")

        try:
            while not STOP_REQUESTED:
                now_t = time.time()
                now_mono = time.monotonic()
                now_dt = datetime.datetime.now()
                fh, fw = frame.shape[:2]
                work_scale = min(640.0 / max(fw, 1), 640.0 / max(fh, 1), 1.0)
                work_frame = cv2.resize(frame, (int(fw * work_scale), int(fh * work_scale))) if work_scale < 1.0 else frame
                shared_state["frame"] = work_frame
                if (now_t - last_snap_save_time) >= 5.0:
                    last_snap_save_time = now_t
                    try:
                        tmp_p = snap_preview_path + ".tmp.jpg"
                        if save_jpeg_unicode(tmp_p, work_frame, 68):
                            os.replace(tmp_p, snap_preview_path)
                    except Exception:
                        pass

                if shared_state["want_clip"] and not event_active:
                    shared_state["want_clip"] = False
                    event_active = True
                    event_start_dt = now_dt
                    event_clip_start_dt = now_dt - datetime.timedelta(seconds=len(pre_buffer) / target_fps)
                    event_last_seen_t = now_t
                    event_end_t = now_t + clip_post_sec
                    event_max_persons = 0
                    event_best_conf = 0.0
                    event_start_x = 0.5
                    event_end_x = 0.5
                    event_frames = list(pre_buffer)

                # Ultra-fast motion pre-filter (160x120 grayscale diff ~0.2ms) -> runs YOLO ONLY on motion (or every 5s safety check)
                if detect_enabled and model is not None and (now_t - last_infer_time) >= 0.5:
                    tiny = cv2.cvtColor(cv2.resize(work_frame, (160, 120)), cv2.COLOR_BGR2GRAY)
                    tiny = cv2.GaussianBlur(tiny, (5, 5), 0)
                    has_motion = True
                    if prev_tiny_gray is not None:
                        diff = cv2.absdiff(prev_tiny_gray, tiny)
                        changed = int(np.count_nonzero(diff > 18))
                        has_motion = changed > 65
                    prev_tiny_gray = tiny

                    need_ai = has_motion or event_active or ((now_t - last_full_check_time) >= 5.0)
                    if need_ai:
                        last_infer_time = now_t
                        if not has_motion:
                            last_full_check_time = now_t
                        res = model.predict(work_frame, classes=[0], conf=0.45, imgsz=320, verbose=False)[0]
                        boxes = []
                        h, w = work_frame.shape[:2]
                        if res.boxes is not None and len(res.boxes) > 0:
                            for b in res.boxes:
                                x1, y1, x2, y2 = [int(v) for v in b.xyxy[0].tolist()]
                                conf = float(b.conf[0])
                                boxes.append((x1, y1, x2, y2, conf))
                        last_boxes = boxes
                    else:
                        last_infer_time = now_t
                        last_boxes = []
                        boxes = []

                    if boxes:
                        count = len(boxes)
                        top_conf = max(b[4] for b in boxes)
                        cx_norm = ((boxes[0][0] + boxes[0][2]) / 2.0) / max(w, 1)

                        if event_active:
                            event_last_seen_t = now_t
                            event_max_persons = max(event_max_persons, count)
                            event_best_conf = max(event_best_conf, top_conf)
                            event_end_x = cx_norm
                        elif (now_t - last_alert_time) >= cooldown_sec:
                            # Trigger new person event!
                            event_active = True
                            last_alert_time = now_t
                            event_start_dt = now_dt
                            event_clip_start_dt = now_dt - datetime.timedelta(seconds=len(pre_buffer) / target_fps)
                            event_last_seen_t = now_t
                            event_end_t = now_t + clip_post_sec
                            event_max_persons = count
                            event_best_conf = top_conf
                            event_start_x = cx_norm
                            event_end_x = cx_norm
                            event_frames = list(pre_buffer)

                            day_str = now_dt.strftime("%Y-%m-%d")
                            alert_dir = os.path.join(rec_root, day_str, "แจ้งเตือนตรวจพบคน")
                            os.makedirs(alert_dir, exist_ok=True)
                            t_str = now_dt.strftime("%H-%M-%S")
                            event_photo_path = os.path.join(alert_dir, f"cam{cam_idx + 1}_แจ้งเตือน_วันที่_{day_str}_เวลา_{t_str}.jpg")
                            snap = draw_overlay(work_frame, boxes, cam_ascii, is_recording=True)
                            save_jpeg_unicode(event_photo_path, snap, 90)

                            zone_txt = describe_zone(cx_norm)
                            log(f"ตรวจพบคน! {cam_name}: {count} คน ({int(top_conf * 100)}%) {zone_txt} — บันทึกภาพและกำลังอัดคลิป 10 วิ")

                            if tg_token and tg_chat:
                                photo_caption = (
                                    f"🚨 ตรวจพบคน! {cam_name}\n"
                                    f"📅 วันที่: {thai_date(now_dt)}\n"
                                    f"⏰ เวลาที่พบ: {now_dt.strftime('%H:%M:%S')} น.\n"
                                    f"👤 รายละเอียด: พบบุคคล {count} คน (ความมั่นใจ {int(top_conf * 100)}%) {zone_txt}\n"
                                    f"📍 กล้อง IP: {cam_ip}\n"
                                    f"🎬 กำลังบันทึกคลิปวิดีโอสั้น จะส่งตามไปภายใน 10 วินาที..."
                                )
                                threading.Thread(
                                    target=send_telegram_photo,
                                    args=(tg_token, tg_chat, event_photo_path, photo_caption),
                                    daemon=True,
                                ).start()

                # Buffer frames at ~10 FPS for pre-buffer & event clip (only draw overlay when needed)
                need_buf = (now_t - last_buf_time) >= (1.0 / target_fps)
                display_frame = draw_overlay(work_frame, last_boxes if detect_enabled else [], cam_ascii, is_recording=(event_active or continuous_rec)) if (need_buf or show_window) else None

                if need_buf:
                    last_buf_time = now_t
                    rec_fr = display_frame
                    pre_buffer.append(rec_fr)
                    if event_active:
                        event_frames.append(rec_fr)
                    if continuous_rec:
                        if (now_mono - last_cleanup_time) >= 3600:
                            last_cleanup_time = now_mono
                            cleanup_old_recordings(rec_root, keep_days)
                        day_changed = (cont_seg_start_dt is not None and cont_seg_start_dt.strftime("%Y-%m-%d") != now_dt.strftime("%Y-%m-%d"))
                        need_new_seg = (
                            cont_writer is None
                            or not cont_writer.is_alive()
                            or (now_mono - cont_seg_mono) >= seg_sec
                            or day_changed
                        )
                        if need_new_seg:
                            if cont_writer is not None:
                                finish_cont_segment(now_dt)
                            day_str = now_dt.strftime("%Y-%m-%d")
                            cont_seg_dir = os.path.join(rec_root, day_str, "บันทึกตลอดเวลา")
                            os.makedirs(cont_seg_dir, exist_ok=True)
                            cont_seg_start_dt = now_dt
                            s_time = now_dt.strftime("%H-%M-%S")
                            est_end = (now_dt + datetime.timedelta(seconds=seg_sec)).strftime("%H-%M-%S")
                            cname = f"cam{cam_idx + 1}_บันทึกตลอดเวลา_วันที่_{day_str}_เวลา_{s_time}_ถึง_{est_end}.mp4"
                            cpath = os.path.join(cont_seg_dir, cname)
                            ch, cw = rec_fr.shape[:2]
                            cont_writer = ContinuousH264Writer(cpath, target_fps, cw, ch)
                            cont_seg_mono = now_mono
                            log(f"{cam_name}: เริ่มบันทึกตลอดเวลา -> {day_str}/บันทึกตลอดเวลา/{cname}")
                        cont_writer.write(rec_fr)

                # Finish event clip & send video to Telegram
                if event_active and now_t >= event_end_t:
                    event_active = False
                    clip_frames = list(event_frames)
                    event_frames = []
                    clip_end_dt = now_dt
                    seen_sec = max(1.0, event_last_seen_t - event_start_dt.timestamp())
                    clip_sec = max(1.0, len(clip_frames) / target_fps)
                    move_txt = describe_movement(event_start_x, event_end_x)

                    day_str = event_start_dt.strftime("%Y-%m-%d")
                    alert_dir = os.path.join(rec_root, day_str, "แจ้งเตือนตรวจพบคน")
                    os.makedirs(alert_dir, exist_ok=True)
                    t_start = event_start_dt.strftime("%H-%M-%S")
                    t_end = clip_end_dt.strftime("%H-%M-%S")
                    vname = f"cam{cam_idx + 1}_แจ้งเตือน_วันที่_{day_str}_เวลา_{t_start}_ถึง_{t_end}.mp4"
                    vpath = os.path.join(alert_dir, vname)

                    if event_max_persons > 0:
                        vid_caption = (
                            f"🎥 คลิปเหตุการณ์ตรวจพบคน — {cam_name}\n"
                            f"📅 วันที่: {thai_date(event_start_dt)}\n"
                            f"⏰ ช่วงเวลา: {event_clip_start_dt.strftime('%H:%M:%S')} – {clip_end_dt.strftime('%H:%M:%S')} น.\n"
                            f"🕒 เริ่มตรวจพบ: {event_start_dt.strftime('%H:%M:%S')} น.\n"
                            f"⏱️ ระยะเวลาที่พบ: ประมาณ {seen_sec:.1f} วินาที (คลิปยาว {clip_sec:.0f} วินาที)\n"
                            f"👤 พฤติกรรม: พบบุคคลสูงสุด {event_max_persons} คน (ความมั่นใจ {int(event_best_conf * 100)}%) {move_txt}\n"
                            f"📍 กล้อง IP: {cam_ip}\n"
                            f"💾 ไฟล์ในเครื่อง: {vname}"
                        )
                    else:
                        vid_caption = (
                            f"🎥 คลิปสดตามคำสั่ง — {cam_name}\n"
                            f"📅 วันที่: {thai_date(event_start_dt)}\n"
                            f"⏰ ช่วงเวลา: {event_clip_start_dt.strftime('%H:%M:%S')} – {clip_end_dt.strftime('%H:%M:%S')} น. (ยาว {clip_sec:.0f} วินาที)\n"
                            f"📍 กล้อง IP: {cam_ip}"
                        )

                    def finalize_clip(frames_copy, out_file, cap_text, dur, tok, cid):
                        try:
                            if write_mp4_clip(frames_copy, out_file, target_fps):
                                log(f"บันทึกคลิปวิดีโอสำเร็จ: {os.path.basename(out_file)}")
                                if tok and cid:
                                    send_telegram_video(tok, cid, out_file, cap_text, int(round(dur)))
                            else:
                                log("บันทึกไฟล์วิดีโอไม่สำเร็จ")
                        finally:
                            frames_copy.clear()
                            gc.collect()

                    threading.Thread(
                        target=finalize_clip,
                        args=(clip_frames, vpath, vid_caption, clip_sec, tg_token, tg_chat),
                        daemon=True,
                    ).start()

                if show_window:
                    dh, dw = display_frame.shape[:2]
                    dscale = min(1100.0 / max(dw, 1), 760.0 / max(dh, 1), 1.0)
                    shown = cv2.resize(display_frame, (int(dw * dscale), int(dh * dscale))) if dscale < 1.0 else display_frame
                    cv2.namedWindow(win_title, cv2.WINDOW_NORMAL)
                    cv2.imshow(win_title, shown)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), ord("Q"), 27):
                        return
                    if cv2.getWindowProperty(win_title, cv2.WND_PROP_VISIBLE) < 1:
                        return

                # Pace frame reads to ~8 FPS via grab() to avoid decoding 25-30 FPS of 4K HEVC unnecessarily
                if not show_window:
                    next_due = last_buf_time + (1.0 / target_fps)
                    while time.time() < next_due and not STOP_REQUESTED:
                        if not cap.grab():
                            break
                        time.sleep(0.02)
                    if STOP_REQUESTED:
                        break
                    ok, next_frame = cap.retrieve()
                else:
                    ok, next_frame = cap.read()
                if not ok or next_frame is None:
                    log(f"{cam_name}: สัญญาณภาพขาดหาย กำลังเชื่อมต่อใหม่...")
                    break
                frame = next_frame
        finally:
            stop_tg.set()
            cap.release()
            if cont_writer is not None:
                finish_cont_segment(datetime.datetime.now())
            if show_window:
                cv2.destroyAllWindows()
        if show_window and not detect_enabled:
            time.sleep(2)


def run_test_alert(cfg: dict, cam_idx: int, config_path: str):
    script_dir = os.path.dirname(os.path.abspath(config_path))
    cam = cfg["Cameras"][cam_idx]
    cam_name = cam.get("Name") or f"กล้อง {cam_idx + 1}"
    cam_ip = cam.get("Ip") or ""
    cam_ascii = f"CAM {cam_idx + 1} ({cam_ip})"
    tg = cfg.get("Telegram") or {}
    tg_token = (tg.get("BotToken") or "").strip()
    tg_chat = str(tg.get("ChatId") or "").strip()
    if not (tg_token and tg_chat):
        log("ยังไม่ได้บันทึก Bot Token หรือ Chat ID ลงใน config.json")
        return False

    rec_root = get_record_root(cfg, script_dir)
    cap, first_frame, _, _ = resolve_camera_stream(cam, config_path, cam_idx)
    if cap is None:
        log("เชื่อมต่อภาพจากกล้องไม่ได้")
        return False

    model = load_yolo_model(script_dir)
    start_dt = datetime.datetime.now()
    day_str = start_dt.strftime("%Y-%m-%d")
    alert_dir = os.path.join(rec_root, day_str, "แจ้งเตือนตรวจพบคน")
    os.makedirs(alert_dir, exist_ok=True)
    t_str = start_dt.strftime("%H-%M-%S")

    # Run YOLO on first frame
    res = model.predict(first_frame, classes=[0], conf=0.45, imgsz=416, verbose=False)[0]
    boxes = []
    if res.boxes is not None and len(res.boxes) > 0:
        for b in res.boxes:
            x1, y1, x2, y2 = [int(v) for v in b.xyxy[0].tolist()]
            boxes.append((x1, y1, x2, y2, float(b.conf[0])))

    photo_name = f"test_cam{cam_idx + 1}_แจ้งเตือน_วันที่_{day_str}_เวลา_{t_str}.jpg"
    photo_path = os.path.join(alert_dir, photo_name)
    snap = draw_overlay(first_frame, boxes, cam_ascii, is_recording=True)
    save_jpeg_unicode(photo_path, snap, 90)

    detect_txt = (
        f"ตรวจพบบุคคล {len(boxes)} คน (ความมั่นใจ {int(max(b[4] for b in boxes) * 100)}%)"
        if boxes else "ไม่พบบุคคลในเฟรมขณะทดสอบ (ระบบ AI ทำงานปกติ)"
    )
    photo_cap = (
        f"📸 ทดสอบส่งภาพจริง — {cam_name}\n"
        f"📅 วันที่: {thai_date(start_dt)}\n"
        f"⏰ เวลา: {start_dt.strftime('%H:%M:%S')} น.\n"
        f"👤 ผลวิเคราะห์ AI: {detect_txt}\n"
        f"📍 กล้อง IP: {cam_ip}\n"
        f"🎬 กำลังอัดคลิปวิดีโอสั้น 5 วินาทีส่งตามไปทันที..."
    )
    ok_photo = send_telegram_photo(tg_token, tg_chat, photo_path, photo_cap)

    # Record 5 seconds of real frames (~10 fps)
    frames = []
    target_fps = 10.0
    t_end = time.time() + 5.0
    last_grab = 0.0
    cur_frame = first_frame
    try:
        while time.time() < t_end:
            now_t = time.time()
            if (now_t - last_grab) >= (1.0 / target_fps):
                last_grab = now_t
                vis = draw_overlay(cur_frame, boxes, cam_ascii, is_recording=True)
                rh, rw = vis.shape[:2]
                scale = min(960.0 / max(rw, 1), 720.0 / max(rh, 1), 1.0)
                if scale < 1.0:
                    vis = cv2.resize(vis, (int(rw * scale), int(rh * scale)))
                frames.append(vis)
            ok, nf = cap.read()
            if ok and nf is not None:
                cur_frame = nf
    finally:
        cap.release()

    end_dt = datetime.datetime.now()
    clip_sec = max(1.0, len(frames) / target_fps)
    vid_name = f"test_cam{cam_idx + 1}_แจ้งเตือน_วันที่_{day_str}_เวลา_{t_str}_ถึง_{end_dt.strftime('%H-%M-%S')}.mp4"
    vid_path = os.path.join(alert_dir, vid_name)
    ok_vid = False
    if write_mp4_clip(frames, vid_path, target_fps):
        vid_cap = (
            f"🎥 ทดสอบส่งคลิปวิดีโอจริง — {cam_name}\n"
            f"📅 วันที่: {thai_date(start_dt)}\n"
            f"⏰ ช่วงเวลา: {start_dt.strftime('%H:%M:%S')} – {end_dt.strftime('%H:%M:%S')} น.\n"
            f"⏱️ ความยาวคลิป: {clip_sec:.1f} วินาที\n"
            f"👤 ผลวิเคราะห์ AI: {detect_txt}\n"
            f"📍 กล้อง IP: {cam_ip}\n"
            f"💾 ไฟล์ในเครื่อง: {vid_name}"
        )
        ok_vid = send_telegram_video(tg_token, tg_chat, vid_path, vid_cap, int(round(clip_sec)))
    print(f"TEST_RESULT=photo:{ok_photo},video:{ok_vid},persons:{len(boxes)},file:{vid_name}", flush=True)
    return ok_photo and ok_vid


def main():
    global LOG_FILE_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--cam", type=int, default=0)
    ap.add_argument("--mode", choices=["live", "watch", "record", "probe", "test-alert"], default="watch")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--continuous", action="store_true")
    ap.add_argument("--seg-sec", type=int, default=600)
    ap.add_argument("--log", default="")
    args = ap.parse_args()

    if args.log:
        os.makedirs(os.path.dirname(os.path.abspath(args.log)), exist_ok=True)
        LOG_FILE_PATH = args.log

    with open(args.config, "r", encoding="utf-8-sig") as f:
        cfg = json.load(f)

    if args.cam < 0 or args.cam >= len(cfg.get("Cameras", [])):
        log("ไม่พบช่องกล้องที่ระบุ")
        sys.exit(1)

    if args.mode == "probe":
        cap, frame, url, rel = resolve_camera_stream(cfg["Cameras"][args.cam], args.config, args.cam)
        if cap is not None:
            cap.release()
            print("PROBE_OK=" + json.dumps({"path": rel, "width": int(frame.shape[1]), "height": int(frame.shape[0])}, ensure_ascii=False))
            sys.exit(0)
        print("PROBE_FAIL")
        sys.exit(2)

    if args.mode == "test-alert":
        ok = run_test_alert(cfg, args.cam, args.config)
        sys.exit(0 if ok else 3)

    if args.mode == "live":
        run_watch(cfg, args.cam, args.config, show_window=True, detect_enabled=False, continuous_rec=args.continuous, seg_sec=args.seg_sec)
    elif args.mode == "record":
        run_watch(cfg, args.cam, args.config, show_window=False, detect_enabled=False, continuous_rec=True, seg_sec=args.seg_sec)
    else:
        cont = args.continuous or bool(cfg["Cameras"][args.cam].get("ContinuousRecord"))
        run_watch(cfg, args.cam, args.config, show_window=args.show, detect_enabled=True, continuous_rec=cont, seg_sec=args.seg_sec)


if __name__ == "__main__":
    main()
