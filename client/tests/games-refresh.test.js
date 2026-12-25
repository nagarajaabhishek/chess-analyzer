"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const app = fs.readFileSync(path.join(__dirname, "../static/app.js"), "utf8");
const start = app.indexOf("async function loadGames(");
const source = app.slice(start, app.indexOf("// GAMES LIST VIEW", start));

/** The desktop games list with games loaded just now, and a clock the test moves. */
async function openList({ width = 1280 } = {}) {
  let now = 1_000_000;
  let loads = 0;
  let routed = 0;
  let fail = false;
  let games = [{ url: "game1" }];
  const listeners = {};
  const elements = {};
  const element = () => ({ value: "", textContent: "", classList: { remove() {} }, querySelector: () => null });
  const listen = (name, fn) => { listeners[name] = fn; };
  const document = { hidden: false, addEventListener: listen };
  const window = { innerWidth: width, location: { hash: "#analysis" }, addEventListener: listen };
  const state = {};
  const context = vm.createContext({
    window, document, state, console,
    Date: { now: () => now },
    LAST_USERNAME_KEY: "user",
    localStorage: { setItem() {} },
    showHomeError() {},
    renderGames: () => { elements["games-sub"].textContent = "anna"; },
    goToRoute: name => { routed++; window.location.hash = `#${name}`; },
    $: id => (elements[id] ||= element()),
    fetchGamesDirect: async () => { loads++; if (fail) throw new Error("busy"); return games; },
    fetchOngoingGames: async () => [],
  });
  vm.runInContext(source, context);
  const settle = () => new Promise(resolve => setTimeout(resolve, 0));
  context.$("games-sub");
  context.$("username-input").value = "anna";
  await context.loadGames();
  return {
    window, state,
    loads: () => loads,
    routed: () => routed,
    note: () => elements["games-sub"].textContent,
    play: url => { games = [{ url }, ...games]; },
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
  assert.equal(list.note(), "busy");
});

test("Refresh says when Chess.com has nothing newer", async () => {
  const list = await openList();
  await list.refresh();
  assert.match(list.note(), /no newer finished games/);
  list.play("game2");
  await list.refresh();
  assert.doesNotMatch(list.note(), /no newer/);
});
