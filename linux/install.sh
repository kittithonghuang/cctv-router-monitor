#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

echo "============================================================"
echo "  ติดตั้ง / อัปเดต CCTV & Router Monitor v1.6.1 สำหรับ Linux"
echo "============================================================"

# 1. ติดตั้งแพ็กเกจระบบที่จำเป็น (ข้ามอัตโนมัติหากมีครบแล้ว เพื่อให้อัปเดตไว)
NEED_SYS=0
for bin in python3 ffmpeg ping ip; do
    if ! command -v "$bin" >/dev/null 2>&1; then
        NEED_SYS=1
    fi
done
if ! python3 -c "import tkinter, venv" >/dev/null 2>&1; then
    NEED_SYS=1
fi

if [ "$NEED_SYS" -eq 1 ]; then
    if command -v apt-get >/dev/null 2>&1; then
        echo "[1/4] กำลังติดตั้งแพ็กเกจระบบ (Ubuntu/Debian/Mint/Raspberry Pi OS)..."
        sudo apt-get update
        sudo apt-get install -y python3 python3-venv python3-pip python3-tk ffmpeg libgl1 libglib2.0-0 iputils-ping iproute2
    elif command -v dnf >/dev/null 2>&1; then
        echo "[1/4] กำลังติดตั้งแพ็กเกจระบบ (Fedora/RHEL)..."
        sudo dnf install -y python3 python3-tkinter ffmpeg mesa-libGL glib2 iputils iproute
    elif command -v pacman >/dev/null 2>&1; then
        echo "[1/4] กำลังติดตั้งแพ็กเกจระบบ (Arch Linux)..."
        sudo pacman -Sy --noconfirm python tk ffmpeg iputils iproute2
    else
        echo "คำเตือน: ไม่พบ apt/dnf/pacman กรุณาตรวจสอบว่าติดตั้ง python3, python3-venv, python3-tk และ ffmpeg แล้ว"
    fi
else
    echo "[1/4] แพ็กเกจระบบพร้อมใช้งานครบแล้ว (ข้ามการติดตั้งซ้ำ)"
fi

# 2. สร้าง Python Virtual Environment (หากยังไม่มี)
if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
    echo "[2/4] กำลังสร้างสภาพแวดล้อม Python (.venv)..."
    python3 -m venv "$APP_DIR/.venv"
    "$APP_DIR/.venv/bin/python" -m pip install --upgrade pip
else
    echo "[2/4] พบสภาพแวดล้อม Python (.venv) เดิม — ใช้งานต่อได้ทันที"
fi

# 3. ติดตั้ง AI (YOLO11n + PyTorch CPU + OpenCV + Telegram) หากยังขาด
if "$APP_DIR/.venv/bin/python" -c "import torch, torchvision, ultralytics, cv2, requests, imageio_ffmpeg, qrcode, PIL" >/dev/null 2>&1; then
    echo "[3/4] ไลบรารี AI (YOLO11n + OpenCV + Telegram) พร้อมใช้งานครบแล้ว (ข้ามการดาวน์โหลดซ้ำ)"
else
    ARCH="$(uname -m)"
    echo "[3/4] กำลังติดตั้ง PyTorch + YOLO + OpenCV (สถาปัตยกรรม: $ARCH)..."
    if ! "$APP_DIR/.venv/bin/python" -c "import torch, torchvision" >/dev/null 2>&1; then
        if [ "$ARCH" = "x86_64" ]; then
            "$APP_DIR/.venv/bin/python" -m pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision
        else
            "$APP_DIR/.venv/bin/python" -m pip install torch torchvision
        fi
    fi
    "$APP_DIR/.venv/bin/python" -m pip install ultralytics opencv-python requests imageio-ffmpeg qrcode Pillow
fi

# 4. ตั้งสิทธิ์ไฟล์และสร้างไอคอนบนหน้าจอ Desktop
echo "[4/4] กำลังตั้งสิทธิ์ไฟล์และอัปเดตไอคอนเปิดโปรแกรมบน Desktop..."
chmod +x "$APP_DIR/start.sh" "$APP_DIR/install-service.sh" "$APP_DIR/setup-vpn.sh" "$APP_DIR/gui_linux.py" "$APP_DIR/run_all_headless.py" "$APP_DIR/ai_worker.py"

DESKTOP_CONTENT="[Desktop Entry]
Type=Application
Name=CCTV Router Monitor
Comment=ตรวจจับคนด้วย AI + บันทึกวิดีโอ + แจ้งเตือน Telegram
Exec=$APP_DIR/start.sh
Icon=$APP_DIR/app.png
Path=$APP_DIR
Terminal=false
Categories=Utility;Video;
"

mkdir -p "$HOME/.local/share/applications"
echo "$DESKTOP_CONTENT" > "$HOME/.local/share/applications/cctv-monitor.desktop"
chmod +x "$HOME/.local/share/applications/cctv-monitor.desktop"

if [ -d "$HOME/Desktop" ]; then
    echo "$DESKTOP_CONTENT" > "$HOME/Desktop/CCTV-Monitor.desktop"
    chmod +x "$HOME/Desktop/CCTV-Monitor.desktop"
    gio set "$HOME/Desktop/CCTV-Monitor.desktop" metadata::trusted true 2>/dev/null || true
fi

echo ""
echo "============================================================"
echo "  ติดตั้ง / อัปเดตเป็น v1.6.1 เสร็จสมบูรณ์แล้ว!"
echo "  • เปิดหน้าต่างโปรแกรม:      ./start.sh  (หรือคลิกไอคอนบน Desktop)"
echo "  • เปิดทำงานอัตโนมัติ 24 ชม.: ./install-service.sh"
echo "  • ตั้งค่า VPN เข้าบ้าน:      ./setup-vpn.sh"
echo "============================================================"
