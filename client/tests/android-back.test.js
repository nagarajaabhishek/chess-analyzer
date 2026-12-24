"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const STATIC = path.join(__dirname, "..", "static");
const read = file => fs.readFileSync(path.join(STATIC, file), "utf8");

test("Android Back closes an open sheet before leaving the page behind it", () => {
  for (const [sheet, close] of [["import-sheet", "import-close"], ["feedback-sheet", "feedback-close"]]) {
    const clicked = [];
    const $ = id => ({ classList: { contains: () => id !== sheet }, click: () => clicked.push(id) });
    const window = { location: { hash: "#my-games" } };
    const document = { body: { classList: { contains: () => false } } };
    vm.runInNewContext(read("js/android-back.js"), { window, document, $ });
    assert.equal(window.handleAndroidBack(), true);
    assert.deepEqual(clicked, [close]);
    assert.equal(window.location.hash, "#my-games");
  }
});
