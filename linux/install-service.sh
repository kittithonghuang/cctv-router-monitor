#!/usr/bin/env bash
set -e
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_NAME="$(whoami)"

echo "กำลังติดตั้งเซอร์วิสทำงานอัตโนมัติ 24 ชม. (cctv-monitor.service)..."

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

sudo systemctl daemon-reload
sudo systemctl enable --now cctv-monitor.service

echo ""
echo "เปิดทำงานอัตโนมัติ 24 ชม. เรียบร้อยแล้ว! (เปิดเครื่องใหม่ก็รันเองทันที)"
echo "เช็กสถานะ:  sudo systemctl status cctv-monitor"
echo "ดู Log สด:  journalctl -u cctv-monitor -f"
echo "หยุดทำงาน:  sudo systemctl stop cctv-monitor"
