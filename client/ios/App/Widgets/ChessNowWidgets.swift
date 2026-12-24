import SwiftUI
import WidgetKit

@main
struct ChessNowWidgets: WidgetBundle {
    var body: some Widget {
        ShortcutsWidget()
        RecordWidget()
        GamesWidget()
        ReviewWidget()
    }
}

// MARK: - Shared pieces

private extension Color {
    static let page = Color(red: 0x1A / 255, green: 0x12 / 255, blue: 0x0A / 255)
    static let cream = Color(red: 0xF0 / 255, green: 0xD9 / 255, blue: 0xB5 / 255)
    static let gold = Color(red: 0xD4 / 255, green: 0xA0 / 255, blue: 0x55 / 255)
    static let faded = cream.opacity(0.72)
    static let pageTop = Color(red: 0x38 / 255, green: 0x27 / 255, blue: 0x17 / 255)
    static let goldLight = Color(red: 0xEB / 255, green: 0xC2 / 255, blue: 0x82 / 255)
}

/// `data` is nil until the app has been opened once.
struct Entry: TimelineEntry {
    let date = Date()
    let data: WidgetData?
}

/// One entry, kept until the app reloads the widgets.
struct Provider: TimelineProvider {
    func placeholder(in context: Context) -> Entry { Entry(data: nil) }
    func getSnapshot(in context: Context, completion: @escaping (Entry) -> Void) {
        completion(Entry(data: WidgetStore.load()))
    }
    func getTimeline(in context: Context, completion: @escaping (Timeline<Entry>) -> Void) {
        completion(Timeline(entries: [Entry(data: WidgetStore.load())], policy: .never))
    }
}

/// Warm wood with a chessboard fading in from the top right corner.
private struct Backdrop: View {
    var body: some View {
        ZStack {
            LinearGradient(colors: [.pageTop, .page], startPoint: .topTrailing, endPoint: .bottomLeading)
            Canvas { context, size in
                let side = size.height / 5
                for row in 0..<5 {
                    for column in 0..<5 where (row + column).isMultiple(of: 2) {
                        let square = CGRect(x: size.width - CGFloat(column + 1) * side, y: CGFloat(row) * side,
                                            width: side, height: side)
                        context.fill(Path(square), with: .color(.cream.opacity(0.09 - Double(row + column) * 0.012)))
                    }
                }
            }
        }
    }
}

/// A raised tile; the main one is gold. Tinted home screens get plain see-through tiles.
private struct Tile: ViewModifier {
    @Environment(\.widgetRenderingMode) private var mode
    var gold = false
    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: 16, style: .continuous)
        let solid = gold && mode == .fullColor
        content
            .background(LinearGradient(colors: solid ? [.goldLight, .gold] : [.cream.opacity(gold ? 0.26 : 0.17), .cream.opacity(gold ? 0.2 : 0.09)],
                                       startPoint: .top, endPoint: .bottom), in: shape)
            .overlay(shape.strokeBorder(Color.cream.opacity(solid ? 0.5 : 0.16), lineWidth: 1))
    }
}

/// The split pawn. Its two halves stay apart on tinted home screens too.
private struct Pawn: View {
    var size: CGFloat
    var ink = false // dark, on a gold tile
    var body: some View {
        ZStack {
            Image("PawnLeft").resizable().foregroundStyle(ink ? Color.page.opacity(0.55) : Color.cream)
            Image("PawnRight").resizable().foregroundStyle(ink ? Color.page : Color.gold).widgetAccentable()
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

private struct Header: View {
    var title: String
    var trailing = ""
    var body: some View {
        HStack(spacing: 5) {
            Pawn(size: 17)
            Text(title).font(.caption.weight(.semibold)).foregroundStyle(Color.gold).widgetAccentable()
            Spacer(minLength: 0)
            Text(trailing).font(.caption2).foregroundStyle(Color.faded)
        }
        .lineLimit(1)
        .minimumScaleFactor(0.8)
    }
}

private struct EmptyMessage: View {
    var header: String
    var title: String
    var hint: String
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Header(title: header)
            Spacer(minLength: 0)
            Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(Color.cream)
            Text(hint).font(.caption).foregroundStyle(Color.faded)
            Spacer(minLength: 0)
        }
        .minimumScaleFactor(0.75)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

private extension View {
    func chessNowStyle() -> some View {
        containerBackground(for: .widget) { Backdrop() }
            .environment(\.colorScheme, .dark)
            .dynamicTypeSize(...DynamicTypeSize.xLarge) // the space is fixed
    }
}

private func shortDate(_ date: Date) -> String {
    let sameYear = Calendar.current.isDate(date, equalTo: Date(), toGranularity: .year)
    let style = Date.FormatStyle.dateTime.day().month(.abbreviated)
    return date.formatted(sameYear ? style : style.year())
}

private extension WidgetData.Game {
    var shownDate: String {
        guard let day = try? Date(date, strategy: Date.ParseStrategy(
            format: "\(year: .defaultDigits)-\(month: .twoDigits)-\(day: .twoDigits)", timeZone: .current))
        else { return "" }
        return shortDate(day)
    }
    var shownResult: String {
        switch result {
        case "1-0", "0-1": return result
        case "1/2-1/2": return "½–½"
        default: return "Unfinished"
        }
    }
    /// White's and Black's half of the score.
    var points: (String, String) {
        switch result {
        case "1-0": return ("1", "0")
        case "0-1": return ("0", "1")
        case "1/2-1/2": return ("½", "½")
        default: return ("–", "–")
        }
    }
    var spoken: String {
        let outcome: String
        switch result {
        case "1-0": outcome = "White won"
        case "0-1": outcome = "Black won"
        case "1/2-1/2": outcome = "Draw"
        default: outcome = "Unfinished"
        }
        return ["\(white) against \(black)", outcome, shownDate].filter { !$0.isEmpty }.joined(separator: ", ")
    }
}

/// Filled for White, outlined for Black, so colour alone never carries the meaning.
private struct SideDot: View {
    var white: Bool
    var body: some View {
        Image(systemName: white ? "circle.fill" : "circle").font(.system(size: 8)).foregroundStyle(Color.cream)
    }
}

private struct PlayerLine: View {
    var white: Bool
    var name: String
    var value: String
    var body: some View {
        HStack(spacing: 5) {
            SideDot(white: white)
            Text(name).foregroundStyle(Color.cream).lineLimit(1)
            Spacer(minLength: 4)
            Text(value).fontWeight(.semibold).monospacedDigit().foregroundStyle(Color.gold)
                .widgetAccentable().lineLimit(1).fixedSize()
        }
    }
}

// MARK: - Three buttons

/// Medium only: a small widget is one tap target.
struct ShortcutsWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: WidgetKind.shortcuts, provider: Provider()) { entry in
            ShortcutsView(data: entry.data).chessNowStyle()
        }
        .configurationDisplayName("ChessNow buttons")
        .description("Record a game, open My games, or analyze your latest Chess.com game.")
        .supportedFamilies([.systemMedium])
    }
}

private struct ShortcutsView: View {
    var data: WidgetData?

    var body: some View {
        GeometryReader { space in
            HStack(spacing: 10) {
                RecordTile()
                VStack(spacing: 10) {
                    ShortcutRow(title: "My games", detail: saved, icon: "folder.fill", link: .games)
                    ShortcutRow(title: "Analyze latest", detail: data?.newer.map { "vs \($0.opponent)" } ?? "Chess.com",
                                icon: "magnifyingglass", link: .latest, spoken: "Analyze latest Chess.com game")
                }
                .frame(width: space.size.width * 0.54) // the longer words are here
            }
        }
    }

    private var saved: String {
        guard let total = data?.total, total > 0 else { return "Saved on this iPhone" }
        return "\(total) saved"
    }
}

private struct RecordTile: View {
    @Environment(\.widgetRenderingMode) private var mode

    var body: some View {
        let ink = mode == .fullColor ? Color.page : Color.cream
        Link(destination: WidgetLink.record.url) {
            VStack(alignment: .leading, spacing: 1) {
                HStack(alignment: .top) {
                    Image(systemName: "plus").font(.title3.weight(.bold))
                        .frame(width: 38, height: 38)
                        .background(ink.opacity(0.14), in: Circle())
                    Spacer(minLength: 0)
                    Pawn(size: 42, ink: mode == .fullColor)
                }
                Spacer(minLength: 0)
                Text("Record a game").font(.headline)
                Text("Engine off").font(.caption).opacity(0.75)
            }
            .lineLimit(1)
            .minimumScaleFactor(0.75)
            .foregroundStyle(ink)
            .padding(12)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
            .modifier(Tile(gold: true))
            .contentShape(Rectangle())
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Record a game, engine off")
        .accessibilityAddTraits(.isButton)
    }
}

private struct ShortcutRow: View {
    var title: String
    var detail: String
    var icon: String
    var link: WidgetLink
    var spoken: String?

    var body: some View {
        Link(destination: link.url) {
            HStack(spacing: 8) {
                Image(systemName: icon).font(.subheadline.weight(.semibold))
                    .foregroundStyle(Color.goldLight).widgetAccentable()
                    .frame(width: 28, height: 28)
                    .background(Color.gold.opacity(0.2), in: Circle())
                VStack(alignment: .leading, spacing: 1) {
                    Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(Color.cream)
                    Text(detail).font(.caption2).foregroundStyle(Color.faded)
                }
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 8)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .modifier(Tile())
            .contentShape(Rectangle())
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel([spoken ?? title, detail].joined(separator: ", "))
        .accessibilityAddTraits(.isButton)
    }
}

// MARK: - Record a game

struct RecordWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: WidgetKind.record, provider: Provider()) { _ in
            RecordView().chessNowStyle().widgetURL(WidgetLink.record.url)
        }
        .configurationDisplayName("Record a game")
        .description("Start writing down a new game, with the engine off.")
        .supportedFamilies([.systemSmall])
    }
}

private struct RecordView: View {
    @Environment(\.widgetRenderingMode) private var mode

    var body: some View {
        VStack(spacing: 8) {
            Pawn(size: 64)
            Label("Record a game", systemImage: "plus")
                .labelStyle(.titleAndIcon)
                .font(.footnote.weight(.bold))
                .lineLimit(1)
                .minimumScaleFactor(0.7)
                .foregroundStyle(mode == .fullColor ? Color.page : Color.cream)
                .padding(.vertical, 8)
                .padding(.horizontal, 6)
                .frame(maxWidth: .infinity)
                .background(LinearGradient(colors: mode == .fullColor ? [.goldLight, .gold] : [.gold.opacity(0.25)],
                                           startPoint: .top, endPoint: .bottom), in: Capsule())
            Text("Engine off").font(.caption2).foregroundStyle(Color.faded)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Record a game, engine off")
        .accessibilityAddTraits(.isButton)
    }
}

// MARK: - My games

struct GamesWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: WidgetKind.games, provider: Provider()) { entry in
            GamesView(data: entry.data).chessNowStyle()
        }
        .configurationDisplayName("My games")
        .description("Your newest saved games. Tap one to open it.")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

private struct GamesView: View {
    @Environment(\.widgetFamily) private var family
    var data: WidgetData?

    var body: some View {
        if let data, let newest = data.games.first {
            if family == .systemSmall {
                small(newest).widgetURL(WidgetLink.game(id: newest.id).url)
            } else {
                list(data).widgetURL(WidgetLink.games.url)
            }
        } else if data != nil {
            EmptyMessage(header: "My games", title: "No saved games yet", hint: "Tap to record your first one.")
                .widgetURL(WidgetLink.record.url)
        } else {
            EmptyMessage(header: "My games", title: "Open ChessNow", hint: "Your saved games will then show here.")
                .widgetURL(WidgetLink.games.url)
        }
    }

    private func small(_ game: WidgetData.Game) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Header(title: "My games")
            Spacer(minLength: 0)
            PlayerLine(white: true, name: game.white, value: game.points.0)
            PlayerLine(white: false, name: game.black, value: game.points.1)
            Spacer(minLength: 0)
            Text([game.result == "*" ? "Unfinished" : "", game.shownDate].filter { !$0.isEmpty }.joined(separator: " · "))
                .font(.caption2).foregroundStyle(Color.faded).lineLimit(1).minimumScaleFactor(0.8)
        }
        .font(.subheadline)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Newest saved game: \(game.spoken)")
    }

    private func list(_ data: WidgetData) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Header(title: "My games", trailing: "\(data.total) saved")
                .accessibilityElement(children: .combine)
                .padding(.bottom, 6)
            ForEach(data.games.prefix(3), id: \.id) { game in
                Link(destination: WidgetLink.game(id: game.id).url) {
                    HStack(spacing: 8) {
                        ViewThatFits(in: .horizontal) {
                            Text("\(game.white) vs \(game.black)").font(.subheadline)
                            VStack(alignment: .leading, spacing: 0) { // long names: both stay readable
                                Text(game.white)
                                Text(game.black)
                            }
                            .font(.caption2)
                        }
                        .foregroundStyle(Color.cream)
                        Spacer(minLength: 4)
                        Text(game.shownDate).font(.caption2).foregroundStyle(Color.faded).fixedSize()
                        Text(game.shownResult).font(.caption.weight(.semibold)).monospacedDigit()
                            .foregroundStyle(Color.goldLight).widgetAccentable().fixedSize()
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(Color.gold.opacity(0.2), in: Capsule())
                    }
                    .lineLimit(1)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .contentShape(Rectangle())
                }
                .overlay(alignment: .top) { Color.cream.opacity(0.14).frame(height: 1) }
                .frame(maxHeight: 40)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(game.spoken)
                .accessibilityAddTraits(.isLink)
            }
            Spacer(minLength: 0)
        }
    }
}

// MARK: - Latest Chess.com analysis

struct ReviewWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: WidgetKind.review, provider: Provider()) { entry in
            ReviewView(data: entry.data).chessNowStyle()
        }
        .configurationDisplayName("Chess.com analysis")
        .description("The Chess.com game you reviewed last, with accuracy and final position.")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

private struct ReviewView: View {
    @Environment(\.widgetFamily) private var family
    @Environment(\.widgetRenderingMode) private var mode
    var data: WidgetData?

    var body: some View {
        if let review = data?.review {
            Group {
                if family == .systemSmall { small(review) } else { medium(review) }
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(spoken(review))
            .accessibilityAddTraits(.isLink)
            .widgetURL(WidgetLink.review.url)
        } else {
            EmptyMessage(header: "Chess.com",
                         title: data == nil ? "Open ChessNow" : "No review yet",
                         hint: data?.newer.map { "Tap to review your game against \($0.opponent)." }
                             ?? "Tap to load your Chess.com games and review one.")
                .widgetURL(WidgetLink.analysis.url)
        }
    }

    // Tinted and clear home screens turn emoji into solid blobs
    private var emojiWorks: Bool { mode == .fullColor }
    private var newMark: String { emojiWorks ? "🆕" : "•" }

    private func small(_ review: WidgetData.Review) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(alignment: .top, spacing: 8) {
                board(review)
                VStack(alignment: .leading, spacing: 3) {
                    Pawn(size: 17)
                    Text(review.outcome).font(.subheadline.weight(.semibold)).foregroundStyle(Color.cream)
                    Text(date(review)).font(.caption2).foregroundStyle(Color.faded)
                }
                .lineLimit(1)
                .minimumScaleFactor(0.7)
            }
            players(review).font(.caption)
            if data?.newer != nil {
                Text("\(newMark) Newer game to review").font(.caption2).foregroundStyle(Color.faded)
                    .lineLimit(1).minimumScaleFactor(0.7)
            }
        }
    }

    private func medium(_ review: WidgetData.Review) -> some View {
        HStack(spacing: 14) {
            board(review)
            VStack(alignment: .leading, spacing: 5) {
                Header(title: "Chess.com analysis")
                Text([review.outcome, date(review)].filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(Color.faded).lineLimit(1)
                players(review).font(.subheadline)
                Spacer(minLength: 0)
                if !review.marks.isEmpty {
                    HStack(spacing: 7) {
                        ForEach(review.marks.prefix(5), id: \.label) { mark in
                            Text("\(emojiWorks ? mark.emoji : mark.symbol) \(mark.count)").fixedSize()
                        }
                    }
                    .font(.caption).foregroundStyle(Color.cream)
                }
                if let newer = data?.newer {
                    Text("\(newMark) Not reviewed yet: vs \(newer.opponent)")
                        .font(.caption2).foregroundStyle(Color.faded).lineLimit(1).minimumScaleFactor(0.8)
                }
            }
        }
    }

    private func players(_ review: WidgetData.Review) -> some View {
        VStack(spacing: 3) {
            PlayerLine(white: true, name: review.white, value: percent(review.whiteAccuracy))
            PlayerLine(white: false, name: review.black, value: percent(review.blackAccuracy))
        }
    }

    private func board(_ review: WidgetData.Review) -> some View {
        let picture = Image(uiImage: BoardImage.draw(fen: review.fen, fromBlack: review.playedBlack))
        return Group {
            if #available(iOS 18.0, *) {
                picture.resizable().widgetAccentedRenderingMode(.desaturated)
            } else {
                picture.resizable()
            }
        }
        .aspectRatio(1, contentMode: .fit)
        .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 6, style: .continuous).strokeBorder(Color.cream.opacity(0.25), lineWidth: 1))
    }

    private func date(_ review: WidgetData.Review) -> String {
        review.endTime.map { shortDate(Date(timeIntervalSince1970: $0)) } ?? ""
    }

    private func percent(_ accuracy: Double?) -> String {
        accuracy.map { $0.formatted(.number.precision(.fractionLength(0...1))) + "%" } ?? "–"
    }

    private func spoken(_ review: WidgetData.Review) -> String {
        let marks = review.marks.map { "\($0.label): \($0.count)" }.joined(separator: ", ")
        return [
            "Latest Chess.com analysis",
            "\(review.white), White, accuracy \(percent(review.whiteAccuracy))",
            "\(review.black), Black, accuracy \(percent(review.blackAccuracy))",
            review.outcome, date(review), marks,
            data?.newer.map { "A newer game against \($0.opponent) is not reviewed yet" } ?? "",
        ].filter { !$0.isEmpty }.joined(separator: ". ")
    }
}
