# Landing page: what it says and why

Written 2026-12-23. Covers the landing sections of `#view-home` in `client/static/index.html`.

**Two main products.** The project owner set this on 2026-12-23: free analysis that runs on the player's own device, and chess played by voice. Both lead the page, and voice is labelled as in development. Club game recording supports the first.

**Problem.** The old page sold only the phone line.

**Visitor.** Anyone on a laptop or tablet who wants their games reviewed, or wants to play without a screen. Phones never see this page; they get the `.mobile-home` screen.

## Page order

| # | Section | Says | Buttons |
|---|---|---|---|
| 1 | Hero | Local, private and free chess analysis. Open source. Voice in development | Analyze locally, Play by voice; text links to Record a game and My games |
| 2 | Your games and analysis stay on your device | Free local analysis, free local storage, iPhone and Android, then what stays and what uses the internet | |
| 3 | Local analysis | Summary and variation screenshots, what each rating means, four steps from import to export | Analyze a game |
| 4 | Voice | In development. An example exchange in the server's own wording. Phone number unchanged | Existing call link and web lobby |
| 5 | Club games | Engine off while recording, saved after every move | Record a game, My games |
| 6 | How ChessNow compares | Three-row table against Chess.com and Chessigma, date checked | See the full comparison (`/pages/compare.html`) |
| 7 | Analyzer forms | Existing `#section-analysis`, not changed | |
| 8 | Use it on any device | Browser on phones and computers, no store version, source on GitHub | Start in this browser, View on GitHub |
| 9 | Common questions | Four short answers | All questions |
| 10 | Live phone games | Existing feed, not changed | |

The menu has no FAQ link; the footer and the questions section link to it. The Play Lobby carries an "Under construction" banner at every width.

## Rules for the copy

- Comparisons: use only facts from the other product's own pages, show the date and sources, and say what they do better. Free, unlimited, on-device review is not unique to ChessNow; Chessigma offers it too. Update the home table and `pages/compare.html` together.
- Main message: local, private and free. Tie it to analysis and saved games. Never write that nothing leaves the device: Chess.com import, voice, fonts and images do use the internet.
- Say only what was tried in the app or read in the code.
- Say plainly that recorded games live in this browser only, and that clearing site data deletes them.
- No App Store badge, user counts, ratings or testimonials.
- Voice is a main product, but claim only what already works. Say "open source" and "locally" wherever the analysis is introduced. The app is not in the App Store or Google Play and may never be, so never write "coming soon". Friend games, jokes and "adjusts to your rating" are left out because the voice audit found problems with them.

## Technical notes

- The section classes (`.home-hero`, `.home-features`, `.trust-strip`, `.home-use-cases`, `.home-live-games`) stay, because the phone rule in `style.css` hides the landing page by those names. A new landing section must use one of them.
- Element ids that `app.js` looks up (`btn-dial-phone`, `phone-number-display`, `btn-home-play` and so on) stay.
- Screenshots are real app screens with made-up players, in `client/static/images/`. They load lazily, so phones don't download them.
