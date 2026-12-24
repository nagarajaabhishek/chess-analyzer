"use strict";

// The iPhone and Android apps live in their own repositories and look these names up:
//   nagarajaabhishek/chessnow-ios      Swift plugins "ChessNowWidgets" and "ChessNowGoogleAuth"
//   nagarajaabhishek/chessnow-android  MainActivity.java calls window.handleAndroidBack
// Renaming one here breaks that app, so change both repositories together.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const read = file => fs.readFileSync(path.join(__dirname, "..", "static", file), "utf8");

test("the names the iPhone and Android apps use are still here", () => {
  const page = read("index.html");
  for (const [file, name] of [
    ["js/widgets.js", "ChessNowWidgets"],
    ["js/drive-backup.js", "ChessNowGoogleAuth"],
    ["js/android-back.js", "window.handleAndroidBack ="],
  ]) {
    assert.ok(page.includes(`<script src="/${file}"></script>`), `index.html no longer loads ${file}`);
    assert.ok(read(file).includes(name), `${file} no longer has ${name}`);
  }
});
