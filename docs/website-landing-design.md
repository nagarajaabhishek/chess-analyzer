# Landing page: what it says and why

Written 2026-12-23. Covers the landing sections of `#view-home` in `client/static/index.html`.

**Two main products.** The project owner set this on 2026-12-23: free analysis that runs on the player's own device, and chess played by voice. Both lead the page, and voice is labelled as in development. Club game recording supports the first.

**Problem.** The old page sold only the phone line.

**Visitor.** Anyone on a laptop or tablet who wants their games reviewed, or wants to play without a screen. Phones never see this page; they get the `.mobile-home` screen.

## Page order

| # | Section | Says | Buttons |
|---|---|---|---|
| 1 | Hero | Analyze your games for free. Play chess by voice. | Analyze a game, Play by voice; text links to Record a game and My games |
| 2 | Facts strip | Free with no account, analysis on your device, voice in development | |
| 3 | Analysis | Ratings, accuracy, trying other moves | Analyze a game |
| 4 | Voice | Say your moves, ask about the board, eyes free. Phone number unchanged | Existing call link and web lobby |
| 5 | Club games | Engine off while recording, saved after every move | Record a game, My games |
| 6 | Import and export | Chess.com username, PGN in and out, FEN | |
| 7 | Analyzer forms | Existing `#section-analysis`, not changed | |
| 8 | Live phone games | Existing feed, not changed | |

## Rules for the copy

- Say only what was tried in the app or read in the code.
- Say plainly that recorded games live in this browser only, and that clearing site data deletes them.
- No App Store badge, user counts, ratings, testimonials or license.
- Voice is a main product, but claim only what already works. Friend games, jokes and "adjusts to your rating" are left out because the voice audit found problems with them.

## Technical notes

- The section classes (`.home-hero`, `.home-features`, `.trust-strip`, `.home-use-cases`, `.home-live-games`) stay, because the phone rule in `style.css` hides the landing page by those names. A new landing section must use one of them.
- Element ids that `app.js` looks up (`btn-dial-phone`, `phone-number-display`, `btn-home-play` and so on) stay.
- Screenshots are real app screens with made-up players, in `client/static/images/`. They load lazily, so phones don't download them.
