/* ═══════════════════════════════════════════════════════
   ChessNow — iPhone home screen widgets
   Tells the native widgets which games are saved and which Chess.com game was
   reviewed last, and opens the right screen when a widget is tapped.
   Everything stays on the device. Does nothing outside the iPhone app.
   Loaded after app.js.
═══════════════════════════════════════════════════════ */

"use strict";

window.Widgets = (() => {
  const plugin = window.Capacitor?.isNativePlatform?.() ? window.Capacitor.Plugins?.ChessNowWidgets : null;
  if (!plugin) return null;

  // { review: { game, username, analysisMode, summary }, latest }
  // Raise the number when `summary` or WidgetData.swift changes; it is then rebuilt from the last review
  const KEY = "chessnow_widgets_1";
  const SHOWN_GAMES = 3;
  const SHOWN_MARKS = ["brilliant", "great", "inaccuracy", "mistake", "miss", "blunder"];

  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (_) { /* start afresh */ }

  function remember() {
    try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch (_) { /* out of space */ }
  }

  // ── What the widgets show ───────────────────────────
  const games = new Map(); // id → row, for every readable saved game
  let gamesReady = false;  // until every file is read, the widget keeps what it had

  function readGame(id, text) {
    const g = ClubGames.fromPgn(id, text, { check: false });
    if (g.damaged) games.delete(id);
    else games.set(id, { id, white: g.white, black: g.black, result: g.result, date: g.date });
  }

  const isReviewed = url =>
    Object.keys(localStorage).some(k => k.startsWith(`${ReviewMath.REVIEW_CACHE_PREFIX}${url}_`));

  /** The newest finished game from the last loaded list, if it still needs a review. */
  function newerGame() {
    const { latest, review } = saved;
    if (!latest || isReviewed(latest.url)) return null;
    if (review && (review.username !== latest.username || !(latest.endTime > (review.game.end_time || 0)))) return null;
    return { opponent: latest.opponent };
  }

  let pushTimer = null;

  /** Several changes in a row (an import, quick moves) reach the widgets as one. */
  function push() {
    clearTimeout(pushTimer);
    pushTimer = setTimeout(pushNow, 200);
  }

  function pushNow() {
    clearTimeout(pushTimer);
    pushTimer = null;
    if (!gamesReady) return;
    // Same order as My games
    const newest = [...games.values()].sort((a, b) => b.date.localeCompare(a.date) || b.id.localeCompare(a.id));
    const data = {
      games: newest.slice(0, SHOWN_GAMES),
      total: newest.length,
      review: saved.review?.summary || null,
      newer: newerGame(),
    };
    plugin.update({ data: JSON.stringify(data) }).catch(err => console.warn("Updating the widgets failed", err));
  }

  /** Catch up with the saved files: at start, and after changes made in the Files app. */
  async function syncGames() {
    try {
      const ids = await ClubGames.store.ids();
      [...games.keys()].filter(id => !ids.includes(id)).forEach(id => games.delete(id));
      for (const id of ids) {
        if (games.has(id)) continue;
        const text = await ClubGames.store.read(id).catch(() => null);
        if (text && !games.has(id)) readGame(id, text); // it may have been saved again meanwhile
      }
      gamesReady = true;
      push();
    } catch (err) {
      console.warn("Reading saved games for the widgets failed", err);
    }
  }

  // ── Called by the app ───────────────────────────────
  function gameSaved(id, text) {
    readGame(id, text);
    push();
  }

  function gameRemoved(id) {
    games.delete(id);
    push();
  }

  const isChessCom = game => !game.club_id && /^https:\/\/www\.chess\.com\//.test(game.url || "");

  function reviewed(game, username, analysisMode, result) {
    if (!isChessCom(game) || !result.moves?.length) return;
    const old = saved.review;
    if (old && old.game.url === game.url && old.analysisMode === analysisMode && old.username === username &&
        old.summary.whiteAccuracy === (result.white_accuracy ?? null) && old.summary.blackAccuracy === (result.black_accuracy ?? null)) return;
    const chess = new Chess();
    if (!chess.load_pgn(game.pgn)) return;
    const playedBlack = game.player_color === "Black";
    const counts = (playedBlack ? result.black_counts : result.white_counts) || {};
    saved.review = {
      game, username, analysisMode,
      summary: {
        white: game.white || "White",
        black: game.black || "Black",
        whiteAccuracy: result.white_accuracy ?? null,
        blackAccuracy: result.black_accuracy ?? null,
        outcome: ["Win", "Loss", "Draw"].includes(game.result) ? game.result : "",
        playedBlack,
        endTime: game.end_time || null,
        fen: chess.fen(),
        marks: SHOWN_MARKS.filter(c => counts[c]).map(c => ({
          emoji: CLS[c].emoji, symbol: CLS[c].badge, label: CLS[c].label, count: counts[c],
        })),
      },
    };
    remember();
    push();
  }

  function gamesLoaded(username, list) {
    const g = list.find(isChessCom);
    if (!g) return;
    saved.latest = { username, url: g.url, opponent: g.opponent, endTime: g.end_time || 0 };
    remember();
    push();
  }

  // ── Widget taps ─────────────────────────────────────
  function closeSheets() {
    closeNavDrawer();
    if (!$("promotion-picker").classList.contains("hidden")) closePromotionPicker(null);
    document.querySelectorAll(".sheet-backdrop").forEach(el => el.classList.add("hidden"));
  }

  const go = (hash, show) => { // show again even if that is already the address
    if (window.location.hash === `#${hash}`) show();
    else window.location.hash = hash;
  };
  const goHandled = hash => go(hash, handleHashRouting);

  // A cancelled review keeps the engine for a moment, but it won't finish
  const stillAnalysing = () => analysisInProgress && !analysisAbort.cancelled;

  /** Only one search can use the engine, so stop a running review first. */
  async function stopAnalysis() {
    if (!analysisInProgress) return;
    window.location.hash = "home";
    cancelRunningAnalysis();
    for (let i = 0; analysisInProgress && i < 100; i++) await new Promise(r => setTimeout(r, 50));
  }

  async function openReview() {
    const last = saved.review;
    if (!last) return void goHandled("analysis");
    if (state.currentGame && getReviewGameId() === getReviewGameId(last.game) && (state.result || stillAnalysing())) {
      return void goHandled("review");
    }
    await stopAnalysis();
    if (last.username) state.username = last.username;
    if (last.analysisMode) state.analysisMode = last.analysisMode;
    startAnalysis(last.game); // instant from the review cache
  }

  const FETCH_LIMIT_MS = 20000;
  let taps = 0; // a newer tap replaces one that is still loading

  /** Said under the username box, where a failed load is shown too. */
  function showLoading(text) {
    let el = $("widget-loading");
    if (!el) {
      el = document.createElement("p");
      el.id = "widget-loading";
      el.className = "club-note";
      el.setAttribute("role", "status");
      $("home-error").before(el);
    }
    el.textContent = text;
  }

  /** The depth this game was already reviewed at, preferring the chosen one. */
  function reviewedMode(url) {
    return [state.analysisMode, "normal", "deep", "quick"].find(mode =>
      localStorage.getItem(`${ReviewMath.REVIEW_CACHE_PREFIX}${url}_${mode}`));
  }

  /** Newest finished Chess.com game: its saved review, or a new one. */
  async function openLatest(tap) {
    goHandled("analysis");
    showHomeError("");
    const username = (localStorage.getItem(LAST_USERNAME_KEY) || "").trim();
    if (!username) return void showLoading("Enter your Chess.com username, then load your games.");
    $("username-input").value = username;
    showLoading(`Getting the latest finished game for ${username}…`);

    let list;
    let timer;
    try {
      // Finished games only; games in progress must never be analysed
      list = await Promise.race([
        fetchGamesDirect(username),
        new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("timed out")), FETCH_LIMIT_MS); }),
      ]);
    } catch (err) {
      console.warn("Loading the latest Chess.com game failed", err);
      if (tap !== taps) return;
      showLoading("");
      showHomeError(/found/i.test(err.message)
        ? `${err.message}: ${username}`
        : "Couldn't reach Chess.com. Check your internet connection and try again.");
      return;
    } finally {
      clearTimeout(timer);
    }
    if (tap !== taps) return;
    showLoading("");
    if (window.location.hash !== "#analysis") return; // moved on while it loaded

    // The list is ready behind the review's Back button
    if (state.username !== username) state.ongoingGames = [];
    state.username = username;
    state.games = list;
    state.gamesFetchedAt = Date.now();
    gamesLoaded(username, list);
    renderGames(list, username);

    const game = list[0];
    state.analysisMode = reviewedMode(game.url) || state.analysisMode;
    startAnalysis(game);
  }

  async function openGame(id) {
    if (state.currentGame?.club_id === id && stillAnalysing()) return void goHandled("review");
    if (!(await ClubGames.store.ids()).includes(id)) return void goHandled("my-games"); // deleted meanwhile
    await stopAnalysis();
    await ClubGames.open(id);
    if (window.location.hash === "#record") ClubGames.showRecord();
  }

  async function openRoute({ route, id }) {
    const tap = ++taps;
    try {
      closeSheets();
      if ($("widget-loading")) showLoading("");
      if (route === "latest") {
        if (stillAnalysing() && saved.latest && state.currentGame?.url === saved.latest.url) {
          return void goHandled("review"); // already on it
        }
        await stopAnalysis();
        if (tap === taps) await openLatest(tap);
      } else if (route === "game") await openGame(id);
      else if (route === "review") await openReview();
      else {
        await stopAnalysis();
        if (route === "record") ClubGames.newGame();
        else if (route === "games") goHandled("my-games");
        else if (route === "analysis") goHandled("analysis");
      }
    } catch (err) {
      console.error("Opening from a widget failed", err);
      goHandled("my-games");
    }
  }

  // ── Start ───────────────────────────────────────────
  // A review finished before the widgets existed counts too
  if (!saved.review) {
    const last = readLastReview();
    try {
      const cached = last && JSON.parse(localStorage.getItem(
        `${ReviewMath.REVIEW_CACHE_PREFIX}${getReviewGameId(last.game)}_${last.analysisMode || "normal"}`));
      if (cached) reviewed(last.game, last.username, last.analysisMode, cached);
    } catch (_) { /* no usable review yet */ }
  }
  plugin.addListener("open", openRoute);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) syncGames();
    else if (pushTimer) pushNow(); // the home screen is about to show
  });
  setTimeout(syncGames, 500); // let the first screen draw

  // A widget problem must never look like a failed save or review
  const safely = fn => (...args) => {
    try { fn(...args); } catch (err) { console.warn("Updating the widgets failed", err); }
  };
  return {
    gameSaved: safely(gameSaved), gameRemoved: safely(gameRemoved),
    reviewed: safely(reviewed), gamesLoaded: safely(gamesLoaded),
  };
})();
