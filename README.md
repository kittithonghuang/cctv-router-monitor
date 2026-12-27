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
2. **Windows:**
   - `CCTV-Monitor-Windows-Setup.exe` — ไฟล์เดียวดับเบิลคลิกติดตั้งอัตโนมัติ (สร้างไอคอน Desktop + ตั้งค่า AI ให้อัตโนมัติ)
   - `CCTV-Monitor-Windows.zip` — ไฟล์บีบอัดสำหรับแตกไฟล์ใช้งานเอง
3. **Linux 1-File Auto-Installer (v1.1.0):**
   - `CCTV-Monitor-Linux-Installer.run` — ไฟล์เดียวติดตั้งและอัปเดตอัตโนมัติใช้ได้ทุก Linux (`bash cctv-install.run` • เก็บค่าตั้งค่า `config.json` เดิมและข้ามการลง AI ซ้ำเมื่ออัปเดต)
   - `cctv-monitor_1.1.0_all.deb` — ไฟล์เดียวดับเบิลคลิกติดตั้งบน Ubuntu / Debian / Linux Mint
   - *(มีไฟล์แตกเอง `CCTV-Monitor-Linux.tar.gz` / `.zip` ให้เลือกด้วย)*

> **ศูนย์ดาวน์โหลดออนไลน์:** https://cctv-router-monitor-hub.pages.dev

---

## วิธีเริ่มต้นใช้งานแบบย่อ

### 1. บน Windows
1. คัดลอก `windows/config.example.json` เป็น `windows/config.json` (หรือปล่อยให้โปรแกรมสร้างให้อัตโนมัติตอนเปิดครั้งแรก)
2. ติดตั้ง Python 3.12 แล้วสร้าง `.venv` และติดตั้งแพ็กเกจจาก `windows/requirements.txt`
3. ดับเบิลคลิก `CctvMonitor.exe` หรือ `Start-CctvMonitor.bat`
4. กด **ค้นหากล้องอัตโนมัติ** -> ตั้งรหัสผ่านกล้อง -> กด **แจ้งเตือน Telegram** ใส่ HTTP API Token จาก `@BotFather`

### 2. บน Linux (ไฟล์เดียวติดตั้ง / อัปเดตอัตโนมัติ v1.1.0 ผ่าน Terminal)
**ขั้นเตรียมเครื่อง (กรณีเครื่องยังไม่มี `wget` หรือ `curl`):**
```bash
# Ubuntu / Debian / Mint (เลือกติดตั้งตัวใดตัวหนึ่ง)
sudo apt update && sudo apt install -y wget
sudo apt update && sudo apt install -y curl
```
**วิธีที่ 1 — ติดตั้ง/อัปเดตอัตโนมัติด้วย `wget` (แนะนำ ไม่ติดคำเตือน Snap curl):**
```bash
wget -qO cctv-install.run https://github.com/kittithonghuang/cctv-router-monitor/releases/download/v1.1.0/CCTV-Monitor-Linux-Installer.run && bash cctv-install.run
```
**วิธีที่ 2 — ติดตั้ง/อัปเดตอัตโนมัติด้วย `curl`:**
```bash
curl -fsSL https://github.com/kittithonghuang/cctv-router-monitor/releases/download/v1.1.0/CCTV-Monitor-Linux-Installer.run -o cctv-install.run && bash cctv-install.run
```
**วิธีแก้ปัญหาที่พบบ่อยบน Linux:**
- หากขึ้น `Caution: You are using the Snap version of curl` -> ให้ใช้คำสั่ง `wget` แทน หรือเปลี่ยนเป็น `curl` ปกติด้วย `sudo snap remove curl && sudo apt update && sudo apt install -y curl`
- หากขึ้น `bash: cctv-install.run...: No such file or directory` -> เกิดจากวางคำสั่งซ้อนติดท้ายชื่อไฟล์เดิม หากดาวน์โหลดเสร็จแล้วให้พิมพ์ `bash cctv-install.run` หรือคัดลอกคำสั่งใหม่วางในบรรทัดว่าง

หากต้องการให้รันเฝ้าระวัง 24 ชั่วโมงอัตโนมัติเมื่อเปิดเครื่อง รัน `~/CCTV-Monitor/install-service.sh` และตั้งค่าดูจากนอกบ้านด้วย `~/CCTV-Monitor/setup-vpn.sh`

### 3. แอปมือถือ Android
- ติดตั้งไฟล์ `CCTV-Monitor-Mobile.apk` จากหน้า **Releases** (หรือเปิดโฟลเดอร์ `android/` ด้วย Android Studio เพื่อบิลด์เอง)
- บนคอมกดปุ่ม **เปิดดูบนมือถือ** -> เปิดแอปบนมือถือแล้วกด **สแกน QR** ส่องคิวอาร์โค้ดด้านขวาเพื่อซิงก์ IP บ้านและ VPN อัตโนมัติ
