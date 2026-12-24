import AuthenticationServices
import Capacitor
import CryptoKit
import Security

/// Google sign-in for static/js/drive-backup.js. Google refuses to sign people in inside
/// a web view, so this uses the system sign-in sheet with an authorization code and PKCE.
/// The refresh token stays in the Keychain; the web app only gets short-lived access tokens.
@objc(ChessNowGoogleAuthPlugin)
class GoogleAuthPlugin: CAPPlugin, CAPBridgedPlugin, ASWebAuthenticationPresentationContextProviding {
    let identifier = "ChessNowGoogleAuthPlugin"
    let jsName = "ChessNowGoogleAuth"
    let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "getToken", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "signOut", returnType: CAPPluginReturnPromise)
    ]

    private var session: ASWebAuthenticationSession?

    private struct Tokens: Decodable {
        let access_token: String
        let expires_in: Int
        let refresh_token: String?
        let scope: String?
    }

    private enum Failure: Error {
        case refused   // Google no longer accepts the saved sign-in
        case offline
        case server
    }

    // MARK: Methods for the web app

    /// { clientId, scope, interactive } → { token, seconds }, or {} when signing in is needed
    /// and `interactive` is false. Rejects with "cancelled", "no-permission", "offline" or "sign-in".
    @objc func getToken(_ call: CAPPluginCall) {
        guard let clientId = call.getString("clientId"), let scope = call.getString("scope") else {
            return call.reject("clientId and scope are needed", "sign-in")
        }
        if call.getBool("interactive") ?? false {
            DispatchQueue.main.async { self.signIn(call, clientId: clientId, scope: scope) }
            return
        }
        guard let saved = Keychain.read() else { return call.resolve() }
        request(["client_id": clientId, "refresh_token": saved, "grant_type": "refresh_token"]) { result in
            switch result {
            case .success(let tokens):
                call.resolve(["token": tokens.access_token, "seconds": tokens.expires_in])
            case .failure(.refused):
                Keychain.delete()
                call.resolve()
            case .failure(let error):
                self.reject(call, error)
            }
        }
    }

    @objc func signOut(_ call: CAPPluginCall) {
        Keychain.delete()
        call.resolve()
    }

    // MARK: Signing in

    private func signIn(_ call: CAPPluginCall, clientId: String, scope: String) {
        guard session == nil else { return call.reject("Already signing in", "sign-in") }
        // Google's redirect for iOS clients is the client ID written backwards
        let scheme = clientId.split(separator: ".").reversed().joined(separator: ".")
        let redirect = "\(scheme):/oauth2redirect"
        let verifier = Self.random()
        let state = Self.random()
        let challenge = Self.base64URL(Data(SHA256.hash(data: Data(verifier.utf8))))

        var url = URLComponents(string: "https://accounts.google.com/o/oauth2/v2/auth")!
        url.queryItems = [
            "client_id": clientId, "redirect_uri": redirect, "response_type": "code", "scope": scope,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state
        ].map { URLQueryItem(name: $0.key, value: $0.value) }

        let session = ASWebAuthenticationSession(url: url.url!, callbackURLScheme: scheme) { [weak self] callback, error in
            guard let self = self else { return }
            self.session = nil
            guard let callback = callback else {
                let cancelled = (error as? ASWebAuthenticationSessionError)?.code == .canceledLogin
                return call.reject("Sign-in ended", cancelled ? "cancelled" : "sign-in", error)
            }
            let items = URLComponents(url: callback, resolvingAgainstBaseURL: false)?.queryItems ?? []
            let value = { (name: String) in items.first { $0.name == name }?.value }
            guard value("state") == state else { return call.reject("Unexpected answer", "sign-in") }
            guard let code = value("code") else {
                return call.reject("Google refused", value("error") == "access_denied" ? "cancelled" : "sign-in")
            }
            self.request([
                "client_id": clientId, "code": code, "code_verifier": verifier,
                "grant_type": "authorization_code", "redirect_uri": redirect
            ]) { result in
                switch result {
                case .success(let tokens):
                    // People can untick a permission on Google's page
                    guard (tokens.scope ?? "").split(separator: " ").contains(Substring(scope)) else {
                        return call.reject("Drive access not granted", "no-permission")
                    }
                    if let refresh = tokens.refresh_token { Keychain.save(refresh) }
                    call.resolve(["token": tokens.access_token, "seconds": tokens.expires_in])
                case .failure(let error):
                    self.reject(call, error)
                }
            }
        }
        session.presentationContextProvider = self
        self.session = session
        if !session.start() {
            self.session = nil
            call.reject("The sign-in sheet could not open", "sign-in")
        }
    }

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        bridge?.viewController?.view.window ?? ASPresentationAnchor()
    }

    private func reject(_ call: CAPPluginCall, _ error: Failure) {
        if case .offline = error { return call.reject("Google can't be reached", "offline") }
        call.reject("Google sign-in failed", "sign-in")
    }

    private func request(_ fields: [String: String], done: @escaping (Result<Tokens, Failure>) -> Void) {
        var request = URLRequest(url: URL(string: "https://oauth2.googleapis.com/token")!)
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~"))
        request.httpBody = Data(fields.map { key, value in
            "\(key)=\(value.addingPercentEncoding(withAllowedCharacters: allowed) ?? "")"
        }.joined(separator: "&").utf8)
        URLSession.shared.dataTask(with: request) { data, response, _ in
            guard let data = data, let status = (response as? HTTPURLResponse)?.statusCode else {
                return done(.failure(.offline))
            }
            if status == 200, let tokens = try? JSONDecoder().decode(Tokens.self, from: data) {
                return done(.success(tokens))
            }
            let reason = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["error"] as? String
            done(.failure(reason == "invalid_grant" ? .refused : .server))
        }.resume()
    }

    private static func random() -> String {
        var bytes = [UInt8](repeating: 0, count: 32)
        precondition(SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess)
        return base64URL(Data(bytes))
    }

    private static func base64URL(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }
}

/// The refresh token, readable only on this iPhone while it is unlocked.
private enum Keychain {
    private static let item: [String: Any] = [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "ChessNow Google Drive",
        kSecAttrAccount as String: "refresh_token"
    ]

    static func read() -> String? {
        var query = item
        query[kSecReturnData as String] = true
        var found: AnyObject?
        guard SecItemCopyMatching(query as CFDictionary, &found) == errSecSuccess, let data = found as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    static func save(_ token: String) {
        delete()
        var new = item
        new[kSecValueData as String] = Data(token.utf8)
        new[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        SecItemAdd(new as CFDictionary, nil)
    }

    static func delete() {
        SecItemDelete(item as CFDictionary)
    }
}
