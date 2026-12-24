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

/// The split pawn. Its two halves stay apart on tinted home screens too.
private struct Pawn: View {
    var size: CGFloat
    var body: some View {
        ZStack {
            Image("PawnLeft").resizable().foregroundStyle(Color.cream)
            Image("PawnRight").resizable().foregroundStyle(Color.gold).widgetAccentable()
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
        containerBackground(Color.page, for: .widget)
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
        StaticConfiguration(kind: WidgetKind.shortcuts, provider: Provider()) { _ in
            ShortcutsView().chessNowStyle()
        }
        .configurationDisplayName("ChessNow buttons")
        .description("Record a game, open My games, or analyze your latest Chess.com game.")
        .supportedFamilies([.systemMedium])
    }
}

private struct ShortcutsView: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Header(title: "ChessNow")
            HStack(spacing: 8) {
                ShortcutButton(title: "Record a game", icon: "square.and.pencil", link: .record, filled: true)
                ShortcutButton(title: "My games", icon: "folder", link: .games)
                ShortcutButton(title: "Analyze latest", icon: "magnifyingglass", link: .latest,
                               spoken: "Analyze latest Chess.com game", detail: "Chess.com")
            }
        }
    }
}

private struct ShortcutButton: View {
    @Environment(\.widgetRenderingMode) private var mode
    var title: String
    var icon: String
    var link: WidgetLink
    var filled = false
    var spoken: String?
    var detail: String?

    var body: some View {
        let solid = filled && mode == .fullColor
        Link(destination: link.url) {
            VStack(spacing: 5) {
                Image(systemName: icon).font(.title3.weight(.semibold))
                    .foregroundStyle(solid ? Color.page : Color.gold).widgetAccentable()
                Text(title).font(.caption.weight(.semibold)).multilineTextAlignment(.center).lineLimit(2)
                if let detail {
                    Text(detail).font(.caption2).opacity(0.75).lineLimit(1)
                }
            }
            .minimumScaleFactor(0.75)
            .foregroundStyle(solid ? Color.page : Color.cream)
            .padding(6)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(solid ? Color.gold : Color.cream.opacity(filled ? 0.24 : 0.12),
                        in: RoundedRectangle(cornerRadius: 14))
            .contentShape(Rectangle())
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spoken ?? title)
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
            Pawn(size: 58)
            Label("Record a game", systemImage: "plus")
                .labelStyle(.titleAndIcon)
                .font(.footnote.weight(.bold))
                .lineLimit(1)
                .minimumScaleFactor(0.7)
                .foregroundStyle(mode == .fullColor ? Color.page : Color.cream)
                .padding(.vertical, 8)
                .padding(.horizontal, 6)
                .frame(maxWidth: .infinity)
                .background(Color.gold.opacity(mode == .fullColor ? 1 : 0.25), in: Capsule())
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
                            .foregroundStyle(Color.gold).widgetAccentable().fixedSize()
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
        .clipShape(RoundedRectangle(cornerRadius: 5))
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
