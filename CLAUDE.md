# Chess Analyzer — Decoupled Architecture

> **Official product name: ChessNow.** All user-facing copy (web, voice prompts, SMS, App Store) says **ChessNow**. "ChessLens" and "Voice Chessbot" are retired codenames — do not reintroduce them. Exception: the iOS bundle ID `com.abhisheknagaraja.chesslens` is permanent and must never change.

Decoupled codebase containing:
1. **`client/`**: The client-side, local-first web/mobile chess analyzer (**ChessNow Analyzer**), also shown by the iPhone and Android apps.
2. **`server/`**: The cloud-dependent telephony/voice bot platform (**ChessNow Voice**).

---

## 📂 Codebase Structure

### 💻 Frontend Client (`client/`)
* **Stack**: Vanilla HTML/JS, framework-free (no npm build steps).
* **Assets**: [client/static/index.html](file:///Users/abhisheknagaraja/Documents/chess-analyzer/client/static/index.html), [client/static/app.js](file:///Users/abhisheknagaraja/Documents/chess-analyzer/client/static/app.js), [client/static/style.css](file:///Users/abhisheknagaraja/Documents/chess-analyzer/client/static/style.css).
* **Stockfish**: Client-side Stockfish WASM worker lives in `client/static/js/`.
* **Apps**: The iPhone and Android apps are in [chessnow-ios](https://github.com/nagarajaabhishek/chessnow-ios) and [chessnow-android](https://github.com/nagarajaabhishek/chessnow-android). They show `client/static`; a change here reaches them through a pull request there.

### 📞 Telephony Server (`server/`)
* **Stack**: Python Flask API server + SQL database.
* **Core files**: [server/app.py](file:///Users/abhisheknagaraja/Documents/chess-analyzer/server/app.py) (telephony voice webhooks, WebSockets, REST APIs), [server/models.py](file:///Users/abhisheknagaraja/Documents/chess-analyzer/server/models.py) (SQLAlchemy schemas).
* **Database**: Local SQLite database resides in `server/instance/database.db` during development.
* **Stockfish**: Uses a compiled native Stockfish binary on the host server for phone game engines.

---

## 🚀 Running & Developing Locally

### Start the Python API Server
Run the Flask server from within the `server/` directory:
```bash
cd server
pip install -r requirements.txt
python3 app.py
```
* **Port**: Runs on port **5174**.
* **Development Static Route**: The Flask server serves the website from `../client/static`, locally and on chessnow.app.
* **Environment variables**: Loaded from `server/.env`. Never commit this file.

---

## 🎨 Design Conventions
* **Framework-free**: The frontend UI is intentionally vanilla JS; do not introduce complex build tooling for layout tweaks.
* **CORS Middleware**: Any new REST API route on the server must support CORS preflight and allowed origins to communicate with separate frontend client hosts in production.
* **Mobile / WASM**: Test layout changes on mobile viewports as WebAssembly worker initializations have strict path rules on iOS.

---

## 🐘 Elephant-Goldfish Model (EGM)

Spec-first design for non-trivial changes (especially ChessNow Voice). Full guide: [docs/egm.md](docs/egm.md).

```text
EGM artifact directory: .dev/docs
EGM_ROOT: ~/.cursor/plugins/local/egm
```

* Scratch: `.dev/docs/` · Approved: `docs/designs/`
* Reinstall Cursor package: `./scripts/setup-egm.sh`
* Skills: `egm-brainstorm` → `egm-draft` → `egm-review` → human approve → implement
* Goldfish reviews require fresh Task subagents; do not simulate reviewers in-parent
