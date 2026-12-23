# Analysis board: what to add

Compared on 2026-12-23 with the Lichess and Chess.com analysis boards, signed out, in a desktop window (1024×768) and a phone-size window (375×812). Their native phone apps were not checked.

## 1. Club games: record without the engine (built 2026-12-23)

The need: write down games at the chess club on a phone, save them with names, and see engine analysis only when asked for.

- **New game:** enter White, Black, event and date, then play the moves for both sides on an empty board. Undo the last move. Set the result at the end.
- **Engine off by default:** no score bar, engine lines, arrows, emojis or coach while recording. Stockfish does not run at all.
- **Autosave after every move,** so a locked phone or closed app loses nothing.
- **My games:** one flat list with names, date and result, searchable by name, opened from the mobile home screen. No chapters or folders to dig through.
- **"Turn on analysis"** on a saved game opens the normal review. The choice is remembered per game.
- **Export or share the PGN,** so a game is never locked to one device.

**Existing iPhone apps** (from App Store listings, none tried): [ChessDrop](https://apps.apple.com/us/app/chessdrop/id1039389817) records and analyzes games, with the engine as a paid upgrade and cloud storage. [Chess Score Pad](https://apps.apple.com/us/app/id518018730) is a plain scoresheet with autosave and PGN sharing, and no analysis. [Chess Journal](https://apps.apple.com/dk/app/chess-journal/id6738790402) logs games and mentions iCloud syncing.

**Storage:** each game is one PGN file on the device, with no account or cloud. On iPhone the files are also in the Files app under On My iPhone, ChessNow, games. In a browser they are kept in that browser's storage. Deleting the app, or clearing the browser's site data, deletes them, so "Export all games" is the backup.

**Not built:** syncing between devices, and optional Google Drive backup.

Most clubs and tournaments restrict phones during play, so this suits friendly games, or entering a game from a paper scoresheet afterwards.

## 2. Missing features

"Seen" means it was visible on that site during this comparison.

| Priority | Feature | Lichess | Chess.com | ChessNow today |
|---|---|---|---|---|
| High | Export PGN: copy and download, with variations | PGN box | Share dialog: copy, download, options for comments and clock times | **Added** |
| High | Copy the current position (FEN) | Seen | Seen | **Added** |
| High | Start from an empty board | Seen | Seen ("New Analysis") | **Added** for recorded games |
| High | Turn the engine off and on | Seen | Seen | **Added** for recorded games; always on for Chess.com games |
| High | Set up a position, or paste a FEN | Board editor, FEN box | "Set Up Position", FEN paste | Missing |
| High | Delete a variation, or promote it to the main line | Not checked | Not checked | Missing |
| Medium | Opening explorer | Masters, Lichess, player and broadcast databases | "Explore" tab | Missing. The "Book" label is a guess from the move number |
| Medium | Engine settings: time, number of lines | Settings button | 3 sec to unlimited, 1 to 5 lines | Fixed: 3 lines, up to 0.4 sec for tried moves |
| Medium | Show engine depth | Seen | Seen | Missing |
| Medium | Play on from this position against the computer | Seen | Seen | Missing |
| Medium | Piece picker for promotion | Not checked | Not checked | **Added** |
| Medium | Save and organise games | Studies | Saved Analysis, Game Collections | **Added** for recorded games ("My games") |
| Medium | Edit game details (names, event, result) | Not checked | Seen | **Added** for recorded games |
| Low | Notes on moves | Not checked | Comment option in PGN export | Missing |
| Low | Show threats | Seen (target icon) | Setting | Missing |
| Low | Board and piece themes | Not checked | Board settings tab | One board, one piece set |
| Low | Automatic replay | Fast and slow | Not seen | Missing |
| Low | Share the position as an image | Not seen | "Image" tab in Share | Missing |
| Low | Endgame tablebase | Seen in the explorer button's name | Not seen | Missing |
| Low | Chess variants | Chess960 and seven more | Not checked | Missing |

Not verified: Lichess's export options on finished games. Its game page showed a bot check, so it was left alone.

ChessNow already has: move ratings with emojis, accuracy per player, a win-probability chart, coach text, "Next mistake", and a comparison between your move and the one played in the game.

## 3. Layout sizes

CSS pixels. ChessNow's phone figures are from after this session's redesign.

| | Lichess | Chess.com | ChessNow |
|---|---|---|---|
| **Phone: board width** (375 screen) | 372 | 345 | 351 |
| Phone: score bar width | none, score in a tab | 30 slot | 22 |
| Phone: step buttons | 67×40 and 111×40 | 84×48 | 49×48 |
| Phone: where the step buttons are | under the board | docked at the bottom | docked at the bottom |
| Phone: engine lines | one 32-high row | three 24-high rows | three 28-high rows |
| **Desktop: board** | 584 | 568 | fills the available space |
| Desktop: side panel | 381 × 584 | 300 × 736 | 380 to 480 wide |
| Desktop: move row height | not measured | 30 | not measured |
