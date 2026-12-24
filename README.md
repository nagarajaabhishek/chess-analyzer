# ChessNow

**Free chess analysis that stays on your device.** Review your games with Stockfish, record the ones you play at the club, and keep them all on your own phone or computer. No account, no cloud, no paywall.

- **Free, local analysis:** Stockfish 19 runs on your device, so your games aren't uploaded to be analysed.
- **Free, local storage:** games you record are saved only on your device. Export them as PGN whenever you like.
- **Record now, analyse later:** enter a club game with the engine off, then turn analysis on when you're ready.
- **Try your own ideas:** play any variation and see its score, its rating and how it compares with the move in the game.
- **Bring your games:** load them by Chess.com username, or paste or upload a PGN.

## Where it runs

| Platform | Status |
|----------|--------|
| Web | Run it locally with the steps below |
| iPhone | [chessnow-ios](https://github.com/nagarajaabhishek/chessnow-ios): build it with Xcode. Not on the App Store yet |
| Android | [chessnow-android](https://github.com/nagarajaabhishek/chessnow-android): app in development |

## What does use the internet

Analysis and saved games stay on your device. Loading games by username contacts Chess.com, and the pages load fonts and some images from other websites. The optional voice chess service, including its phone sign-in, uses a server.

---

## Get started

Full setup and checklists:

**→ [`client/README.md`](client/README.md)**

Fastest web run (no Python backend):

```bash
cd client
npm install                 # installs deps + copies Stockfish 19 lite-single → static/js
cd static
python3 -m http.server 5173
```

Open http://localhost:5173 — enter a Chess.com username, analyse with WebAssembly Stockfish 19.

---

## Repo map

ChessNow Analyzer (`client/`) is the active focus. ChessNow Voice (`server/`), chess by phone call, is secondary for now.

The product name is always **ChessNow**. The iOS bundle ID, `com.abhisheknagaraja.chesslens`, is permanent and must never change.

```text
client/          Analyzer UI and Stockfish WASM, also shown by the apps
server/          Voice bot + optional API (not needed for Analyzer daily work); tests: server/tests/README.md
projects/        Product specs / OpenSpec notes
```

Architecture notes for contributors: [`CLAUDE.md`](CLAUDE.md).

---

## Voice (later)

When Analyzer is in good shape, develop Voice from `server/`:

```bash
cd server
pip install -r requirements.txt
python3 app.py   # port 5174; loads env from server/.env
```

**Signing in without Twilio:** put `ALLOW_MOCK_AUTH=true` in `server/.env`. The code is then printed in the server console, and `123456` also works. It is off unless you set it, and ignored when `ENV` or `FLASK_ENV` is `production` or when Twilio is fully configured. Never set it on a public server: it lets anyone sign in as any phone number.

**Testing calls without Twilio:** without `TWILIO_AUTH_TOKEN`, the voice routes refuse every request. To send them your own test requests, put `ALLOW_UNSIGNED_TWILIO=true` in `server/.env`. It is ignored when `ENV` or `FLASK_ENV` is `production` or when `TWILIO_AUTH_TOKEN` is set. Never set it on a public server: it lets anyone fake calls and moves.

Requires Twilio (and related) secrets — never commit `.env`. Prefer keeping Voice deploys and secrets off any Analyzer static / App Store pipeline.

---

## License

Copyright (C) 2026 Abhishek Nagaraja. ChessNow is free software under the [GNU General Public License v3.0](LICENSE): you can use, study, change and share it, and versions you distribute must stay under the same license.

It includes [Stockfish.js](https://github.com/nmrugg/stockfish.js), based on [Stockfish](https://github.com/official-stockfish/Stockfish), also under GPLv3. Other bundled libraries keep their own licenses.
