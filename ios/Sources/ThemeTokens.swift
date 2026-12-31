import SwiftUI

extension Color {
    init(hex: UInt32, alpha: Double = 1.0) {
        let r = Double((hex >> 16) & 0xFF) / 255.0
        let g = Double((hex >> 8) & 0xFF) / 255.0
        let b = Double(hex & 0xFF) / 255.0
        self.init(.sRGB, red: r, green: g, blue: b, opacity: alpha)
    }
}

struct ThemeTokens {
    let dark: Bool

    // Unified True Dark (Midnight Slate) & True Light (Crisp White/Slate) + Security Blue Accent
    var bgMain: Color { dark ? Color(hex: 0x0B1120) : Color(hex: 0xF1F5F9) }
    var bgBar: Color { dark ? Color(hex: 0x111827) : Color(hex: 0xFFFFFF) }
    var bgQuick: Color { dark ? Color(hex: 0x0F172A) : Color(hex: 0xE2E8F0) }
    var divider: Color { dark ? Color(hex: 0x1F2937) : Color(hex: 0xCBD5E1) }
    var card: Color { dark ? Color(hex: 0x162032) : Color(hex: 0xFFFFFF) }
    var cardInner: Color { dark ? Color(hex: 0x1E293B) : Color(hex: 0xF8FAFC) }
    var stroke: Color { dark ? Color(hex: 0x334155) : Color(hex: 0xCBD5E1) }

    var inkPrimary: Color { dark ? Color(hex: 0xF8FAFC) : Color(hex: 0x0F172A) }
    var inkSub: Color { dark ? Color(hex: 0x94A3B8) : Color(hex: 0x475569) }

    var accentBg: Color { Color(hex: 0x0284C7) }
    var accentInk: Color { Color.white }
    var accentHighlight: Color { dark ? Color(hex: 0x38BDF8) : Color(hex: 0x0284C7) }
    var activeCardBg: Color { dark ? Color(hex: 0x0F2942) : Color(hex: 0xE0F2FE) }
    var activeCardText: Color { dark ? Color(hex: 0x7DD3FC) : Color(hex: 0x0369A1) }

    var secBtnBg: Color { dark ? Color(hex: 0x1E293B) : Color(hex: 0xF1F5F9) }
    var secBtnInk: Color { dark ? Color(hex: 0xE2E8F0) : Color(hex: 0x0F172A) }

    var vpnBg: Color { Color(hex: 0xF59E0B) }
    var vpnInk: Color { Color(hex: 0x1C1917) }

    var onlineDot: Color { dark ? Color(hex: 0x22C55E) : Color(hex: 0x16A34A) }
    var onlineText: Color { dark ? Color(hex: 0x86EFAC) : Color(hex: 0x15803D) }
    var warnDot: Color { dark ? Color(hex: 0xFACC15) : Color(hex: 0xD97706) }
    var warnText: Color { dark ? Color(hex: 0xFDE047) : Color(hex: 0xB45309) }
    var offlineDot: Color { dark ? Color(hex: 0xEF4444) : Color(hex: 0xDC2626) }
    var offlineText: Color { dark ? Color(hex: 0xFCA5A5) : Color(hex: 0xDC2626) }
    var deleteBg: Color { dark ? Color(hex: 0x2A1215) : Color(hex: 0xFEE2E2) }
    var deleteInk: Color { dark ? Color(hex: 0xFCA5A5) : Color(hex: 0xB91C1C) }

    var navInactive: Color { dark ? Color(hex: 0x94A3B8) : Color(hex: 0x64748B) }
}
