# ChessNow Analyzer

Local-first chess game analysis. Load Chess.com games, run **Stockfish 19** in the browser, and review accuracy / move classifications — **no account, no paywall, no Voice server required**.

Product name: **ChessNow**. Bundle ID `com.abhisheknagaraja.chesslens` is permanent (do not change).

This folder (`client/`) is the Analyzer product. The phone Voice bot lives in `../server/` and is **out of scope** for day-to-day Analyzer work.

---

## What works without the server

| Feature | Backend needed? |
|---------|-----------------|
| Chess.com game list | No — browser calls Chess.com’s public API (paginated archives + retry) |
| Full-game analysis (Quick / Normal / Deep) | No — Stockfish 19 **lite single-threaded** WASM |
| Win%-based accuracy + Brilliant / Great / Miss | No — `static/js/review-math.js` |
| Live eval / multi-PV on the board | No — same WASM worker |
| iOS Capacitor wrapper | No — ships `static/` as the web assets |
| Android Capacitor wrapper | No — same `static/` assets |
| Phone auth, voice call UI, challenge SMS, saved cloud games | Yes — `../server/` (ignore while building Analyzer) |

If Flask is not running, the app sets `useLocalWasm = true` and stays fully usable for analysis.

---

## Quick start (web)

```bash
cd client
npm install          # also runs copy-engine (Stockfish → static/js)
cd static
python3 -m http.server 5173
```

Open **http://localhost:5173**

### Checklist — first run

- [ ] `static/js/stockfish.js` + `stockfish.wasm` present (~1.8MB wasm = SF19 lite-single)
- [ ] Badge shows **Stockfish 19 ready (Local WebAssembly)**
- [ ] Username prefills from the last lookup stored in this browser (`localStorage`)
- [ ] Enter a Chess.com username → games list appears (more than 2 months of history if needed)
- [ ] Or paste / upload a PGN under Local Game Analyzer
- [ ] Open a game → analysis progress runs in-browser (Cancel works)
- [ ] Review summary opens first; jump chips + eval chart scrub moves
- [ ] Keyboard: ←/→ (or ↓/↑) step moves; Home / End jump ends

---

## Stockfish engine (copy step)

We ship **Stockfish.js 19 lite single-threaded** (no COOP/COEP headers; iOS-friendly).

```bash
cd client
npm install                 # postinstall → copy-engine
npm run copy-engine         # re-copy after cleaning static/js
```

`scripts/copy-engine.sh` copies:

| From `node_modules/stockfish/bin/` | To `static/js/` |
|------------------------------------|-----------------|
| `stockfish-19-lite-single.js` | `stockfish.js` |
| `stockfish-19-lite-single.wasm` | `stockfish.wasm` |

`app.js` loads `Worker("/js/stockfish.js")`. Do **not** wrap the engine in another worker file.

Analysis results are cached under `localStorage` keys prefixed `review_v3_` (bumped when engine/math change).

---

## Review math

`static/js/review-math.js` (loaded before `app.js`):

- Centipawns → win% (Lichess sigmoid)
- Move accuracy from win% drop (Lichess curve)
- Game accuracy = mean of move accuracies
- Labels: Brilliant / Great / Best / Excellent / Good / Inaccuracy / Mistake / Miss / Blunder  
  (Brilliant = best + material sacrifice; Great = only-move MultiPV gap; Miss = failed to punish blunder)

---

## Google Drive backup (optional)

My games can back up recorded games to the player's own Google Drive and restore them on another device. It is hidden until the client IDs are filled in at the top of `static/js/drive-backup.js`. Setup steps, rules and open questions: [docs/designs/google-drive-backup.md](../docs/designs/google-drive-backup.md).

Tests, with Drive faked: `npm test`

---

## Project layout

```text
client/
├── scripts/copy-engine.sh  # npm run copy-engine
├── static/                 # The web app (no bundler)
│   ├── index.html
│   ├── app.js
│   ├── style.css
│   ├── js/
│   │   ├── review-math.js
│   │   ├── stockfish.js    # SF19 lite-single (generated)
│   │   └── stockfish.wasm
│   ├── pieces/
│   └── pages/
├── ios/                    # Capacitor iOS project
├── android/                # Capacitor Android project
├── capacitor.config.json   # webDir = "static"
└── package.json
```

Stack: vanilla HTML/JS/CSS. **Do not add a SPA framework or bundler** unless there is a hard product reason.

---

## Board strategy (current vs later)

| Now | Later |
|-----|--------|
| **chessboard.js** + custom SVG arrows for review / engine lines | **Chessground** when we want first-class shapes, freer exploration, better mobile DnD |
| Keep shipping without a build step | Chessground is GPL (same family as Stockfish) — acceptable once we migrate deliberately |

Do **not** start a Chessground rewrite until Analyzer packaging (web + iOS) is stable.

Deferred on purpose: `chessops`, TypeScript, bundlers.

---

## Analysis modes (WASM)

| Mode   | Per-move time budget |
|--------|----------------------|
| Quick  | ~50 ms               |
| Normal | ~120 ms              |
| Deep   | ~300 ms              |

MultiPV=2 during review enables Great / only-move detection.

---

## iOS (Capacitor)

Always run Capacitor commands **from `client/`**:

```bash
cd client
npm install
npm run copy-engine
npx cap sync ios
npx cap open ios
```

- `webDir` is `static`
- After HTML/JS/CSS or engine copy: `npx cap sync ios` before Xcode build
- Bundle ID must stay `com.abhisheknagaraja.chesslens`

### Home screen widgets (iOS 17+)

Four WidgetKit widgets: **ChessNow buttons** (medium, with Record a game, My games and Analyze latest Chess.com game), **Record a game**, **My games** and **Chess.com analysis**. The app itself still runs on iOS 15.

| File | Job |
|------|-----|
| `static/js/widgets.js` | Sends saved games and the last Chess.com review to the widgets; handles widget taps. Does nothing outside the iPhone app |
| `ios/App/App/BridgeViewController.swift` | Capacitor plugin: stores the data, reloads the widgets, checks incoming links |
| `ios/App/Shared/WidgetData.swift` | Data format and the accepted links (`chessnow://record`, `games`, `game/<id>`, `review`, `latest`, `analysis`) |
| `ios/App/Widgets/` | The widget extension, `com.abhisheknagaraja.chesslens.widgets` |

- Data goes through the App Group `group.com.abhisheknagaraja.chesslens` and stays on the device. Widgets make no network requests. **Analyze latest** opens the app, which then gets the newest finished game from Chess.com.
- When you change the format in `WidgetData.swift`, also raise the number in `KEY` in `widgets.js`.
- Widgets show the last data the app wrote. "Not reviewed yet" is only as fresh as the last time games were loaded in the app.
- First build for a real iPhone: in Xcode, open **Signing & Capabilities** for both the **App** and **ChessNowWidgets** targets, so Xcode can register the App Group and the widget's ID with the team.

---

## Android (Capacitor)

Needs JDK 21 and the Android SDK (platform 36, build-tools 36.0.0). Android Studio includes both. Without it:

```bash
brew install openjdk@21
# Command-line tools: https://developer.android.com/studio#command-line-tools-only
# unzip to ~/Library/Android/sdk/cmdline-tools/latest, then:
export JAVA_HOME=/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home
export ANDROID_HOME=~/Library/Android/sdk
export PATH=$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH
sdkmanager "platform-tools" "emulator" "platforms;android-36" "build-tools;36.0.0" "system-images;android-36;google_apis;arm64-v8a"
avdmanager create avd -n ChessNow_Small -k "system-images;android-36;google_apis;arm64-v8a" -d small_phone
```

Build and run (from `client/`, with the exports above):

```bash
npm install
npx cap sync android          # after every HTML/JS/CSS change
emulator -avd ChessNow_Small &
cd android && ./gradlew installDebug
adb shell am start -n com.abhisheknagaraja.chesslens/.MainActivity
```

**Board drawn in misplaced strips in the emulator?** That is the emulator's graphics driver, not the app (seen with emulator 37.3 on Apple silicon). Turn off GPU rasterization in the emulator's WebView, then restart the app:

```bash
adb shell "echo '_ --disable-gpu-rasterization' > /data/local/tmp/webview-command-line"
```

How Android differs from iPhone:

- **Application ID:** `com.abhisheknagaraja.chesslens`, permanent after the first Play Store upload. The visible name is ChessNow.
- **Saved games** are in the app's private storage (`files/games/*.pgn`), so no storage permission is needed. They are not visible in a file manager, are left out of Google's cloud backup, and are **deleted on uninstall**. Export to keep them.
- **Back button and gesture:** `static/js/android-back.js` closes open sheets, then goes up one screen; only the home screen leaves the app. A new screen or sheet that needs its own Back behaviour goes there.
- **Launcher icon and splash** are the split pawn from `static/logo.svg`, redrawn in `android/app/src/main/res/drawable/ic_launcher_*.xml`. The PNGs in `mipmap-*` are only for Android 7.

---

## Optional: Flask as static + API host

Not required for Analyzer development.

```bash
cd ../server
pip install -r requirements.txt
python3 app.py   # port 5174; may serve ../client/static
```

Server-side analysis uses the same win%-based accuracy bands when native Stockfish is available.

---

## Non-goals (Analyzer phase)

- Twilio webhooks, OTP, call streaming
- Elo, challenges, SMS recap
- Admin metrics / keep-alive cron
- Full SF multi-thread (~94MB) / COOP-COEP static hosting

---

## Deploy sketch (Analyzer only)

- Host `client/static/` on Netlify / Cloudflare Pages / GitHub Pages / S3+CDN
- Serve `stockfish.wasm` as `application/wasm`
- No Python, Docker, or secrets on the Analyzer host
