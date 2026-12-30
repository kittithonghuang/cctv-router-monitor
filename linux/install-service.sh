#!/usr/bin/env bash
set -e
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_NAME="$(whoami)"

echo "============================================================"
echo "  ติดตั้งระบบทำงานเบื้องหลังอัตโนมัติ 24 ชม. + กันเครื่องหลับ"
echo "============================================================"

echo "[1/3] กำลังสร้างเซอร์วิส systemd (cctv-monitor.service)..."
sudo tee /etc/systemd/system/cctv-monitor.service >/dev/null <<EOF
[Unit]
Description=CCTV & Router AI Person Detection Monitor (24/7)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/.venv/bin/python $APP_DIR/run_all_headless.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

echo "[2/3] กำลังปิดโหมดพักเครื่อง (Sleep/Suspend/พับฝาโน้ตบุ๊ก) เพื่อให้บันทึกต่อ 24 ชม..."
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target >/dev/null 2>&1 || true
sudo mkdir -p /etc/systemd/logind.conf.d
sudo tee /etc/systemd/logind.conf.d/99-cctv-nosleep.conf >/dev/null <<EOF
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
IdleAction=ignore
EOF
sudo systemctl restart systemd-logind >/dev/null 2>&1 || true

echo "[3/3] กำลังเปิดใช้งานเซอร์วิส cctv-monitor อัตโนมัติทันที..."
sudo systemctl daemon-reload
sudo systemctl enable --now cctv-monitor.service

echo ""
echo "เสร็จเรียบร้อย! ระบบทำงานเบื้องหลัง 24 ชม. แล้ว:"
echo "  - ปิดหน้าต่างโปรแกรม / ล็อกจอ / พับฝาโน้ตบุ๊ก ก็ยังบันทึกและดูผ่านมือถือได้ตลอด"
echo "  - รีสตาร์ตเครื่องหรือไฟดับแล้วไฟมา (หากตั้ง BIOS Auto Power On) จะเริ่มรันเองทันที"
echo "  - หมายเหตุ: หากสั่งปิดเครื่องดับไฟ (Shutdown) โปรแกรมจะหยุดจนกว่าจะเปิดเครื่องใหม่"
echo ""
echo "เช็กสถานะ:  systemctl status cctv-monitor"
echo "ดู Log สด:  journalctl -u cctv-monitor -f"
echo "หยุดทำงาน:  sudo systemctl stop cctv-monitor"
echo "คืนค่า Sleep เดิม: sudo systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target && sudo rm -f /etc/systemd/logind.conf.d/99-cctv-nosleep.conf"
