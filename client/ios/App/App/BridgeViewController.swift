import Capacitor
import UIKit
import WidgetKit

/// Capacitor's view controller plus the app's own plugins (used by Main.storyboard).
class BridgeViewController: CAPBridgeViewController {
    override func capacitorDidLoad() {
        bridge?.registerPluginInstance(ChessNowWidgetsPlugin())
        bridge?.registerPluginInstance(GoogleAuthPlugin())
    }
}

/// Bridge to static/js/widgets.js: `update` stores what the widgets show, and the
/// `open` event tells the web app which widget was tapped.
@objc(ChessNowWidgetsPlugin)
class ChessNowWidgetsPlugin: CAPPlugin, CAPBridgedPlugin {
    let identifier = "ChessNowWidgetsPlugin"
    let jsName = "ChessNowWidgets"
    let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "update", returnType: CAPPluginReturnPromise)
    ]

    override func load() {
        NotificationCenter.default.addObserver(
            self, selector: #selector(urlOpened(_:)), name: .capacitorOpenURL, object: nil)
        // Cold start: the link can arrive before this plugin exists
        if let url = ApplicationDelegateProxy.shared.lastURL { open(url) }
    }

    @objc private func urlOpened(_ notification: Notification) {
        if let url = (notification.object as? [String: Any])?["url"] as? URL { open(url) }
    }

    private func open(_ url: URL) {
        guard let link = WidgetLink(url: url) else { return }
        var data = ["route": link.route]
        if case .game(let id) = link { data["id"] = id }
        // Kept until the web app is ready to listen
        notifyListeners("open", data: data, retainUntilConsumed: true)
    }

    @objc func update(_ call: CAPPluginCall) {
        guard let json = call.getString("data"),
              let new = try? JSONDecoder().decode(WidgetData.self, from: Data(json.utf8))
        else { return call.reject("Unreadable widget data") }
        let old = WidgetStore.load()
        guard new != old else { return call.resolve() }
        do {
            try WidgetStore.save(new)
        } catch {
            return call.reject("Widget data could not be saved", nil, error)
        }
        if old == nil || new.games != old?.games || new.total != old?.total {
            WidgetCenter.shared.reloadTimelines(ofKind: WidgetKind.games)
        }
        if old == nil || new.review != old?.review || new.newer != old?.newer {
            WidgetCenter.shared.reloadTimelines(ofKind: WidgetKind.review)
        }
        call.resolve()
    }
}
