/* ═══════════════════════════════════════════════════════
   ChessNow — Phone home page
   The last review, the ratings and the recent games of the saved Chess.com player,
   read straight from Chess.com's public data. The page opens with what was saved
   last time and then updates. Loaded after app.js; larger screens keep the landing
   page and never ask Chess.com for anything here.
═══════════════════════════════════════════════════════ */

"use strict";

window.HomePage = (() => {
  const KEY = "chessnow_home";
  const FRESH_MS = 2 * 60 * 1000; // coming back to Home sooner than this doesn't ask again
  const SHOWN = 10;
  const TIME = { daily: ["☀️", "Daily"], rapid: ["⏱️", "Rapid"], blitz: ["⚡", "Blitz"], bullet: ["🚀", "Bullet"] };
  const RESULT = { Win: ["＋", "Won"], Loss: ["－", "Lost"], Draw: ["＝", "Draw"] };

  let data = null;    // { username, ratings, ongoing, games, at }; ongoing is for the Games page
  let loading = "";   // the username being loaded
  let problem = "";

  const phone = () => window.innerWidth <= 900;
  const player = () => (localStorage.getItem(LAST_USERNAME_KEY) || "").trim();
  const same = (a, b) => !!a && !!b && a.toLowerCase() === b.toLowerCase();

  function saved() {
    try {
      const stored = JSON.parse(localStorage.getItem(KEY) || "null");
      return Array.isArray(stored?.games) && Array.isArray(stored.ongoing) && Array.isArray(stored.ratings) ? stored : null;
    } catch (_) {
      return null;
    }
  }

  async function fetchRatings(username) {
    try {
      const res = await chessComFetchWithRetry(`https://api.chess.com/pub/player/${encodeURIComponent(username.toLowerCase())}/stats`);
      if (!res.ok) return [];
      const stats = await res.json();
      const list = Object.entries(TIME).map(([kind, [icon, name]]) => [icon, name, stats[`chess_${kind}`]?.last?.rating]);
      list.push(["🧩", "Puzzles, best", stats.tactics?.highest?.rating]);
      return list.filter(([, , rating]) => Number.isFinite(rating));
    } catch (err) {
      console.warn("Could not load ratings:", err);
      return [];
    }
  }

  async function load(username) {
    if (same(loading, username)) return;
    loading = username;
    problem = "";
    render();
    try {
      const [games, ongoing, ratings] = await Promise.all(
        [fetchGamesDirect(username), fetchOngoingGames(username), fetchRatings(username)]);
      if (loading !== username) return; // another player was chosen meanwhile
      data = { username, ratings, ongoing, games, at: Date.now() };
      try {
        localStorage.setItem(KEY, JSON.stringify(data));
      } catch (_) { /* out of space: it loads again next time */ }
      window.Widgets?.gamesLoaded(username, games);
    } catch (err) {
      if (loading !== username) return;
      console.warn("Loading the home page failed", err);
      problem = err.message || "Couldn't reach Chess.com.";
    }
    loading = "";
    render();
  }

  /** The full list on the Games page comes from the same data. */
  function shareWithGamesPage() {
    if (same(state.username, data.username) && state.gamesFetchedAt >= data.at) return;
    state.username = data.username;
    state.games = data.games;
    state.ongoingGames = data.ongoing;
    state.gamesFetchedAt = data.at;
    renderGames(data.games, data.username);
  }

  function openAll() {
    shareWithGamesPage();
    goToRoute("games");
  }

  function review(index) {
    const game = data.games[index];
    if (!game) return;
    shareWithGamesPage();
    state.analysisMode = reviewedMode(game.url) || state.analysisMode;
    startAnalysis(game);
  }

  const ratingHtml = ([icon, name, rating]) =>
    `<div class="home-rating"><span aria-hidden="true">${icon}</span><strong>${rating}</strong><small>${name}</small></div>`;

  function gameHtml(g, i) {
    const [mark, word] = RESULT[g.result] || ["", ""];
    const accuracy = typeof g.player_accuracy === "number" ? `${g.player_accuracy.toFixed(1)}%` : "";
    const done = !!reviewedMode(g.url);
    const details = [word, g.moves ? `${g.moves} moves` : "", g.date, accuracy].filter(Boolean).join(" · ");
    return `
    <button type="button" class="home-game" data-game="${i}">
      <span class="home-game-kind" aria-hidden="true">${(TIME[g.time_class] || ["♟"])[0]}</span>
      <span class="home-game-text">
        <span class="home-game-who"><strong>${escapeHtml(g.opponent)}</strong> (${escapeHtml(g.opponent_rating)})</span>
        <small>${escapeHtml(details)}</small>
      </span>
      <span class="home-game-result is-${escapeHtml(g.result)}" aria-hidden="true">${mark}</span>
      <span class="home-game-review${done ? " is-done" : ""}">${done ? "✓" : "★"}<span class="sr-only">${done ? "Open review" : "Review"}</span></span>
    </button>`;
  }

  function section(id, items, html) {
    $(id).classList.toggle("hidden", !items.length);
    $(id).querySelector("[data-items]").innerHTML = items.map(html).join("");
  }

  function render() {
    const username = player();
    const shown = data && same(data.username, username) ? data : null;
    $("view-home").classList.toggle("has-player", !!username);
    $("home-player").textContent = username;
    $("home-player").classList.toggle("hidden", !username);
    section("home-ratings", shown?.ratings || [], ratingHtml);
    section("home-history", (shown?.games || []).slice(0, SHOWN), gameHtml);
    const note = problem ? `${problem}${shown ? " These are the games from last time." : ""}`
      : loading && !shown ? `Loading games for ${username}…` : "";
    $("home-note").textContent = note;
    $("home-note").classList.toggle("hidden", !note);
    $("home-retry").classList.toggle("hidden", !problem);
  }

  /** Called on every change of page. */
  function show() {
    const analyze = ["#analysis", "#section-analysis"].includes(window.location.hash);
    $("view-home").classList.toggle("is-analyze", analyze);
    const username = player();
    data ||= saved();
    render();
    const home = ["", "#home"].includes(window.location.hash);
    if (!phone() || !home || !username) return;
    if (!same(data?.username, username) || Date.now() - data.at > FRESH_MS) load(username);
  }

  function init() {
    $("home-all-games").addEventListener("click", openAll);
    $("home-retry").addEventListener("click", () => load(player()));
    $("home-history").addEventListener("click", e => {
      const row = e.target.closest("[data-game]");
      if (row) review(Number(row.dataset.game));
    });
    show();
  }

  return { init, show };
})();

HomePage.init();
