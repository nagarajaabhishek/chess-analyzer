import Foundation

/// What the app hands to the home screen widgets. Written by the app into the App Group
/// container and read by the widget extension; it never leaves the device.
struct WidgetData: Codable, Equatable {
    struct Game: Codable, Equatable {
        var id: String
        var white: String
        var black: String
        var result: String // PGN result: 1-0, 0-1, 1/2-1/2 or * while unfinished
        var date: String   // yyyy-mm-dd, or empty when unknown
    }

    struct Mark: Codable, Equatable {
        var emoji: String
        var symbol: String // plain text, for tinted home screens
        var label: String
        var count: Int
    }

    struct Review: Codable, Equatable {
        var white: String
        var black: String
        var whiteAccuracy: Double?
        var blackAccuracy: Double?
        var outcome: String // Win, Loss or Draw for the player whose games were loaded; may be empty
        var playedBlack: Bool
        var endTime: Double?
        var fen: String
        var marks: [Mark]
    }

    struct NewerGame: Codable, Equatable {
        var opponent: String
    }

    var games: [Game]
    var total: Int
    var review: Review?
    var newer: NewerGame?
}

enum WidgetStore {
    static let appGroup = "group.com.abhisheknagaraja.chesslens"

    private static var file: URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroup)?
            .appendingPathComponent("widgets.json")
    }

    static func load() -> WidgetData? {
        guard let file, let data = try? Data(contentsOf: file) else { return nil }
        return try? JSONDecoder().decode(WidgetData.self, from: data)
    }

    static func save(_ value: WidgetData) throws {
        guard let file else { throw CocoaError(.fileNoSuchFile) }
        try JSONEncoder().encode(value).write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }
}

enum WidgetKind {
    static let shortcuts = "Shortcuts"
    static let record = "RecordGame"
    static let games = "MyGames"
    static let review = "ChessComReview"
}

/// The only links the app accepts: chessnow://record, games, game/<id>, review, latest and analysis.
enum WidgetLink: Equatable {
    case record, games, review, latest, analysis
    case game(id: String)

    static let scheme = "chessnow"

    var url: URL {
        var parts = URLComponents()
        parts.scheme = Self.scheme
        parts.host = route
        if case .game(let id) = self { parts.path = "/" + id }
        return parts.url ?? URL(string: "\(Self.scheme)://games")!
    }

    var route: String {
        switch self {
        case .record: return "record"
        case .games: return "games"
        case .review: return "review"
        case .latest: return "latest"
        case .analysis: return "analysis"
        case .game: return "game"
        }
    }

    init?(url: URL) {
        guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
              parts.scheme?.lowercased() == Self.scheme,
              parts.query == nil, parts.fragment == nil, parts.user == nil, parts.port == nil
        else { return nil }
        switch (parts.host, parts.path) {
        case ("record", ""): self = .record
        case ("games", ""): self = .games
        case ("review", ""): self = .review
        case ("latest", ""): self = .latest
        case ("analysis", ""): self = .analysis
        case ("game", let path):
            // A saved game's file name. The web side also checks that the game exists.
            let id = String(path.dropFirst())
            guard !id.isEmpty, id.count <= 200, !id.hasPrefix("."), !id.contains("/"), !id.contains("\\"),
                  id.rangeOfCharacter(from: .controlCharacters) == nil
            else { return nil }
            self = .game(id: id)
        default: return nil
        }
    }
}
