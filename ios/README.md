# CCTV บ้าน — Native iOS App (SwiftUI, iOS 16+)

แอปพลิเคชัน **iOS แท้ (SwiftUI + WKWebView + AVFoundation QR Scanner)** สำหรับระบบ **CCTV & Router Monitor v1.7.0**

## ฟีเจอร์ครบเทียบเท่า Android v1.7.0
- **หน้ากล้องสด + จอยสติ๊ก 360° & ล็อกมุมกล้อง (ONVIF PTZ)**
- **ไทม์ไลน์ย้อนหลัง 24 ชม. (รวมคลิปต่อเนื่อง fMP4 เล่น Inline บน iOS ได้ทันที)**
- **สแกน QR Code เนทีฟ (AVFoundation)** พร้อมไฟฉาย ซิงก์ LAN + Tailscale VPN ใน 5 วินาที
- **สลับเซิร์ฟเวอร์ Linux / Windows อัตโนมัติ** พร้อมเช็กสถานะออนไลน์และ Ping ms สด
- **โหมดมืด (Midnight Slate) ↔ โหมดสว่าง (Crisp Light)** สลับใน 1 แตะจากแถบด้านบน คุมโทนสีฟ้า Security Blue เดียวกันทั้งแอปและหน้าคู่มือ
- **ทางลัด VPN (Tailscale) & Telegram** รองรับดูกล้องจากนอกบ้านฟรี 100%

## วิธีคอมไพล์ไฟล์ `.ipa`
### วิธีที่ 1: คอมไพล์บน Mac (Xcode 15/16+)
```bash
brew install xcodegen
cd ios
xcodegen generate
open CCTVMonitoriOS.xcodeproj
```
เลือกทีม Apple ID ใน **Signing & Capabilities** แล้วกด Run ลง iPhone/iPad หรือ Archive เป็น `.ipa` ได้ทันที

### วิธีที่ 2: คอมไพล์อัตโนมัติบน GitHub Actions (`macos-latest` ฟรี ไม่ต้องมีเครื่อง Mac)
1. นำไฟล์ `ios/github-actions-build-ios.yml` ไปวางไว้ที่ `.github/workflows/build-ios.yml` บน GitHub
2. เข้าแท็บ **Actions → Build iOS App (.ipa) → Run workflow**
3. ดาวน์โหลดไฟล์ **`CCTV-Monitor-iOS.ipa`** แล้วติดตั้งลง iPhone ด้วย **Sideloadly** หรือ **AltStore**

### วิธีที่ 3: ติดตั้งด่วนผ่าน Safari (ไม่ใช้คอม ไม่หมดอายุ)
เปิด `http://<IP คอม>:8088/` บน Safari ใน iPhone/iPad แล้วแตะปุ่ม **ติดตั้งโปรไฟล์ iOS (1 แตะ)** เพื่อติดตั้งไฟล์ `.mobileconfig` เต็มจอลงหน้าโฮม
