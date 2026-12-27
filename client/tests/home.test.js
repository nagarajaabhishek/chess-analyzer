"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = name => fs.readFileSync(path.join(__dirname, "../static/js", name), "utf8");
const source = read("new-games.js") + read("home.js");

/** The phone home page with a player whose games were loaded just now, and a clock the test moves. */
async function openHome() {
  let now = 1_000_000;
  let loads = 0;
  let games = [{ url: "game1", opponent: "bob", opponent_rating: 1000, result: "Win" }];
  const store = new Map([["user", "anna"]]);
  const listeners = {};
  const element = () => {
    const el = { classList: { toggle() {} }, querySelector: element, dataset: {} };
    el.addEventListener = (name, fn) => { el[name] = fn; };
    return el;
  };
  const elements = {};
  let everyMinute;
  class Clock extends Date { static now() { return now; } }
  const window = { innerWidth: 390, location: { hash: "#home" } };
  window.Layout = { get tabs() { return window.innerWidth <= 900; } };
  const document = { hidden: false, addEventListener: (name, fn) => { listeners[name] = fn; } };
  const context = vm.createContext({
    window, Layout: window.Layout, document, console,
    Date: Clock,
    setInterval: fn => { everyMinute = fn; },
    LAST_USERNAME_KEY: "user",
    localStorage: { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) },
    escapeHtml: String, reviewedMode: () => null,
    $: id => (elements[id] ||= element()),
    fetchGamesDirect: async () => { loads++; return games; },
    chessComFetchWithRetry: async () => ({ ok: false }),
  });
  vm.runInContext(source.replace(/HomePage\.init\(\);\s*$/, "window.HomePage.init();"), context);
  const settle = () => new Promise(resolve => setTimeout(resolve, 0));
  await settle();
  return {
    window,
    loads: () => loads,
    note: () => elements["home-note"].textContent,
    async minute(newGames = games) { games = newGames; await everyMinute(); await settle(); },
    async refresh(newGames = games) {
      games = newGames;
      elements["home-refresh"].click();
      await settle();
    },
    async away(ms) {
      document.hidden = true;
      listeners.visibilitychange?.();
      now += ms;
      document.hidden = false;
      listeners.visibilitychange?.();
      await settle();
    },
  };
}

test("coming back to the app looks for new games", async () => {
  const home = await openHome();
  assert.equal(home.loads(), 1);
  await home.away(10 * 60 * 1000);
  assert.equal(home.loads(), 2);
});

test("a quick look at another app doesn't ask Chess.com again", async () => {
  const home = await openHome();
  await home.away(5 * 1000);
  assert.equal(home.loads(), 1);
});

test("coming back to another page leaves the list alone", async () => {
  const home = await openHome();
  home.window.location.hash = "#record";
  await home.away(10 * 60 * 1000);
  assert.equal(home.loads(), 1);
});

test("Refresh says when Chess.com has nothing newer", async () => {
  const home = await openHome();
  assert.equal(home.note(), "");
  await home.refresh();
  assert.match(home.note(), /no newer finished games/);
  await home.refresh([{ url: "game2", opponent: "carl", opponent_rating: 1000, result: "Loss" }]);
  assert.equal(home.note(), "New games are in.");
});

test("Home finds a new game by itself, but only while it is showing", async () => {
  const home = await openHome();
  const newer = [{ url: "game2", opponent: "carl", opponent_rating: 1000, result: "Draw" }, { url: "game1", opponent: "bob", opponent_rating: 1000, result: "Win" }];
  home.window.location.hash = "#record";
  await home.minute(newer);
  assert.equal(home.loads(), 1);
  home.window.location.hash = "#home";
  await home.minute(newer);
  assert.equal(home.note(), "New game: you drew with carl.");
});

// ── Loading from Chess.com (app.js) ───────────────────
const app = fs.readFileSync(path.join(__dirname, "../static/app.js"), "utf8");
const functionText = name => {
  const start = app.indexOf(`async function ${name}(`);
  assert.ok(start >= 0, `app.js no longer has ${name}`);
  return app.slice(start, app.indexOf("\n}\n", start) + 3);
};

test("a failed newest month is an error, not a list of old games", async () => {
  const month = m => `https://api.chess.com/pub/player/anna/games/2026/${m}`;
  const context = vm.createContext({
    setTimeout,
    chessComFetchWithRetry: async url =>
      url.endsWith("/archives") ? { ok: true, status: 200, json: async () => ({ archives: [month(11), month(12)] }) }
        : url === month(12) ? { ok: false, status: 500 }
        : { ok: true, status: 200, json: async () => ({ games: [{ end_time: 1 }] }) },
  });
  vm.runInContext(functionText("fetchGamesDirect"), context);
  await assert.rejects(context.fetchGamesDirect("anna"), /couldn't send your latest games \(500\)/);
});

test("the time Chess.com updated a list survives the download", async () => {
  const sent = "Friday, 25-Dec-2026 00:16:50 GMT+0000";
  const answer = body => new Response(JSON.stringify(body), { headers: { "last-modified": sent } });
  const context = vm.createContext({
    setTimeout, clearTimeout, AbortController,
    window: { NewGames: { publishedAt: r => r.headers.get("last-modified") } },
    localStorage: { setItem() {} },
    accuracyForSide: () => null, countPgnFullMoves: () => 1,
    fetch: async url => answer(url.endsWith("/archives") ? { archives: ["month"] } : { games: [{ end_time: 1 }] }),
  });
  for (const name of ["fetchWithTimeout", "customFetch", "chessComFetchWithRetry", "fetchGamesDirect"]) {
    vm.runInContext(functionText(name), context);
  }
  assert.equal((await context.fetchGamesDirect("anna")).publishedAt, sent);
});

test("the apps give up on a silent server instead of waiting ten minutes", async () => {
  let options;
  const context = vm.createContext({
    window: { Capacitor: { Plugins: { CapacitorHttp: { get: async o => { options = o; return { status: 200, data: {}, headers: { "Last-Modified": "today" } }; } } } } },
  });
  vm.runInContext(functionText("customFetch"), context);
  const answer = await context.customFetch("https://api.chess.com/");
  assert.equal(answer.headers.get("last-modified"), "today");
  assert.ok(options.connectTimeout <= 15000 && options.readTimeout <= 15000);
});
