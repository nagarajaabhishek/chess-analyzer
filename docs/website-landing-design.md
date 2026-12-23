# Landing page: what it says and why

Written 2026-12-23. Covers the landing sections of `#view-home` in `client/static/index.html`.

**Problem.** The page sells only the phone hotline. The product people can use today is the analyzer and club game recording.

**Visitor.** A club player on a laptop or tablet who wants their over-the-board games written down and reviewed. Phones never see this page; they get the `.mobile-home` screen.

## Page order

| # | Section | Says | Buttons |
|---|---|---|---|
| 1 | Hero | Record your club games. Review them when you're ready. | Record a game (`#record`), Analyze a game (`#analysis`) |
| 2 | Facts strip | No account, games stay on this device, Stockfish 19 runs in the browser | |
| 3 | Club games | Engine off while recording, saved after every move, analysis switched on per game | Record a game, My games (`#my-games`) |
| 4 | Variations | Try a move: score, rating emoji, comparison with the game | Analyze a game |
| 5 | Import and export | Chess.com username, PGN paste or upload, PGN and FEN out | |
| 6 | Analyzer forms | Existing `#section-analysis`, not changed | |
| 7 | Play by phone | The hotline, number unchanged | Existing call link and web lobby |
| 8 | Live phone games | Existing feed, not changed | |

## Rules for the copy

- Say only what was tried in the app or read in the code.
- Say plainly that recorded games live in this browser only, and that clearing site data deletes them.
- No App Store badge, user counts, ratings, testimonials or license.
- Voice claims get shorter, never bigger. Friend games, jokes and "adjusts to your rating" are left out because the voice audit found problems with them.

## Technical notes

- The section classes (`.home-hero`, `.home-features`, `.trust-strip`, `.home-use-cases`, `.home-live-games`) stay, because the phone rule in `style.css` hides the landing page by those names. A new landing section must use one of them.
- Element ids that `app.js` looks up (`btn-dial-phone`, `phone-number-display`, `btn-home-play`, `sample-call` and so on) stay.
- Screenshots are real app screens with made-up players, in `client/static/images/`. They load lazily, so phones don't download them.
