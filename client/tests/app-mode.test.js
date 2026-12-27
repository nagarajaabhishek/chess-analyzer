"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const STATIC = path.join(__dirname, "..", "static");
const read = file => fs.readFileSync(path.join(STATIC, file), "utf8");

function start({ Capacitor, width = 390, height = 844, saved = {} } = {}) {
  const classes = new Set(), listeners = {};
  const window = { Capacitor, innerWidth: width, innerHeight: height, addEventListener: (type, fn) => { listeners[type] = fn; } };
  const document = {
    addEventListener() {},
    documentElement: { classList: { toggle: (name, on) => on ? classes.add(name) : classes.delete(name) } },
  };
  const localStorage = { getItem: key => saved[key] ?? null, setItem: (key, value) => { saved[key] = value; } };
  vm.runInNewContext(read("js/app-mode.js"), { window, document, localStorage });
  return { window, saved, has: name => classes.has(name), resize: (w, h) => { Object.assign(window, { innerWidth: w, innerHeight: h }); listeners.resize(); } };
}
const app = { isNativePlatform: () => true };
const layout = page => [page.has("tabs"), page.has("stacked")];

test("the apps and the website are told apart", () => {
  for (const [Capacitor, expected] of [[undefined, false], [{ isNativePlatform: () => false }, false], [app, true]]) {
    const page = start({ Capacitor });
    assert.deepEqual([page.window.IS_APP, page.has("is-app")], [expected, expected]);
  }
});

test("phones and iPads get the menu bar; computers keep the website", () => {
  assert.deepEqual(layout(start()), [true, true]);
  assert.deepEqual(layout(start({ width: 1280, height: 800 })), [false, false]);
  assert.deepEqual(layout(start({ width: 1000, height: 1400 })), [false, false], "a tall browser window is still the website");
  assert.deepEqual(layout(start({ Capacitor: app, width: 820, height: 1180 })), [true, true]);
  assert.deepEqual(layout(start({ Capacitor: app, width: 1032, height: 1376 })), [true, true], "13-inch iPad, upright");
  assert.deepEqual(layout(start({ Capacitor: app, width: 1180, height: 820 })), [true, false]);
});

test("turning an iPad moves the moves beside the board and back", () => {
  const page = start({ Capacitor: app, width: 820, height: 1180 });
  page.resize(1180, 820);
  assert.deepEqual(layout(page), [true, false]);
  page.resize(820, 1180);
  assert.deepEqual(layout(page), [true, true]);
});

test("the extra review buttons are off until chosen in Settings, and stay chosen", () => {
  const page = start();
  assert.ok(!page.has("show-ends") && !page.has("show-mistakes"));
  page.window.ReviewButtons.set("mistakes", true);
  assert.ok(page.has("show-mistakes") && !page.has("show-ends"));
  assert.ok(start({ saved: page.saved }).has("show-mistakes"));
  page.window.ReviewButtons.set("mistakes", false);
  assert.ok(!page.has("show-mistakes"));
});
