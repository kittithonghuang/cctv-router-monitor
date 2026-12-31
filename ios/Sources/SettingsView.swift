import SwiftUI

struct SettingsView: View {
    @ObservedObject var store: ServerStore
    let onOpenQr: () -> Void

    @State private var editName: String = ""
    @State private var editLan: String = ""
    @State private var editVpn: String = ""
    @State private var editPort: String = ""
    @State private var showManualForm: Bool = false

    private var t: ThemeTokens { store.theme }

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                savedServersCard
                vpnShortcutsCard
                themeCard
                versionUpdateCard
                manualConfigCard
            }
            .padding(14)
        }
        .background(t.bgMain)
        .onAppear {
            syncFields()
            store.probeAllSavedServers()
            if store.latestReleaseVersion.isEmpty {
                store.checkLatestRelease(userInitiated: false)
            }
        }
    }

    private func syncFields() {
        editName = store.serverName
        editLan = store.lanIp
        editVpn = store.vpnIp
        editPort = store.port
    }

    private var savedServersCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("เซิร์ฟเวอร์ที่บันทึก")
                    .font(.headline)
                    .foregroundColor(t.inkPrimary)
                Spacer()
                Text("\(store.savedServers.count) เครื่อง")
                    .font(.caption.bold())
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(t.cardInner)
                    .foregroundColor(t.accentHighlight)
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(t.stroke, lineWidth: 1))
                    .cornerRadius(10)

                Button("เช็กสถานะ") {
                    store.showToast("กำลังเช็กสถานะเซิร์ฟเวอร์ทุกเครื่อง...")
                    store.probeAllSavedServers()
                }
                .font(.caption.bold())
                .padding(.horizontal, 12)
                .padding(.vertical, 7)
                .background(t.secBtnBg)
                .foregroundColor(t.secBtnInk)
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(t.stroke, lineWidth: 1))
                .cornerRadius(10)
            }

            Text("แตะเพื่อสลับเครื่อง Linux / Windows ที่เคยเชื่อมต่อ")
                .font(.caption)
                .foregroundColor(t.inkSub)

            if store.savedServers.isEmpty {
                Text("ยังไม่มีประวัติเครื่องเซิร์ฟเวอร์ — สแกน QR หรือกรอกด้านล่างได้เลยค่ะ")
                    .font(.subheadline)
                    .foregroundColor(t.inkSub)
            } else {
                ForEach(store.savedServers) { srv in
                    serverRow(srv)
                }
            }
        }
        .padding(16)
        .background(t.card)
        .overlay(RoundedRectangle(cornerRadius: 18).stroke(t.stroke, lineWidth: 1))
        .cornerRadius(18)
    }

    private func serverRow(_ srv: ServerProfile) -> some View {
        let active = srv.lanIp.lowercased() == store.lanIp.lowercased() && srv.port == store.port
        let st = store.serverHealth[srv.id]
        let osTag = srv.platform.isEmpty ? "" : "[\(srv.platform.uppercased())] "

        return HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 4) {
                Text("\(osTag)\(srv.displayTitle)")
                    .font(.subheadline.bold())
                    .foregroundColor(active ? t.activeCardText : t.inkPrimary)

                Text("Wi-Fi: \(srv.lanIp):\(srv.port)" + (srv.vpnIp.isEmpty ? "" : "  •  VPN: \(srv.vpnIp)"))
                    .font(.caption)
                    .foregroundColor(t.inkSub)

                if let st, st.checked {
                    if st.online {
                        Text("● ออนไลน์ (\(st.latencyMs) ms)" + (active ? "  • กำลังใช้งาน" : ""))
                            .font(.caption.bold())
                            .foregroundColor(t.onlineText)
                    } else {
                        Text("● ออฟไลน์ (ปิดเครื่องหรือคนละวงเน็ต)" + (active ? "  • เลือกอยู่" : ""))
                            .font(.caption.bold())
                            .foregroundColor(t.offlineText)
                    }
                } else {
                    Text("● กำลังเช็กสถานะ..." + (active ? "  • ใช้งานอยู่" : ""))
                        .font(.caption.bold())
                        .foregroundColor(t.warnText)
                }
            }

            Spacer(minLength: 4)

            if !active {
                Button("สลับเลย") {
                    store.selectSavedServer(srv)
                    syncFields()
                }
                .font(.caption.bold())
                .padding(.horizontal, 12)
                .padding(.vertical, 9)
                .background(t.accentBg)
                .foregroundColor(t.accentInk)
                .cornerRadius(10)
            }

            if store.savedServers.count > 1 {
                Button("ลบ") {
                    store.removeSavedServer(srv)
                }
                .font(.caption.bold())
                .padding(.horizontal, 10)
                .padding(.vertical, 9)
                .background(t.deleteBg)
                .foregroundColor(t.deleteInk)
                .cornerRadius(10)
            }
        }
        .padding(13)
        .background(active ? t.activeCardBg : t.cardInner)
        .overlay(
            RoundedRectangle(cornerRadius: 14)
                .stroke(active ? t.accentHighlight : t.stroke, lineWidth: active ? 2 : 1)
        )
        .cornerRadius(14)
        .contentShape(Rectangle())
        .onTapGesture {
            if !active {
                store.selectSavedServer(srv)
                syncFields()
            } else {
                store.selectTab(.live)
            }
        }
    }

    private var vpnShortcutsCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("ดูกล้องนอกบ้าน (VPN) & ทางลัด")
                .font(.headline)
                .foregroundColor(t.inkPrimary)

            Text("ออกนอกบ้านให้เชื่อมต่อ Tailscale VPN ฟรีเพื่อมุดเข้าดูกล้องที่บ้าน")
                .font(.caption)
                .foregroundColor(t.inkSub)

            Button(action: { store.openTailscaleApp() }) {
                HStack(spacing: 8) {
                    Image(systemName: "shield.lefthalf.filled")
                    Text("เชื่อมต่อ / โหลด VPN (Tailscale)")
                        .fontWeight(.bold)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 13)
                .background(t.vpnBg)
                .foregroundColor(t.vpnInk)
                .cornerRadius(13)
            }

            HStack(spacing: 10) {
                Button(action: onOpenQr) {
                    HStack(spacing: 6) {
                        Image(systemName: "qrcode.viewfinder")
                        Text("สแกน QR ใหม่")
                            .fontWeight(.bold)
                    }
                    .font(.subheadline)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 12)
                    .background(t.accentBg)
                    .foregroundColor(t.accentInk)
                    .cornerRadius(12)
                }

                Button(action: { store.openTelegramApp() }) {
                    HStack(spacing: 6) {
                        Image(systemName: "paperplane.fill")
                        Text("เปิด Telegram")
                            .fontWeight(.bold)
                    }
                    .font(.subheadline)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 12)
                    .background(t.secBtnBg)
                    .foregroundColor(t.secBtnInk)
                    .overlay(RoundedRectangle(cornerRadius: 12).stroke(t.stroke, lineWidth: 1))
                    .cornerRadius(12)
                }
            }
        }
        .padding(16)
        .background(t.card)
        .overlay(RoundedRectangle(cornerRadius: 18).stroke(t.stroke, lineWidth: 1))
        .cornerRadius(18)
    }

    private var themeCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Toggle(isOn: $store.darkMode) {
                VStack(alignment: .leading, spacing: 3) {
                    Text("โหมดมืด (Dark Mode)")
                        .font(.headline)
                        .foregroundColor(t.inkPrimary)
                    Text(store.darkMode
                         ? "โหมดมืด (Midnight Slate ถนอมสายตา) • ปิดเพื่อใช้โหมดสว่าง"
                         : "โหมดสว่าง (ขาวสะอาดคมชัด) • เปิดเพื่อใช้โหมดมืด")
                        .font(.caption)
                        .foregroundColor(t.inkSub)
                }
            }
            .tint(t.accentBg)
        }
        .padding(16)
        .background(t.card)
        .overlay(RoundedRectangle(cornerRadius: 18).stroke(t.stroke, lineWidth: 1))
        .cornerRadius(18)
    }

    private var versionUpdateCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("เวอร์ชันแอป & อัปเดต (iOS)")
                    .font(.headline)
                    .foregroundColor(t.inkPrimary)
                Spacer()
                Text("v\(store.appVersion)")
                    .font(.caption.bold())
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(t.cardInner)
                    .foregroundColor(t.accentHighlight)
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(t.stroke, lineWidth: 1))
                    .cornerRadius(10)
            }

            HStack(spacing: 10) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("เวอร์ชันที่ใช้อยู่").font(.caption).foregroundColor(t.inkSub)
                    Text("v\(store.appVersion)").font(.title3.bold()).foregroundColor(t.inkPrimary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(12)
                .background(t.cardInner)
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(t.stroke, lineWidth: 1))
                .cornerRadius(12)

                VStack(alignment: .leading, spacing: 4) {
                    Text("เวอร์ชันล่าสุด").font(.caption).foregroundColor(t.inkSub)
                    Text(store.latestReleaseVersion.isEmpty ? "กำลังเช็ก..." : "v\(store.latestReleaseVersion)")
                        .font(.title3.bold())
                        .foregroundColor(t.accentHighlight)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(12)
                .background(t.cardInner)
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(t.stroke, lineWidth: 1))
                .cornerRadius(12)
            }

            Text(store.updateStatusText)
                .font(.caption)
                .foregroundColor(t.inkSub)

            HStack(spacing: 10) {
                Button(action: { store.checkLatestRelease(userInitiated: true) }) {
                    Text(store.checkingUpdate ? "กำลังเช็ก..." : "ตรวจสอบเวอร์ชัน")
                        .font(.subheadline.bold())
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                        .background(t.accentBg)
                        .foregroundColor(t.accentInk)
                        .cornerRadius(12)
                }
                .disabled(store.checkingUpdate)

                Button(action: { store.openExternal(ServerStore.downloadHubUrl) }) {
                    Text("เปิดเว็บดาวน์โหลด")
                        .font(.subheadline.bold())
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                        .background(t.secBtnBg)
                        .foregroundColor(t.secBtnInk)
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(t.stroke, lineWidth: 1))
                        .cornerRadius(12)
                }
            }
        }
        .padding(16)
        .background(t.card)
        .overlay(RoundedRectangle(cornerRadius: 18).stroke(t.stroke, lineWidth: 1))
        .cornerRadius(18)
    }

    private var manualConfigCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Button(action: { withAnimation { showManualForm.toggle() } }) {
                HStack {
                    Text("เพิ่มหรือแก้ไข IP เซิร์ฟเวอร์ด้วยตนเอง")
                        .font(.subheadline.bold())
                        .foregroundColor(t.inkPrimary)
                    Spacer()
                    Image(systemName: showManualForm ? "chevron.up" : "chevron.down")
                        .foregroundColor(t.inkSub)
                }
            }

            if showManualForm {
                VStack(spacing: 10) {
                    labeledField("ชื่อเครื่อง (เช่น คอมบ้าน / Linux)", text: $editName)
                    labeledField("IP ในบ้าน (Wi-Fi LAN เช่น 192.168.0.8)", text: $editLan, keyboard: .numbersAndPunctuation)
                    labeledField("IP นอกบ้าน (Tailscale VPN เช่น 100.x.x.x)", text: $editVpn, keyboard: .numbersAndPunctuation)
                    labeledField("พอร์ต (ค่าเริ่มต้น 8088)", text: $editPort, keyboard: .numberPad)

                    Toggle("สลับ Wi-Fi ↔ VPN อัตโนมัติเมื่อหลุด", isOn: $store.autoFailover)
                        .font(.subheadline)
                        .foregroundColor(t.inkPrimary)
                        .tint(t.accentBg)

                    if !store.testConnectMessage.isEmpty {
                        Text(store.testConnectMessage)
                            .font(.caption.bold())
                            .foregroundColor(store.testConnectOk == true ? t.onlineText : (store.testConnectOk == false ? t.offlineText : t.warnText))
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(10)
                            .background(t.cardInner)
                            .cornerRadius(10)
                    }

                    HStack(spacing: 10) {
                        Button("ทดสอบเชื่อม") {
                            store.runConnectionTest(name: editName, lan: editLan, vpn: editVpn, portStr: editPort)
                        }
                        .font(.subheadline.bold())
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                        .background(t.secBtnBg)
                        .foregroundColor(t.secBtnInk)
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(t.stroke, lineWidth: 1))
                        .cornerRadius(12)

                        Button("บันทึกและเปิดดู") {
                            if store.saveManualInputs(name: editName, lan: editLan, vpn: editVpn, portStr: editPort) {
                                store.loadedBaseUrl = ""
                                store.serverReachable = false
                                store.showToast("บันทึกเครื่องเซิร์ฟเวอร์เรียบร้อยแล้ว")
                                store.currentTab = .live
                                store.connectAndLoad(forceReload: true)
                            }
                        }
                        .font(.subheadline.bold())
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                        .background(t.accentBg)
                        .foregroundColor(t.accentInk)
                        .cornerRadius(12)
                    }
                }
            }
        }
        .padding(16)
        .background(t.card)
        .overlay(RoundedRectangle(cornerRadius: 18).stroke(t.stroke, lineWidth: 1))
        .cornerRadius(18)
    }

    private func labeledField(_ placeholder: String, text: Binding<String>, keyboard: UIKeyboardType = .default) -> some View {
        TextField(placeholder, text: text)
            .keyboardType(keyboard)
            .autocorrectionDisabled(true)
            .textInputAutocapitalization(.never)
            .padding(12)
            .background(t.cardInner)
            .foregroundColor(t.inkPrimary)
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(t.stroke, lineWidth: 1))
            .cornerRadius(12)
    }
}
