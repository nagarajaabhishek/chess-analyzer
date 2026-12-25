"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../static/js/widgets.js"), "utf8");
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

/** The app side of the iPhone widgets, with a stand-in for the native part that keeps what it was sent. */
async function openWidgets(reviewedUrls = []) {
  const sent = [];
  const storage = { getItem: key => storage[key] ?? null, setItem(key, value) { this[key] = value; } };
  for (const method of ["getItem", "setItem"]) Object.defineProperty(storage, method, { enumerable: false });
  reviewedUrls.forEach(url => { storage[`review_${url}_normal`] = "{}"; });
  const plugin = { update: async ({ data }) => { sent.push(JSON.parse(data)); }, addListener() {} };
  const window = { Capacitor: { isNativePlatform: () => true, Plugins: { ChessNowWidgets: plugin } } };
  const context = vm.createContext({
    window, console, clearTimeout,
    setTimeout: (fn, ms) => setTimeout(fn, Math.min(ms, 5)),
    document: { hidden: false, addEventListener() {} },
    localStorage: storage,
    ReviewMath: { REVIEW_CACHE_PREFIX: "review_" },
    ClubGames: { store: { ids: async () => [] } },
    readLastReview: () => null,
  });
  vm.runInContext(source, context);
  await wait(30);
  return { widgets: window.Widgets, last: () => sent.at(-1) };
}

const game = (id, opponent) => ({ url: `https://www.chess.com/game/live/${id}`, opponent, end_time: id });

test("the widget gets the opponent of each newly loaded Chess.com game", async () => {
  const { widgets, last } = await openWidgets();
  assert.equal(last().latest, null);
  widgets.gamesLoaded("anna", [game(1, "arnauthebest")]);
  await wait(30);
  assert.equal(last().latest.opponent, "arnauthebest");
  widgets.gamesLoaded("anna", [game(2, "CandyIsti"), game(1, "arnauthebest")]);
  await wait(30);
  assert.equal(last().latest.opponent, "CandyIsti");
  assert.equal(last().newer.opponent, "CandyIsti");
});

test("the name stays once that game has been reviewed", async () => {
  const { widgets, last } = await openWidgets([game(2, "").url]);
  widgets.gamesLoaded("anna", [game(2, "CandyIsti")]);
  await wait(30);
  assert.equal(last().newer, null);
  assert.equal(last().latest.opponent, "CandyIsti");
});
