/* ═══════════════════════════════════════════════════════
   ChessNow — Games Chess.com hasn't published yet
   A finished game reaches Chess.com's public data some minutes later, and nothing in
   that data says a game is missing. What it does say is when a player's list was last
   updated, so the note gives that time. While a list of games is on screen it is also
   checked every minute, and the note says when a new game arrives.
   Loaded after app.js and before home.js.
═══════════════════════════════════════════════════════ */

"use strict";

window.NewGames = (() => {
  const CHECK_MS = 60 * 1000;
  const JUST_PLAYED_MS = 2 * 60 * 60 * 1000; // probably still playing: mention the delay without being asked
  const DATE = /(\d{1,2})[ -]([A-Z][a-z]{2})[ -](\d{4}) (\d\d:\d\d:\d\d)/;
  let checking = false;

  /** When Chess.com last updated the list in this answer (ms), or null. Its dates look like
      "Friday, 25-Dec-2026 00:50:50 GMT+0000", which not every browser can read. */
  function publishedAt(response) {
    const [, day, month, year, time] = DATE.exec(response.headers?.get("last-modified") || "") || [];
    return (day && Date.parse(`${day} ${month} ${year} ${time} GMT`)) || null;
  }

  function when(ms) {
    const date = new Date(ms);
    const time = date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    if (date.toDateString() === new Date(Date.now()).toDateString()) return `at ${time}`;
    return `on ${date.toLocaleDateString([], { month: "short", day: "numeric" })} at ${time}`;
  }

  function arrived(games, before) {
    const count = games.findIndex(g => g.url === before);
    if (count !== 1) return count > 1 ? `${count} new games are in.` : "New games are in.";
    const { result, opponent } = games[0];
    const how = { Win: "you won against", Loss: "you lost to", Draw: "you drew with" }[result] || "against";
    return `New game: ${how} ${opponent}.`;
  }

  /** What to say after a list was loaded again. `before` is the newest game it had. */
  function note(games, before, tapped) {
    if (!before || !games.length) return "";
    if (games[0].url !== before) return arrived(games, before);
    const at = games.publishedAt;
    if (!tapped && !(at && Date.now() - at < JUST_PLAYED_MS)) return "";
    const known = at ? `Chess.com last updated your games ${when(at)}. A game you finished after that`
      : "Chess.com has no newer finished games. One you just finished";
    return `${known} can take several minutes to appear. ChessNow checks every minute while this page is open.`;
  }

  /** The list on screen: { username, newest, reload }, or null when there is none. */
  function listOnScreen() {
    if (document.hidden) return null;
    if (window.innerWidth <= 900) return window.HomePage?.listOnScreen() || null;
    if (window.location.hash !== "#games" || !state.username || !state.games?.length) return null;
    return { username: state.username, newest: state.games[0].url, reload: () => loadGames({ refresh: true }) };
  }

  /** Reads only the newest month, and leaves the page alone unless there is a new game. */
  async function check() {
    const list = listOnScreen();
    if (!list || checking) return;
    checking = true;
    try {
      const [game] = await fetchGamesDirect(list.username, 1);
      const now = listOnScreen();
      if (now && now.username === list.username && now.newest !== game.url) await now.reload();
    } catch (err) {
      console.warn("Checking for a new game failed", err); // the next minute tries again
    } finally {
      checking = false;
    }
  }

  setInterval(check, CHECK_MS);
  return { publishedAt, note };
})();
