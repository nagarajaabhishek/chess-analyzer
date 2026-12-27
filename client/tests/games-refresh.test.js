"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const app = fs.readFileSync(path.join(__dirname, "../static/app.js"), "utf8");
const start = app.indexOf("async function loadGames(");
const source = app.slice(start, app.indexOf("// GAMES LIST VIEW", start))
  + fs.readFileSync(path.join(__dirname, "../static/js/new-games.js"), "utf8");

/** The desktop games list with games loaded just now, and a clock the test moves. */
async function openList({ width = 1280 } = {}) {
  let now = 1_000_000;
  let loads = 0;
  let routed = 0;
  let fail = false;
  let games = [{ url: "game1" }];
  const listeners = {};
  const elements = {};
  const element = () => ({ value: "", textContent: "", classList: { remove() {}, toggle() {} }, querySelector: () => null });
  let everyMinute;
  const listen = (name, fn) => { listeners[name] = fn; };
  const document = { hidden: false, addEventListener: listen };
  const window = { innerWidth: width, location: { hash: "#analysis" }, addEventListener: listen };
  window.Layout = { get tabs() { return window.innerWidth <= 900; } };
  const state = {};
  class Clock extends Date { static now() { return now; } }
  const context = vm.createContext({
    window, Layout: window.Layout, document, state, console,
    Date: Clock,
    setInterval: fn => { everyMinute = fn; },
    LAST_USERNAME_KEY: "user",
    localStorage: { setItem() {} },
    showHomeError() {},
    renderGames: () => { elements["games-sub"].textContent = "anna"; },
    goToRoute: name => { routed++; window.location.hash = `#${name}`; },
    $: id => (elements[id] ||= element()),
    fetchGamesDirect: async () => { loads++; if (fail) throw new Error("busy"); return games; },
  });
  vm.runInContext(source, context);
  const settle = () => new Promise(resolve => setTimeout(resolve, 0));
  context.$("games-sub");
  context.$("username-input").value = "anna";
  await context.loadGames();
  return {
    state, document,
    loads: () => loads,
    routed: () => routed,
    window, note: () => elements["games-note"].textContent,
    subline: () => elements["games-sub"].textContent,
    play: (url, opponent = "bob", result = "Win") => { games = [{ url, opponent, result }, ...games]; },
    published: ago => { games = [...games]; games.publishedAt = now - ago; },
    async minute() { await everyMinute(); await settle(); },
    breakChessCom: () => { fail = true; },
    async refresh() { await context.loadGames({ refresh: true, tapped: true }); },
    async back(ms, event = "visibilitychange") { now += ms; listeners[event](); await settle(); },
  };
}

test("coming back to the list on a computer finds the game just played", async () => {
  for (const event of ["visibilitychange", "focus"]) {
    const list = await openList();
    list.play("game2");
    await list.back(5 * 60 * 1000, event);
    assert.equal(list.state.games[0].url, "game2");
    assert.equal(list.routed(), 1); // opening the page again would scroll it to the top
  }
});

test("a quick look elsewhere, another page or a phone doesn't ask again", async () => {
  const list = await openList();
  await list.back(5 * 1000);
  list.window.location.hash = "#review";
  await list.back(5 * 60 * 1000);
  assert.equal(list.loads(), 1);
  const phone = await openList({ width: 390 });
  await phone.back(5 * 60 * 1000);
  assert.equal(phone.loads(), 1);
});

test("the old list stays when Chess.com doesn't answer", async () => {
  const list = await openList();
  list.breakChessCom();
  await list.back(5 * 60 * 1000);
  assert.equal(list.loads(), 2);
  assert.equal(list.state.games[0].url, "game1");
  assert.equal(list.subline(), "busy");
});

test("Refresh says when Chess.com has nothing newer", async () => {
  const list = await openList();
  await list.refresh();
  assert.match(list.note(), /no newer finished games/);
  list.play("game2");
  await list.refresh();
  assert.equal(list.note(), "New game: you won against bob.");
});

test("Refresh says when Chess.com last updated the list", async () => {
  const list = await openList();
  list.published(3 * 60 * 60 * 1000);
  await list.back(5 * 60 * 1000);
  assert.equal(list.note(), ""); // not played for hours: don't bring it up
  await list.refresh();
  assert.match(list.note(), /^Chess\.com last updated your games .*\d:\d\d.* several minutes/);
});

test("the delay is mentioned unasked while someone is playing", async () => {
  const list = await openList();
  list.published(10 * 60 * 1000);
  await list.back(5 * 60 * 1000);
  assert.match(list.note(), /^Chess\.com last updated your games/);
});

test("an open list finds a new game within a minute and says so", async () => {
  const list = await openList();
  await list.minute();
  assert.equal(list.loads(), 2); // only the small check, no reload
  list.play("game2", "CandyIsti", "Loss");
  await list.minute();
  assert.equal(list.state.games[0].url, "game2");
  assert.equal(list.note(), "New game: you lost to CandyIsti.");
  list.play("game3");
  list.play("game4");
  await list.minute();
  assert.equal(list.note(), "2 new games are in.");
  list.breakChessCom();
  await list.minute();
  assert.equal(list.state.games[0].url, "game4");
});

test("nothing is checked on another page or in a hidden tab", async () => {
  const list = await openList();
  list.window.location.hash = "#review";
  await list.minute();
  list.window.location.hash = "#games";
  list.document.hidden = true;
  await list.minute();
  assert.equal(list.loads(), 1);
});

test("Chess.com's update time is read in the form it is sent", async () => {
  const { NewGames } = (await openList()).window;
  const at = value => NewGames.publishedAt({ headers: { get: () => value } });
  const expected = Date.UTC(2026, 11, 25, 0, 50, 50);
  assert.equal(at("Friday, 25-Dec-2026 00:50:50 GMT+0000"), expected);
  assert.equal(at("Fri, 25 Dec 2026 00:50:50 GMT"), expected);
  assert.equal(at(null), null);
  assert.equal(NewGames.publishedAt({}), null);
});
