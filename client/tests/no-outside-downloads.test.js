"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const STATIC = path.join(__dirname, "..", "static");
const read = file => fs.readFileSync(path.join(STATIC, file), "utf8");
const pages = ["index.html", ...fs.readdirSync(path.join(STATIC, "pages")).map(f => `pages/${f}`)];

test("opening ChessNow downloads nothing from another company", () => {
  for (const file of [...pages, "style.css"]) {
    const loads = read(file).match(/<(?:script|img)[^>]*src="https?:[^>]*>|<link[^>]*rel="(?:stylesheet|preconnect|preload|icon)"[^>]*https?:[^>]*>|url\(['"]?https?:[^)]*\)/g);
    assert.equal(loads, null, `${file} loads ${loads}`);
  }
});

test("every file style.css asks for exists", () => {
  for (const [, file] of read("style.css").matchAll(/url\(['"]?(\/[^'")]+)/g)) {
    assert.ok(fs.existsSync(path.join(STATIC, file)), `${file} is missing`);
  }
});
