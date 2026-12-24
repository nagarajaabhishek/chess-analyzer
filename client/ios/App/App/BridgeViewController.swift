import Capacitor
import UIKit

/// Capacitor's view controller plus the app's own plugins (used by Main.storyboard).
class BridgeViewController: CAPBridgeViewController {
    override func capacitorDidLoad() {
        bridge?.registerPluginInstance(GoogleAuthPlugin())
    }
}
