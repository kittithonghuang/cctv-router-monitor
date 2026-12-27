# CCTV & Router Monitor — ระบบดูกล้องวงจรปิดและตรวจจับคน AI ครบวงจร

ชุดโปรแกรมจัดการกล้องวงจรปิด IP Camera (ONVIF / RTSP) และตรวจสอบสถานะเราเตอร์แบบอัตโนมัติ พร้อมระบบ **AI ตรวจจับบุคคล (YOLO11n)** บันทึกวิดีโอ H.264 แจ้งเตือนเข้า **Telegram** (ส่งทั้งภาพนิ่ง + คลิปวิดีโอสั้น + รายละเอียดเวลา พ.ศ.) และแอปดูกล้องผ่านมือถือทั้งในบ้าน (Wi-Fi) และนอกบ้าน (**Tailscale VPN**)

> **ความปลอดภัย:** ไฟล์ตั้งค่าจริง (`config.json`) ที่มีรหัสผ่านกล้องและ Telegram Bot Token ถูกแยกออกไม่ให้อัปโหลดขึ้น GitHub เพื่อความปลอดภัยของระบบในบ้าน โดยให้ตัวอย่างไว้ใน `config.example.json` แทน

---

## โครงสร้างโปรเจกต์ (แยกตามแพลตฟอร์มชัดเจน)

| โฟลเดอร์ | รายละเอียด |
| :--- | :--- |
| **[`windows/`](./windows/)** | โปรแกรมควบคุมบน **Windows** (`CctvMonitor.ps1`, `CctvMonitor.exe`, `ai_worker.py`, `mobile_server.py`, `manual.html`) รองรับพับเก็บเบื้องหลังพร้อมป้ายสถานะมุมขวาล่าง, เปิดภาพสดด้วย VLC, QR Code เชื่อมมือถือคู่กัน |
| **[`linux/`](./linux/)** | ชุดติดตั้งพร้อมใช้สำหรับ **Linux / Ubuntu / Debian** (`gui_linux.py`, `run_all_headless.py`, `install.sh`, `install-service.sh`, `setup-vpn.sh`) รองรับเปิดเฝ้าระวัง 24 ชั่วโมงผ่าน `systemd` |
| **[`android/`](./android/)** | โปรเจกต์ **Android Studio** แอปดูกล้องมือถือ Material 3 พร้อมปุ่มสแกน QR เชื่อมต่อ, สลับ Wi-Fi บ้าน / VPN, ดูภาพสด และดูคลิปย้อนหลัง |
| **[`scanner/`](./scanner/)** | เครื่องมือสแกนหากล้อง IP และตรวจสอบพอร์ต RTSP/ONVIF ในวง LAN (`CctvScanner.ps1`) |

---

## ไฟล์พร้อมติดตั้ง (GitHub Releases)

สามารถดาวน์โหลดไฟล์สำเร็จรูปได้จากแท็บ **[Releases](../../releases)** ของคลังนี้:

1. **Android APK:** `CCTV-Monitor-Mobile.apk` — ติดตั้งบนมือถือ Android แล้วสแกน QR จากหน้าจอคอมเพื่อเชื่อมต่อทันที
2. **Windows Package:** `CCTV-Monitor-Windows.zip` — แตกไฟล์แล้วเปิด `CctvMonitor.exe`
3. **Linux 1-File Auto-Installer:**
   - `cctv-monitor_1.0.0_all.deb` — ไฟล์เดียวดับเบิลคลิกติดตั้งบน Ubuntu / Debian / Linux Mint
   - `CCTV-Monitor-Linux-Installer.run` — ไฟล์เดียวติดตั้งอัตโนมัติใช้ได้ทุก Linux (`bash CCTV-Monitor-Linux-Installer.run`)
   - *(มีไฟล์แตกเอง `CCTV-Monitor-Linux.tar.gz` / `.zip` ให้เลือกด้วย)*

> **ศูนย์ดาวน์โหลดออนไลน์:** https://cctv-router-monitor-hub.pages.dev

---

## วิธีเริ่มต้นใช้งานแบบย่อ

### 1. บน Windows
1. คัดลอก `windows/config.example.json` เป็น `windows/config.json` (หรือปล่อยให้โปรแกรมสร้างให้อัตโนมัติตอนเปิดครั้งแรก)
2. ติดตั้ง Python 3.12 แล้วสร้าง `.venv` และติดตั้งแพ็กเกจจาก `windows/requirements.txt`
3. ดับเบิลคลิก `CctvMonitor.exe` หรือ `Start-CctvMonitor.bat`
4. กด **ค้นหากล้องอัตโนมัติ** -> ตั้งรหัสผ่านกล้อง -> กด **แจ้งเตือน Telegram** ใส่ HTTP API Token จาก `@BotFather`

### 2. บน Linux (ไฟล์เดียวติดตั้งอัตโนมัติ)
**วิธีที่ 1 — คำสั่งเดียวทุก Linux:**
```bash
curl -fsSL https://github.com/kittithonghuang/cctv-router-monitor/releases/download/v1.0.0/CCTV-Monitor-Linux-Installer.run -o cctv-install.run && bash cctv-install.run
```
**วิธีที่ 2 — ดับเบิลคลิกไฟล์ `.deb` (Ubuntu / Debian / Mint):**
```bash
sudo apt install ./cctv-monitor_1.0.0_all.deb
```
หากต้องการให้รันเฝ้าระวัง 24 ชั่วโมงอัตโนมัติเมื่อเปิดเครื่อง รัน `~/CCTV-Monitor/install-service.sh` และตั้งค่าดูจากนอกบ้านด้วย `~/CCTV-Monitor/setup-vpn.sh`

### 3. แอปมือถือ Android
- ติดตั้งไฟล์ `CCTV-Monitor-Mobile.apk` จากหน้า **Releases** (หรือเปิดโฟลเดอร์ `android/` ด้วย Android Studio เพื่อบิลด์เอง)
- บนคอมกดปุ่ม **เปิดดูบนมือถือ** -> เปิดแอปบนมือถือแล้วกด **สแกน QR** ส่องคิวอาร์โค้ดด้านขวาเพื่อซิงก์ IP บ้านและ VPN อัตโนมัติ
