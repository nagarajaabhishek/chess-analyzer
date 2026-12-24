"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const STATIC = path.join(__dirname, "..", "static");
const read = file => fs.readFileSync(path.join(STATIC, file), "utf8");

function isApp(Capacitor) {
  const classes = new Set();
  const window = { Capacitor };
  const document = { documentElement: { classList: { toggle: (name, on) => on && classes.add(name) } } };
  vm.runInNewContext(read("js/app-mode.js"), { window, document });
  return [window.IS_APP, classes.has("is-app")];
}

test("the apps and the website are told apart", () => {
  assert.deepEqual(isApp(undefined), [false, false]);
  assert.deepEqual(isApp({ isNativePlatform: () => false }), [false, false]);
  assert.deepEqual(isApp({ isNativePlatform: () => true }), [true, true]);
});
