import SwiftUI
import WebKit
import UIKit

private final class WeakScriptMessageHandler: NSObject, WKScriptMessageHandler {
    weak var delegate: WKScriptMessageHandler?
    init(_ delegate: WKScriptMessageHandler) { self.delegate = delegate }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        delegate?.userContentController(userContentController, didReceive: message)
    }
}

struct CCTVWebView: UIViewRepresentable {
    @ObservedObject var store: ServerStore

    private static let bridgeScript = """
    (function() {
      if (window.AndroidBridge) return;
      function send(fn, arg) {
        try {
          window.webkit.messageHandlers.cctvBridge.postMessage({ fn: fn, arg: arg });
        } catch (e) {}
      }
      window.AndroidBridge = {
        setTheme: function(m) { send('setTheme', String(m || 'dark')); },
        setKeepScreenOn: function(b) { send('setKeepScreenOn', !!b); },
        setViewerOpen: function(b) { send('setViewerOpen', !!b); },
        setFullscreen: function(b) { send('setFullscreen', !!b); },
        syncBottomNav: function(t) { send('syncBottomNav', String(t || 'live')); },
        openTelegram: function(u) { send('openTelegram', String(u || '')); },
        openExternalUrl: function(u) { send('openExternalUrl', String(u || '')); }
      };
    })();
    """

    func makeCoordinator() -> Coordinator {
        Coordinator(store: store)
    }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        config.allowsPictureInPictureMediaPlayback = true

        let ucc = WKUserContentController()
        let userScript = WKUserScript(source: Self.bridgeScript, injectionTime: .atDocumentStart, forMainFrameOnly: true)
        ucc.addUserScript(userScript)
        ucc.add(WeakScriptMessageHandler(context.coordinator), name: "cctvBridge")
        config.userContentController = ucc

        let webView = WKWebView(frame: .zero, configuration: config)
        webView.navigationDelegate = context.coordinator
        webView.isOpaque = false
        webView.backgroundColor = UIColor(store.theme.bgMain)
        webView.scrollView.backgroundColor = UIColor(store.theme.bgMain)
        webView.scrollView.bounces = true
        webView.allowsBackForwardNavigationGestures = false
        return webView
    }

    func updateUIView(_ webView: WKWebView, context: Context) {
        let bg = UIColor(store.theme.bgMain)
        webView.backgroundColor = bg
        webView.scrollView.backgroundColor = bg

        // Handle bundled manual tab
        if store.currentTab == .manual {
            if context.coordinator.lastLoadedKind != "manual" || context.coordinator.lastReloadToken != store.webReloadToken {
                context.coordinator.lastLoadedKind = "manual"
                context.coordinator.lastReloadToken = store.webReloadToken
                if let fileUrl = Bundle.main.url(forResource: "manual", withExtension: "html") {
                    webView.loadFileURL(fileUrl, allowingReadAccessTo: fileUrl.deletingLastPathComponent())
                }
            } else if context.coordinator.lastThemeToken != store.jsThemePushTrigger {
                context.coordinator.lastThemeToken = store.jsThemePushTrigger
                let m = store.darkMode ? "dark" : "light"
                webView.evaluateJavaScript("if(typeof setThemeFromApp==='function'){setThemeFromApp('\(m)');}", completionHandler: nil)
            }
            return
        }

        // Handle live / recs server tabs
        if store.currentTab == .live || store.currentTab == .recs {
            let base = store.loadedBaseUrl.isEmpty ? store.activeBaseUrl : store.loadedBaseUrl
            let needsLoad = (context.coordinator.lastLoadedKind != "server")
                || (context.coordinator.lastLoadedBase != base)
                || (context.coordinator.lastReloadToken != store.webReloadToken)

            if needsLoad && store.serverReachable {
                context.coordinator.lastLoadedKind = "server"
                context.coordinator.lastLoadedBase = base
                context.coordinator.lastReloadToken = store.webReloadToken
                context.coordinator.lastThemeToken = store.jsThemePushTrigger
                context.coordinator.lastTabToken = store.jsTabSyncTrigger
                let themeStr = store.darkMode ? "dark" : "light"
                if let url = URL(string: "\(base)?app=1&theme=\(themeStr)") {
                    var req = URLRequest(url: url)
                    req.cachePolicy = .reloadIgnoringLocalCacheData
                    webView.load(req)
                }
                return
            }

            if context.coordinator.lastTabToken != store.jsTabSyncTrigger {
                context.coordinator.lastTabToken = store.jsTabSyncTrigger
                let jsTab = store.currentTab == .recs ? "Recs" : "Cams"
                webView.evaluateJavaScript("if(typeof showTab==='function'){showTab('\(jsTab)');}", completionHandler: nil)
            }

            if context.coordinator.lastThemeToken != store.jsThemePushTrigger {
                context.coordinator.lastThemeToken = store.jsThemePushTrigger
                let m = store.darkMode ? "dark" : "light"
                webView.evaluateJavaScript("if(typeof setThemeFromApp==='function'){setThemeFromApp('\(m)');}", completionHandler: nil)
            }
        }
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        let store: ServerStore
        var lastLoadedKind: String = ""
        var lastLoadedBase: String = ""
        var lastReloadToken: Int = -1
        var lastTabToken: Int = -1
        var lastThemeToken: Int = -1

        init(store: ServerStore) {
            self.store = store
        }

        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
            Task { @MainActor in
                store.isLoadingWeb = true
            }
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            Task { @MainActor in
                store.isLoadingWeb = false
                let m = store.darkMode ? "dark" : "light"
                webView.evaluateJavaScript("if(typeof setThemeFromApp==='function'){setThemeFromApp('\(m)');}", completionHandler: nil)
                if store.currentTab == .live || store.currentTab == .recs {
                    let jsTab = store.currentTab == .recs ? "Recs" : "Cams"
                    webView.evaluateJavaScript("if(typeof showTab==='function'){showTab('\(jsTab)');}", completionHandler: nil)
                }
            }
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            let nsErr = error as NSError
            if nsErr.code == NSURLErrorCancelled { return }
            Task { @MainActor in
                store.isLoadingWeb = false
                if store.currentTab == .live || store.currentTab == .recs {
                    store.serverReachable = false
                    store.loadedBaseUrl = ""
                    store.connectionState = .offline
                }
            }
        }

        func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
            guard message.name == "cctvBridge",
                  let dict = message.body as? [String: Any],
                  let fn = dict["fn"] as? String else { return }
            let arg = dict["arg"]
            Task { @MainActor in
                switch fn {
                case "setTheme":
                    if let s = arg as? String { store.setThemeFromWeb(s) }
                case "setKeepScreenOn":
                    let enable = (arg as? Bool) ?? false
                    UIApplication.shared.isIdleTimerDisabled = enable
                case "setViewerOpen":
                    let open = (arg as? Bool) ?? false
                    store.viewerOpen = open
                    if !open { store.isFullscreen = false }
                case "setFullscreen":
                    store.isFullscreen = (arg as? Bool) ?? false
                case "syncBottomNav":
                    if let t = arg as? String {
                        if t == "recs" { store.currentTab = .recs }
                        else if t == "live" { store.currentTab = .live }
                    }
                case "openTelegram":
                    store.openTelegramApp(botUrl: (arg as? String) ?? "")
                case "openExternalUrl":
                    if let u = arg as? String { store.openExternal(u) }
                default:
                    break
                }
            }
        }
    }
}
