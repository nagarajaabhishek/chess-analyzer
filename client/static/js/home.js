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
  const FRESH_MS = 30 * 1000; // coming back to Home sooner than this doesn't ask again
  const SHOWN = 10; // then "Show more" opens the rest
  const TIME = { daily: ["☀️", "Daily"], rapid: ["⏱️", "Rapid"], blitz: ["⚡", "Blitz"], bullet: ["🚀", "Bullet"] };
  const RESULT = { Win: ["＋", "Won"], Loss: ["－", "Lost"], Draw: ["＝", "Draw"] };

  let data = null;    // { username, ratings, ongoing, games, at }; ongoing is for the Games page
  let loading = "";   // the username being loaded
  let problem = "";
  let news = "";      // a new game, or that Chess.com may not have published one yet (js/new-games.js)
  let expanded = false;
  let scroll = 0;     // where the list was when a review opened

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

  function save() {
    try {
      localStorage.setItem(KEY, JSON.stringify(data));
    } catch (_) { /* out of space: it loads again next time */ }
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

  async function load(username, tapped = false) {
    if (same(loading, username)) return;
    loading = username;
    problem = "";
    news = "";
    render();
    try {
      const [games, ongoing, ratings] = await Promise.all(
        [fetchGamesDirect(username), fetchOngoingGames(username), fetchRatings(username)]);
      if (loading !== username) return; // another player was chosen meanwhile
      news = window.NewGames?.note(games, same(data?.username, username) ? data.games[0]?.url : null, tapped) || "";
      data = { username, ratings, ongoing, games, at: Date.now() };
      save();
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

  /** A player was just loaded with the form: show those games here, then add the ratings. */
  function gamesLoaded({ username, games, ongoing }) {
    if (!phone()) return;
    if (!same(data?.username, username)) expanded = false;
    data = { username, games, ongoing, ratings: same(data?.username, username) ? data.ratings : [], at: Date.now() };
    loading = problem = news = "";
    save();
    render();
    fetchRatings(username).then(ratings => {
      if (!ratings.length || !same(data.username, username)) return;
      data.ratings = ratings;
      save();
      render();
    });
  }

  /** The statistics or the voice games: the games page without its list. False when there is nothing to show. */
  function showPart(hash) {
    const voice = hash === "#voice-games";
    data ||= saved();
    if (!voice && !same(data?.username, player())) return false;
    if (!voice) shareWithGamesPage();
    showView("view-games");
    document.querySelector(`.games-tab[data-gamestab="${voice ? "voice" : "chesscom"}"]`).click();
    $("games-title").textContent = voice ? "Your voice games" : "Your stats";
    showGamesNote("");
    $("games-sub").textContent = voice ? "" : `${data.username} · last ${data.games.length} games`;
    return true;
  }

  function takeScroll() {
    const y = scroll;
    scroll = 0;
    return y;
  }

  function review(index) {
    const game = data.games[index];
    if (!game) return;
    shareWithGamesPage();
    scroll = window.scrollY;
    state.analysisMode = reviewedMode(game.url) || chosenDepth();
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
    $("home-ratings").classList.toggle("hidden", !shown); // it also leads to the statistics
    section("home-history", (shown?.games || []).slice(0, expanded ? undefined : SHOWN), gameHtml);
    $("home-more").classList.toggle("hidden", expanded || !(shown?.games.length > SHOWN));
    $("home-refresh").disabled = !!loading;
    $("home-refresh").textContent = loading ? "Refreshing…" : "Refresh";
    const note = problem ? `${problem}${shown ? " These are the games from last time." : ""}`
      : loading && !shown ? `Loading games for ${username}…`
      : shown ? news : "";
    $("home-note").textContent = note;
    $("home-note").classList.toggle("hidden", !note);
    $("home-retry").classList.toggle("hidden", !problem);
  }

  /** For the check every minute in js/new-games.js: only on Home, with the games loaded. */
  function listOnScreen() {
    const username = player();
    if (!["", "#home"].includes(window.location.hash) || loading || !same(data?.username, username)) return null;
    return { username, newest: data.games[0]?.url, reload: () => load(username) };
  }

  /** Called on every change of page. */
  function show() {
    const username = player();
    data ||= saved();
    render();
    const home = ["", "#home"].includes(window.location.hash);
    if (!phone() || !home || !username || window.Widgets?.loadingLatest?.()) return;
    if (!same(data?.username, username) || Date.now() - data.at > FRESH_MS) load(username);
  }

  function init() {
    $("home-refresh").addEventListener("click", () => load(player(), true));
    $("home-more").addEventListener("click", () => { expanded = true; render(); });
    $("home-retry").addEventListener("click", () => load(player()));
    $("home-history").addEventListener("click", e => {
      const row = e.target.closest("[data-game]");
      if (row) review(Number(row.dataset.game));
    });
    // Phones keep the app open in the background for days, so look again on the way back
    document.addEventListener("visibilitychange", () => { if (!document.hidden) show(); });
    show();
    if (["#stats", "#voice-games"].includes(window.location.hash)) handleHashRouting(); // reloaded there
  }

  return { init, show, showPart, takeScroll, gamesLoaded, listOnScreen };
})();

HomePage.init();
