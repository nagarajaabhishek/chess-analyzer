# ChessNow

**Primary focus right now: ChessNow Analyzer** (`client/`) — local-first game analysis with Stockfish in the browser / iOS app.

Voice telephony (`server/`) stays in this monorepo but is **secondary** until Analyzer is a solid, shippable product.

| Product | Path | Status |
|---------|------|--------|
| **ChessNow Analyzer** | [`client/`](client/) | **Active focus** — web + Capacitor iOS |
| ChessNow Voice | [`server/`](server/) | Frozen / later — Twilio phone chess |

The product name is always **ChessNow**. The iOS bundle ID, `com.abhisheknagaraja.chesslens`, is permanent and must never change.

---

## Analyzer — start here

Full setup, checklists, and iOS notes:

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

```text
client/          Analyzer UI, Stockfish WASM, Capacitor iOS
server/          Voice bot + optional API (not needed for Analyzer daily work)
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
