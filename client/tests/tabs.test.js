"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = file => fs.readFileSync(path.join(__dirname, "..", "static", file), "utf8");
const page = read("index.html");
const app = read("app.js");

/** The routing helpers and the router, with the pages it opens written down. */
function router(width, hash) {
  const opened = [];
  const window = { innerWidth: width, location: { hash }, scrollTo() {}, SettingsPage: { show: () => opened.push("settings") } };
  window.Layout = { get tabs() { return window.innerWidth <= 900; } };
  const context = vm.createContext({
    window, Layout: window.Layout, state: {}, analysisInProgress: false,
    history: { replaceState: (a, b, to) => { window.location.hash = to; } },
    document: { querySelectorAll: () => [], getElementById: () => null },
    renderMobileHome() {}, refreshPlayLobby() {},
    showView: id => opened.push(id),
    loadDynamicContent: file => opened.push(file),
    ClubGames: { showList: () => opened.push("my-games"), showRecord: () => opened.push("record") },
    $: () => null,
  });
  const start = app.indexOf("function redirectRoute(");
  vm.runInContext(app.slice(start, app.indexOf("// ── DOM shortcuts", start)), context);
  return { opened, window, go: to => { window.location.hash = to; context.handleHashRouting(); }, parent: () => vm.runInContext("pageParent()", context), tab: to => context.tabOf(to) };
}

test("phones have four tabs", () => {
  const bar = page.slice(page.indexOf('<nav id="tab-bar"'), page.indexOf("</nav>", page.indexOf('<nav id="tab-bar"')));
  assert.deepEqual([...bar.matchAll(/href="([^"]+)"/g)].map(m => m[1]), ["#home", "#my-games", "#play", "#settings"]);
  assert.ok(!bar.includes("<button"));
});

test("old Analyze links open Home on phones and Analyze on computers", () => {
  for (const old of ["#analysis", "#section-analysis"]) {
    const phone = router(390, "");
    phone.go(old);
    assert.equal(phone.window.location.hash, "#home");
    const computer = router(1280, "");
    computer.go(old);
    assert.equal(computer.window.location.hash, old);
  }
});

test("Settings is for phones; computers get the Analyze page with the same choices", () => {
  const phone = router(390, "");
  phone.go("#settings");
  assert.deepEqual(phone.opened, ["settings"]);
  const computer = router(1280, "");
  computer.go("#settings");
  assert.equal(computer.window.location.hash, "#analysis");
});

test("Back from a help page returns to the tab it was opened from", () => {
  const phone = router(390, "");
  phone.go("#faq"); // opened directly
  assert.equal(phone.parent(), "settings");
  phone.go("#play");
  phone.go("#voice-commands");
  assert.equal(phone.tab("#voice-commands"), "#play");
  assert.equal(phone.parent(), "play");
  const computer = router(1280, "");
  computer.go("#play");
  computer.go("#faq");
  assert.equal(computer.parent(), "home");
});

test("everything Settings links to exists", () => {
  const settings = page.slice(page.indexOf('id="view-settings"'), page.indexOf('id="view-about"'));
  for (const [, link] of settings.matchAll(/<a href="#([^"]+)"/g)) assert.ok(app.includes(`"#${link}"`), link);
  for (const [, id] of read("js/settings.js").matchAll(/\$\("([^"]+)"\)/g)) assert.ok(page.includes(`id="${id}"`), id);
});

test("settings.js loads after app.js, whose helpers it uses", () => {
  const at = src => page.indexOf(`<script src="${src}"></script>`);
  assert.ok(at("/app.js") > 0 && at("/js/settings.js") > at("/app.js"));
});
