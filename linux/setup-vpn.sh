#!/usr/bin/env bash
set -e

echo "============================================================"
echo "  ติดตั้ง VPN เข้าบ้าน (Tailscale) — ทะลุเราเตอร์ NT ฟรี"
echo "============================================================"

if ! command -v tailscale >/dev/null 2>&1; then
    echo "กำลังติดตั้ง Tailscale..."
    curl -fsSL https://tailscale.com/install.sh | sh
fi

# เปิด IP Forwarding เพื่อให้มุดเข้าวงกล้อง 192.168.0.x ได้
echo 'net.ipv4.ip_forward = 1' | sudo tee /etc/sysctl.d/99-tailscale.conf >/dev/null
echo 'net.ipv6.conf.all.forwarding = 1' | sudo tee -a /etc/sysctl.d/99-tailscale.conf >/dev/null
sudo sysctl -p /etc/sysctl.d/99-tailscale.conf >/dev/null

# ตรวจหาวง LAN อัตโนมัติ
SUBNET="$(ip route show default | awk '{print $3}' | head -n1 | awk -F. '{print $1"."$2"."$3".0/24"}')"
[ -z "$SUBNET" ] && SUBNET="192.168.0.0/24"

echo "กำลังเชื่อม Tailscale และแชร์วง LAN บ้าน ($SUBNET)..."
echo "คลิกลิงก์ที่แสดงด้านล่างเพื่อล็อกอินบัญชี Tailscale ของคุณ:"
sudo tailscale up --advertise-routes="$SUBNET"

echo ""
echo "เสร็จแล้ว! ขั้นตอนสุดท้าย:"
echo "1. เปิดเว็บ https://login.tailscale.com/admin/machines -> กดอนุมัติ Subnet Route ($SUBNET)"
echo "2. ติดตั้งแอป Tailscale บนมือถือและล็อกอินบัญชีเดียวกัน"
echo "3. เปิด VPN ในมือถือเมื่ออยู่นอกบ้าน จะเข้า IP กล้อง $SUBNET ได้เหมือนอยู่บ้านเลย!"
