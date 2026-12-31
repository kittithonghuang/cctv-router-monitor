import SwiftUI

@main
struct CCTVMonitorApp: App {
    @StateObject private var store = ServerStore()

    var body: some Scene {
        WindowGroup {
            ContentView(store: store)
                .preferredColorScheme(store.darkMode ? .dark : .light)
        }
    }
}
