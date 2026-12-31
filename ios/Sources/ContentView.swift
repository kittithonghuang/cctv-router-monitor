import SwiftUI

struct ContentView: View {
    @ObservedObject var store: ServerStore
    @Environment(\.scenePhase) private var scenePhase
    @State private var showQrScanner = false

    private var t: ThemeTokens { store.theme }

    var body: some View {
        ZStack(alignment: .top) {
            t.bgMain.ignoresSafeArea()

            VStack(spacing: 0) {
                if !store.isFullscreen {
                    topHeaderBar
                    Rectangle().fill(t.divider).frame(height: 1)

                    if store.savedServers.count > 1 && (store.currentTab == .live || store.currentTab == .recs) {
                        quickServerBar
                        Rectangle().fill(t.divider).frame(height: 1)
                    }
                }

                // Main Content Area
                ZStack {
                    // Keep WebView mounted for Live, Recs, Manual
                    CCTVWebView(store: store)
                        .opacity(shouldShowWebView ? 1 : 0)
                        .allowsHitTesting(shouldShowWebView)

                    if store.currentTab == .settings {
                        SettingsView(store: store, onOpenQr: { showQrScanner = true })
                    } else if (store.currentTab == .live || store.currentTab == .recs) && store.connectionState == .offline {
                        offlinePanel
                    }

                    if store.isLoadingWeb && shouldShowWebView {
                        VStack {
                            ProgressView()
                                .progressViewStyle(CircularProgressViewStyle(tint: t.accentHighlight))
                                .padding(10)
                                .background(t.card.opacity(0.92))
                                .cornerRadius(12)
                            Spacer()
                        }
                        .padding(.top, 14)
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)

                if !store.isFullscreen {
                    Rectangle().fill(t.divider).frame(height: 1)
                    bottomTabBar
                }
            }

            // Floating Toast
            if let msg = store.toastText {
                Text(msg)
                    .font(.caption.bold())
                    .foregroundColor(.white)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 10)
                    .background(Color(hex: 0x1E293B).opacity(0.96))
                    .overlay(Capsule().stroke(Color(hex: 0x475569), lineWidth: 1))
                    .clipShape(Capsule())
                    .shadow(radius: 8)
                    .padding(.top, 64)
                    .transition(.opacity)
            }
        }
        .statusBar(hidden: store.isFullscreen)
        .sheet(isPresented: $showQrScanner) {
            QRScannerSheet(theme: t) { scanned in
                store.applyScannedQR(scanned)
            }
        }
        .onAppear {
            store.connectAndLoad(forceReload: true)
            store.probeAllSavedServers()
            store.checkLatestRelease(userInitiated: false)
        }
        .onChange(of: scenePhase) { newPhase in
            if newPhase == .active {
                if !store.serverReachable && (store.currentTab == .live || store.currentTab == .recs) {
                    store.connectAndLoad(forceReload: false)
                }
            } else if newPhase == .background {
                UIApplication.shared.isIdleTimerDisabled = false
            }
        }
    }

    private var shouldShowWebView: Bool {
        if store.currentTab == .manual { return true }
        if (store.currentTab == .live || store.currentTab == .recs) && store.connectionState != .offline {
            return true
        }
        return false
    }

    private var topHeaderBar: some View {
        HStack(spacing: 6) {
            VStack(alignment: .leading, spacing: 2) {
                Text("CCTV บ้าน v\(store.appVersion)")
                    .font(.system(size: 16, weight: .bold))
                    .foregroundColor(t.inkPrimary)
                    .lineLimit(1)

                HStack(spacing: 5) {
                    Circle()
                        .fill(statusDotColor)
                        .frame(width: 8, height: 8)
                    Text(statusLineText)
                        .font(.system(size: 11.5, weight: .medium))
                        .foregroundColor(statusTextColor)
                        .lineLimit(1)
                }
            }

            Spacer(minLength: 4)

            // Compact QR Scan CTA
            Button(action: { showQrScanner = true }) {
                HStack(spacing: 4) {
                    Image(systemName: "qrcode.viewfinder")
                        .font(.system(size: 14, weight: .bold))
                    Text("QR")
                        .font(.system(size: 12, weight: .bold))
                }
                .padding(.horizontal, 10)
                .frame(height: 38)
                .background(t.accentBg)
                .foregroundColor(t.accentInk)
                .cornerRadius(11)
            }

            // Wi-Fi / VPN Toggle
            Button(action: { store.toggleNetworkMode() }) {
                Text(store.useVpn ? "Wi-Fi" : "VPN")
                    .font(.system(size: 12, weight: .bold))
                    .padding(.horizontal, 9)
                    .frame(height: 38)
                    .background(t.secBtnBg)
                    .foregroundColor(t.secBtnInk)
                    .overlay(RoundedRectangle(cornerRadius: 11).stroke(t.stroke, lineWidth: 1))
                    .cornerRadius(11)
            }

            // 1-Tap True Light / Dark Theme Toggle
            Button(action: { store.toggleTheme() }) {
                Image(systemName: store.darkMode ? "sun.max.fill" : "moon.fill")
                    .font(.system(size: 15, weight: .semibold))
                    .frame(width: 38, height: 38)
                    .background(t.secBtnBg)
                    .foregroundColor(t.secBtnInk)
                    .overlay(RoundedRectangle(cornerRadius: 11).stroke(t.stroke, lineWidth: 1))
                    .cornerRadius(11)
            }

            // Reload
            Button(action: {
                if store.currentTab == .manual {
                    store.webReloadToken += 1
                } else if store.currentTab == .settings {
                    store.probeAllSavedServers()
                    store.showToast("กำลังเช็กสถานะเซิร์ฟเวอร์...")
                } else {
                    store.connectAndLoad(forceReload: true)
                }
            }) {
                Image(systemName: "arrow.clockwise")
                    .font(.system(size: 15, weight: .semibold))
                    .frame(width: 38, height: 38)
                    .background(t.secBtnBg)
                    .foregroundColor(t.secBtnInk)
                    .overlay(RoundedRectangle(cornerRadius: 11).stroke(t.stroke, lineWidth: 1))
                    .cornerRadius(11)
            }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 10)
        .background(t.bgBar)
    }

    private var statusDotColor: Color {
        switch store.connectionState {
        case .online: return t.onlineDot
        case .connecting: return t.warnDot
        case .offline: return t.offlineDot
        }
    }

    private var statusTextColor: Color {
        switch store.connectionState {
        case .online: return t.onlineText
        case .connecting: return t.warnText
        case .offline: return t.offlineText
        }
    }

    private var statusLineText: String {
        let mode = store.useVpn ? "VPN" : "Wi-Fi"
        let host = store.activeHostDisplay
        switch store.connectionState {
        case .online:
            let ping = store.lastLatencyMs > 0 ? " • \(store.lastLatencyMs) ms" : ""
            return "\(mode) • \(host)\(ping)"
        case .connecting:
            return "กำลังเชื่อมต่อ \(mode) • \(host)"
        case .offline:
            return "ออฟไลน์ • \(host)"
        }
    }

    private var quickServerBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                Text("เซิร์ฟเวอร์:")
                    .font(.caption.bold())
                    .foregroundColor(t.inkSub)

                ForEach(store.savedServers) { srv in
                    let active = srv.lanIp.lowercased() == store.lanIp.lowercased() && srv.port == store.port
                    let st = store.serverHealth[srv.id]
                    let dot = (st == nil || !st!.checked) ? "○" : (st!.online ? "●" : "✕")
                    let tag = srv.platform.isEmpty ? srv.displayTitle : srv.platform
                    Button("\(dot) \(tag)") {
                        if !active { store.selectSavedServer(srv) }
                        else { store.connectAndLoad(forceReload: true) }
                    }
                    .font(.caption.bold())
                    .padding(.horizontal, 12)
                    .padding(.vertical, 7)
                    .background(active ? t.accentBg : t.card)
                    .foregroundColor(active ? t.accentInk : t.inkPrimary)
                    .overlay(Capsule().stroke(active ? t.accentBg : t.stroke, lineWidth: 1))
                    .clipShape(Capsule())
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
        }
        .background(t.bgQuick)
    }

    private var offlinePanel: some View {
        ScrollView {
            VStack(spacing: 14) {
                Image(systemName: "wifi.exclamationmark")
                    .font(.system(size: 42))
                    .foregroundColor(t.offlineDot)
                    .padding(.top, 8)

                Text("เชื่อมต่อเครื่องเซิร์ฟเวอร์ไม่ได้")
                    .font(.title3.bold())
                    .foregroundColor(t.inkPrimary)

                Text(store.activeBaseUrl)
                    .font(.system(.caption, design: .monospaced).bold())
                    .foregroundColor(t.accentHighlight)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(t.cardInner)
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(t.stroke, lineWidth: 1))
                    .cornerRadius(10)

                Text("เช็กว่าคอมเปิดโปรแกรม CCTV Monitor อยู่ และเชื่อมต่อ Wi-Fi บ้านเดียวกัน (หรือเปิด Tailscale VPN หากอยู่นอกบ้าน)")
                    .font(.subheadline)
                    .foregroundColor(t.inkSub)
                    .multilineTextAlignment(.center)

                Button("ลองเชื่อมต่อใหม่อีกครั้ง") {
                    store.connectAndLoad(forceReload: true)
                }
                .font(.subheadline.bold())
                .frame(maxWidth: .infinity)
                .padding(.vertical, 13)
                .background(t.accentBg)
                .foregroundColor(t.accentInk)
                .cornerRadius(13)

                Button("เชื่อมต่อ / โหลด VPN (Tailscale)") {
                    store.openTailscaleApp()
                }
                .font(.subheadline.bold())
                .frame(maxWidth: .infinity)
                .padding(.vertical, 13)
                .background(t.vpnBg)
                .foregroundColor(t.vpnInk)
                .cornerRadius(13)

                HStack(spacing: 10) {
                    Button("สลับ Wi-Fi / VPN") { store.toggleNetworkMode() }
                        .font(.subheadline.bold())
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                        .background(t.secBtnBg)
                        .foregroundColor(t.secBtnInk)
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(t.stroke, lineWidth: 1))
                        .cornerRadius(12)

                    Button("สแกน QR ใหม่") { showQrScanner = true }
                        .font(.subheadline.bold())
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                        .background(t.accentBg)
                        .foregroundColor(t.accentInk)
                        .cornerRadius(12)
                }
            }
            .padding(20)
            .background(t.card)
            .overlay(RoundedRectangle(cornerRadius: 20).stroke(t.stroke, lineWidth: 1))
            .cornerRadius(20)
            .padding(16)
        }
        .background(t.bgMain)
    }

    private var bottomTabBar: some View {
        HStack(spacing: 0) {
            tabButton(.live, title: "กล้องสด", icon: "video.fill")
            tabButton(.recs, title: "ย้อนหลัง", icon: "play.rectangle.fill")
            tabButton(.manual, title: "คู่มือ", icon: "book.closed.fill")
            tabButton(.settings, title: "ตั้งค่า", icon: "wifi")
        }
        .padding(.top, 8)
        .padding(.bottom, 6)
        .background(t.bgBar)
    }

    private func tabButton(_ tab: MainTab, title: String, icon: String) -> some View {
        let selected = (store.currentTab == tab)
        return Button(action: { store.selectTab(tab) }) {
            VStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.system(size: 19, weight: selected ? .semibold : .regular))
                Text(title)
                    .font(.system(size: 11.5, weight: selected ? .bold : .medium))
            }
            .foregroundColor(selected ? t.accentHighlight : t.navInactive)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 4)
        }
    }
}
