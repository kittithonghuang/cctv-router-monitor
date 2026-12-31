import Foundation
import SwiftUI
import UIKit

enum MainTab: String, CaseIterable {
    case live
    case recs
    case manual
    case settings
}

enum ConnectionState {
    case connecting
    case online
    case offline
}

struct ServerProfile: Codable, Identifiable, Equatable {
    var name: String
    var lanIp: String
    var vpnIp: String
    var port: String
    var platform: String

    var id: String { "\(lanIp.lowercased()):\(port)" }

    var displayTitle: String {
        if !name.isEmpty { return name }
        if !platform.isEmpty { return "เซิร์ฟเวอร์ \(platform) (\(lanIp))" }
        return "เซิร์ฟเวอร์ (\(lanIp))"
    }
}

struct ServerLiveState {
    var checked: Bool
    var online: Bool
    var latencyMs: Int
}

struct ProbeResult {
    var ok: Bool
    var latencyMs: Int
    var summary: String
    var platform: String
    var hostname: String
    var detectedLan: String
    var detectedVpn: String
    var telegramUrl: String
}

@MainActor
final class ServerStore: ObservableObject {
    static let githubLatestApi = "https://api.github.com/repos/kittithonghuang/cctv-router-monitor/releases/latest"
    static let downloadHubUrl = "https://cctv-router-monitor-hub.pages.dev/"
    static let releasesPageUrl = "https://github.com/kittithonghuang/cctv-router-monitor/releases/latest"

    @Published var currentTab: MainTab = .live
    @Published var darkMode: Bool {
        didSet {
            defaults.set(darkMode, forKey: "dark_mode")
            jsThemePushTrigger += 1
        }
    }
    @Published var useVpn: Bool {
        didSet { defaults.set(useVpn, forKey: "use_vpn") }
    }
    @Published var autoFailover: Bool {
        didSet { defaults.set(autoFailover, forKey: "auto_failover") }
    }
    @Published var serverName: String
    @Published var lanIp: String
    @Published var vpnIp: String
    @Published var port: String
    @Published var savedServers: [ServerProfile] = []
    @Published var serverHealth: [String: ServerLiveState] = [:]

    @Published var connectionState: ConnectionState = .connecting
    @Published var serverReachable: Bool = false
    @Published var lastLatencyMs: Int = -1
    @Published var loadedBaseUrl: String = ""
    @Published var isLoadingWeb: Bool = false
    @Published var isFullscreen: Bool = false
    @Published var viewerOpen: Bool = false
    @Published var cachedTelegramUrl: String = ""

    @Published var webReloadToken: Int = 0
    @Published var jsTabSyncTrigger: Int = 0
    @Published var jsThemePushTrigger: Int = 0

    @Published var latestReleaseVersion: String = ""
    @Published var latestReleaseNotes: String = ""
    @Published var updateStatusText: String = "แตะปุ่มเพื่อตรวจสอบเวอร์ชันล่าสุดจาก GitHub Releases"
    @Published var checkingUpdate: Bool = false

    @Published var testConnectMessage: String = ""
    @Published var testConnectOk: Bool? = nil
    @Published var toastText: String? = nil

    private let defaults = UserDefaults.standard
    private var toastTask: Task<Void, Never>?
    private var connectSeq: Int = 0

    var appVersion: String {
        (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "1.7.0"
    }

    var theme: ThemeTokens { ThemeTokens(dark: darkMode) }

    init() {
        let savedDark = defaults.object(forKey: "dark_mode") as? Bool ?? true
        self.darkMode = savedDark
        self.useVpn = defaults.bool(forKey: "use_vpn")
        self.autoFailover = defaults.object(forKey: "auto_failover") as? Bool ?? true
        self.serverName = defaults.string(forKey: "server_name") ?? "Windows (เครื่องหลัก)"
        self.lanIp = defaults.string(forKey: "lan_ip") ?? "192.168.0.8"
        self.vpnIp = defaults.string(forKey: "vpn_ip") ?? "100.96.88.17"
        self.port = defaults.string(forKey: "port") ?? "8088"
        self.cachedTelegramUrl = defaults.string(forKey: "telegram_url") ?? ""
        self.savedServers = Self.loadSavedServers(from: defaults)
        if savedServers.isEmpty && !lanIp.isEmpty {
            let initial = ServerProfile(
                name: serverName,
                lanIp: lanIp,
                vpnIp: vpnIp,
                port: port.isEmpty ? "8088" : port,
                platform: defaults.string(forKey: "server_platform") ?? "Windows"
            )
            savedServers = [initial]
            persistSavedServers()
        }
    }

    var activeBaseUrl: String {
        let chosen = useVpn ? vpnIp.trimmingCharacters(in: .whitespaces) : lanIp.trimmingCharacters(in: .whitespaces)
        let host = chosen.isEmpty ? lanIp.trimmingCharacters(in: .whitespaces) : chosen
        let p = port.trimmingCharacters(in: .whitespaces).isEmpty ? "8088" : port.trimmingCharacters(in: .whitespaces)
        return "http://\(host):\(p)/"
    }

    var alternateBaseUrl: String {
        let altHost = useVpn ? lanIp.trimmingCharacters(in: .whitespaces) : vpnIp.trimmingCharacters(in: .whitespaces)
        if altHost.isEmpty { return "" }
        let p = port.trimmingCharacters(in: .whitespaces).isEmpty ? "8088" : port.trimmingCharacters(in: .whitespaces)
        return "http://\(altHost):\(p)/"
    }

    var activeHostDisplay: String {
        activeBaseUrl
            .replacingOccurrences(of: "http://", with: "")
            .replacingOccurrences(of: "/", with: "")
    }

    func showToast(_ message: String) {
        toastText = message
        toastTask?.cancel()
        toastTask = Task {
            try? await Task.sleep(nanoseconds: 2_600_000_000)
            if !Task.isCancelled {
                toastText = nil
            }
        }
    }

    func toggleTheme() {
        darkMode.toggle()
        showToast(darkMode ? "เปลี่ยนเป็นโหมดมืด (Dark Mode)" : "เปลี่ยนเป็นโหมดสว่าง (Light Mode)")
    }

    func setThemeFromWeb(_ mode: String) {
        let next = (mode != "light")
        if next != darkMode {
            darkMode = next
        }
    }

    func toggleNetworkMode() {
        if !useVpn && vpnIp.trimmingCharacters(in: .whitespaces).isEmpty {
            showToast("กรุณาสแกน QR หรือใส่ IP นอกบ้าน (Tailscale) ก่อนค่ะ")
            currentTab = .settings
            return
        }
        useVpn.toggle()
        loadedBaseUrl = ""
        serverReachable = false
        if currentTab == .live || currentTab == .recs {
            connectAndLoad(forceReload: true)
        }
    }

    func selectTab(_ tab: MainTab) {
        currentTab = tab
        if tab == .live || tab == .recs {
            if serverReachable && loadedBaseUrl == activeBaseUrl {
                jsTabSyncTrigger += 1
            } else {
                connectAndLoad(forceReload: false)
            }
        } else if tab == .settings {
            probeAllSavedServers()
        }
    }

    func saveManualInputs(name: String, lan: String, vpn: String, portStr: String) -> Bool {
        let cleanLan = lan.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanVpn = vpn.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanPort = portStr.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "8088" : portStr.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanName = name.trimmingCharacters(in: .whitespacesAndNewlines)

        guard isValidHost(cleanLan) else {
            testConnectOk = false
            testConnectMessage = "กรุณาใส่ IP เครื่องคอมในบ้านให้ถูกต้อง เช่น 192.168.0.8"
            return false
        }
        if !cleanVpn.isEmpty && !isValidHost(cleanVpn) {
            testConnectOk = false
            testConnectMessage = "รูปแบบ IP Tailscale ไม่ถูกต้อง (ตัวอย่าง: 100.x.x.x)"
            return false
        }
        guard let pNum = Int(cleanPort), pNum >= 1 && pNum <= 65535 else {
            testConnectOk = false
            testConnectMessage = "พอร์ตต้องอยู่ระหว่าง 1 - 65535"
            return false
        }

        serverName = cleanName
        lanIp = cleanLan
        vpnIp = cleanVpn
        port = cleanPort
        defaults.set(cleanName, forKey: "server_name")
        defaults.set(cleanLan, forKey: "lan_ip")
        defaults.set(cleanVpn, forKey: "vpn_ip")
        defaults.set(cleanPort, forKey: "port")

        upsertServer(ServerProfile(name: cleanName, lanIp: cleanLan, vpnIp: cleanVpn, port: cleanPort, platform: ""))
        return true
    }

    func applyScannedQR(_ raw: String) {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let comps = URLComponents(string: trimmed) else {
            showToast("QR Code นี้ไม่ใช่ลิงก์ของ CCTV Monitor ค่ะ")
            return
        }
        let q = Dictionary(uniqueKeysWithValues: (comps.queryItems ?? []).map { ($0.name, $0.value ?? "") })
        let scannedLan = (q["lan"]?.isEmpty == false ? q["lan"]! : (comps.host ?? "")).trimmingCharacters(in: .whitespaces)
        let scannedVpn = (q["vpn"] ?? "").trimmingCharacters(in: .whitespaces)
        let scannedPort: String
        if let qp = q["port"], !qp.isEmpty {
            scannedPort = qp
        } else if let up = comps.port, up > 0 {
            scannedPort = String(up)
        } else {
            scannedPort = "8088"
        }

        guard !scannedLan.isEmpty else {
            showToast("ไม่พบที่อยู่ IP ใน QR Code นี้ค่ะ")
            return
        }

        serverName = ""
        lanIp = scannedLan
        vpnIp = scannedVpn
        port = scannedPort
        useVpn = false
        defaults.set("", forKey: "server_name")
        defaults.set("", forKey: "server_platform")
        defaults.set(scannedLan, forKey: "lan_ip")
        defaults.set(scannedVpn, forKey: "vpn_ip")
        defaults.set(scannedPort, forKey: "port")

        upsertServer(ServerProfile(name: "", lanIp: scannedLan, vpnIp: scannedVpn, port: scannedPort, platform: ""))
        loadedBaseUrl = ""
        serverReachable = false
        currentTab = .live
        showToast("ซิงก์สำเร็จ! (\(scannedLan):\(scannedPort))")
        connectAndLoad(forceReload: true)
    }

    func selectSavedServer(_ profile: ServerProfile) {
        serverName = profile.name
        lanIp = profile.lanIp
        vpnIp = profile.vpnIp
        port = profile.port
        useVpn = false
        defaults.set(profile.name, forKey: "server_name")
        defaults.set(profile.platform, forKey: "server_platform")
        defaults.set(profile.lanIp, forKey: "lan_ip")
        defaults.set(profile.vpnIp, forKey: "vpn_ip")
        defaults.set(profile.port, forKey: "port")
        loadedBaseUrl = ""
        serverReachable = false
        showToast("สลับไปที่ \(profile.displayTitle) แล้ว")
        currentTab = .live
        connectAndLoad(forceReload: true)
    }

    func removeSavedServer(_ profile: ServerProfile) {
        savedServers.removeAll { $0.id == profile.id }
        persistSavedServers()
    }

    func upsertServer(_ profile: ServerProfile) {
        guard !profile.lanIp.isEmpty else { return }
        if let idx = savedServers.firstIndex(where: { $0.id == profile.id }) {
            if !profile.name.isEmpty { savedServers[idx].name = profile.name }
            if !profile.vpnIp.isEmpty { savedServers[idx].vpnIp = profile.vpnIp }
            if !profile.platform.isEmpty { savedServers[idx].platform = profile.platform }
        } else {
            savedServers.insert(profile, at: 0)
        }
        if savedServers.count > 8 {
            savedServers = Array(savedServers.prefix(8))
        }
        persistSavedServers()
    }

    func connectAndLoad(forceReload: Bool) {
        connectSeq += 1
        let seq = connectSeq
        let primary = activeBaseUrl
        let fallback = alternateBaseUrl
        let canFailover = autoFailover && !fallback.isEmpty && fallback != primary

        connectionState = .connecting
        isLoadingWeb = true

        Task {
            let res = await Self.probeEndpoint(baseUrl: primary)
            guard seq == connectSeq else { return }

            if res.ok {
                lastLatencyMs = res.latencyMs
                recordMetadata(res)
                finishReadyLoad(baseUrl: primary, forceReload: forceReload)
                return
            }

            if canFailover {
                let alt = await Self.probeEndpoint(baseUrl: fallback)
                guard seq == connectSeq else { return }
                if alt.ok {
                    useVpn.toggle()
                    lastLatencyMs = alt.latencyMs
                    recordMetadata(alt)
                    showToast(useVpn ? "สลับเป็นโหมดนอกบ้าน (VPN) อัตโนมัติแล้ว" : "กลับมาใช้โหมดในบ้าน (Wi-Fi) อัตโนมัติแล้ว")
                    finishReadyLoad(baseUrl: fallback, forceReload: true)
                    return
                }
            }

            lastLatencyMs = -1
            isLoadingWeb = false
            serverReachable = false
            loadedBaseUrl = ""
            connectionState = .offline
        }
    }

    private func finishReadyLoad(baseUrl: String, forceReload: Bool) {
        serverReachable = true
        connectionState = .online
        if forceReload || loadedBaseUrl != baseUrl {
            loadedBaseUrl = baseUrl
            webReloadToken += 1
        } else {
            isLoadingWeb = false
            jsTabSyncTrigger += 1
        }
    }

    private func recordMetadata(_ res: ProbeResult) {
        guard res.ok else { return }
        if serverName.isEmpty && !res.platform.isEmpty {
            serverName = res.hostname.isEmpty ? "เครื่อง \(res.platform)" : "\(res.platform) (\(res.hostname))"
            defaults.set(serverName, forKey: "server_name")
        }
        if !res.platform.isEmpty {
            defaults.set(res.platform, forKey: "server_platform")
        }
        if vpnIp.isEmpty && !res.detectedVpn.isEmpty {
            vpnIp = res.detectedVpn
            defaults.set(vpnIp, forKey: "vpn_ip")
        }
        if !res.telegramUrl.isEmpty {
            cachedTelegramUrl = res.telegramUrl
            defaults.set(cachedTelegramUrl, forKey: "telegram_url")
        }
        let prof = ServerProfile(name: serverName, lanIp: lanIp, vpnIp: vpnIp, port: port, platform: res.platform)
        upsertServer(prof)
        serverHealth[prof.id] = ServerLiveState(checked: true, online: true, latencyMs: res.latencyMs)
    }

    func runConnectionTest(name: String, lan: String, vpn: String, portStr: String) {
        guard saveManualInputs(name: name, lan: lan, vpn: vpn, portStr: portStr) else { return }
        let target = activeBaseUrl
        testConnectOk = nil
        testConnectMessage = "กำลังทดสอบการเชื่อมต่อ \(target) ..."

        Task {
            let res = await Self.probeEndpoint(baseUrl: target)
            if res.ok {
                lastLatencyMs = res.latencyMs
                recordMetadata(res)
                connectionState = .online
                testConnectOk = true
                let extra = res.summary.isEmpty ? "" : " • \(res.summary)"
                testConnectMessage = "เชื่อมต่อสำเร็จ (\(res.latencyMs) ms\(extra))"
            } else {
                connectionState = .offline
                testConnectOk = false
                testConnectMessage = "เชื่อมต่อไม่ได้ที่ \(target) — เช็กว่าคอมเปิดโปรแกรมและเปิดพอร์ต 8088 แล้ว"
            }
        }
    }

    func probeAllSavedServers() {
        let targets = savedServers
        for p in targets {
            Task {
                var r = await Self.probeEndpoint(baseUrl: "http://\(p.lanIp):\(p.port)/")
                if !r.ok && !p.vpnIp.isEmpty {
                    r = await Self.probeEndpoint(baseUrl: "http://\(p.vpnIp):\(p.port)/")
                }
                serverHealth[p.id] = ServerLiveState(checked: true, online: r.ok, latencyMs: r.latencyMs)
                if r.ok && !r.platform.isEmpty && p.platform.isEmpty {
                    upsertServer(ServerProfile(name: p.name, lanIp: p.lanIp, vpnIp: p.vpnIp, port: p.port, platform: r.platform))
                }
            }
        }
    }

    func checkLatestRelease(userInitiated: Bool) {
        if checkingUpdate { return }
        checkingUpdate = true
        if userInitiated {
            updateStatusText = "กำลังตรวจสอบเวอร์ชันล่าสุดจาก GitHub Releases..."
        }
        Task {
            defer { checkingUpdate = false }
            guard let url = URL(string: Self.githubLatestApi) else { return }
            var req = URLRequest(url: url, timeoutInterval: 8.0)
            req.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
            req.setValue("CCTVMonitoriOS/\(appVersion)", forHTTPHeaderField: "User-Agent")
            do {
                let (data, resp) = try await URLSession.shared.data(for: req)
                guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                      let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    if userInitiated { updateStatusText = "ตรวจสอบเวอร์ชันไม่สำเร็จ — เช็กอินเทอร์เน็ตแล้วลองใหม่" }
                    return
                }
                let rawTag = (obj["tag_name"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                let cleanVer = rawTag.replacingOccurrences(of: "^[vV]", with: "", options: .regularExpression)
                let body = (obj["body"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                latestReleaseVersion = cleanVer
                latestReleaseNotes = body
                if Self.compareVersions(cleanVer, appVersion) > 0 {
                    updateStatusText = "พบเวอร์ชันใหม่ v\(cleanVer) (ปัจจุบัน v\(appVersion)) — กดปุ่มเพื่อเปิดหน้าดาวน์โหลด .ipa"
                } else {
                    updateStatusText = "เป็นเวอร์ชันล่าสุดแล้ว (v\(appVersion)) • ซิงก์กับ GitHub Releases"
                }
            } catch {
                if userInitiated { updateStatusText = "เชื่อมต่อ GitHub ไม่ได้ชั่วคราว" }
            }
        }
    }

    func openTailscaleApp() {
        if let appUrl = URL(string: "tailscale://"), UIApplication.shared.canOpenURL(appUrl) {
            UIApplication.shared.open(appUrl)
        } else if let store = URL(string: "https://apps.apple.com/app/tailscale/id1470499037") {
            UIApplication.shared.open(store)
        }
    }

    func openTelegramApp(botUrl: String = "") {
        let target = !botUrl.isEmpty ? botUrl : cachedTelegramUrl
        if !target.isEmpty, let u = URL(string: target) {
            UIApplication.shared.open(u)
            return
        }
        if let tg = URL(string: "tg://"), UIApplication.shared.canOpenURL(tg) {
            UIApplication.shared.open(tg)
        } else if let store = URL(string: "https://apps.apple.com/app/telegram-messenger/id686449807") {
            UIApplication.shared.open(store)
        }
    }

    func openExternal(_ urlStr: String) {
        guard let u = URL(string: urlStr), (urlStr.hasPrefix("http://") || urlStr.hasPrefix("https://")) else { return }
        UIApplication.shared.open(u)
    }

    private func isValidHost(_ host: String) -> Bool {
        let pattern = "^[A-Za-z0-9.-]{3,120}$"
        return host.range(of: pattern, options: .regularExpression) != nil && !host.contains(" ")
    }

    private func persistSavedServers() {
        if let data = try? JSONEncoder().encode(savedServers) {
            defaults.set(data, forKey: "saved_servers_ios_v1")
        }
    }

    private static func loadSavedServers(from defaults: UserDefaults) -> [ServerProfile] {
        guard let data = defaults.data(forKey: "saved_servers_ios_v1"),
              let list = try? JSONDecoder().decode([ServerProfile].self, from: data) else {
            return []
        }
        return list.filter { !$0.lanIp.isEmpty }
    }

    static func compareVersions(_ a: String, _ b: String) -> Int {
        let pa = a.split(whereSeparator: { !$0.isNumber }).compactMap { Int($0) }
        let pb = b.split(whereSeparator: { !$0.isNumber }).compactMap { Int($0) }
        let n = max(pa.count, pb.count)
        for i in 0..<n {
            let va = i < pa.count ? pa[i] : 0
            let vb = i < pb.count ? pb[i] : 0
            if va != vb { return va < vb ? -1 : 1 }
        }
        return 0
    }

    nonisolated static func probeEndpoint(baseUrl: String) async -> ProbeResult {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 2.8
        cfg.timeoutIntervalForResource = 3.2
        let session = URLSession(configuration: cfg)
        defer { session.invalidateAndCancel() }

        let start = Date()
        for path in ["api/health", "api/status"] {
            guard let url = URL(string: baseUrl + path) else { continue }
            var req = URLRequest(url: url, timeoutInterval: 2.8)
            req.cachePolicy = .reloadIgnoringLocalCacheData
            do {
                let (data, resp) = try await session.data(for: req)
                guard let http = resp as? HTTPURLResponse, http.statusCode == 200 else { continue }
                let ms = max(1, Int(Date().timeIntervalSince(start) * 1000))
                var summary = ""
                var platform = ""
                var hostname = ""
                var dLan = ""
                var dVpn = ""
                var tgUrl = ""
                if let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                    platform = obj["platform"] as? String ?? ""
                    hostname = obj["hostname"] as? String ?? ""
                    dLan = obj["lan_ip"] as? String ?? ""
                    dVpn = obj["tailscale_ip"] as? String ?? ""
                    tgUrl = obj["telegram_url"] as? String ?? ""
                    if let ver = obj["version"] as? String {
                        summary = "\(platform.isEmpty ? "เซิร์ฟเวอร์" : platform) v\(ver)"
                    } else if let cnt = obj["online_count"] as? Int {
                        summary = "กล้องออนไลน์ \(cnt) ตัว"
                    }
                }
                return ProbeResult(ok: true, latencyMs: ms, summary: summary, platform: platform, hostname: hostname, detectedLan: dLan, detectedVpn: dVpn, telegramUrl: tgUrl)
            } catch {
                continue
            }
        }
        return ProbeResult(ok: false, latencyMs: -1, summary: "", platform: "", hostname: "", detectedLan: "", detectedVpn: "", telegramUrl: "")
    }
}
