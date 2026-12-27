"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const app = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const cut = name => new RegExp(`function ${name}\\([\\s\\S]*?\\n}`).exec(app)[0];
const { openingShort, openingFamily } = vm.runInNewContext(`${cut("openingShort")}\n${cut("openingFamily")}\n({ openingShort, openingFamily })`);

test("Chess.com's opening names lose the moves at their end", () => {
  assert.equal(openingShort("Sicilian Defense 2.Nf3 D6 3.Bc4"), "Sicilian Defense");
  assert.equal(openingShort("Giuoco Piano Game Giuoco Pianissimo Variation 4...Nf6"), "Giuoco Piano Game Giuoco Pianissimo Variation");
  assert.equal(openingShort("Vienna Game"), "Vienna Game");
  assert.equal(openingShort(undefined), "");
});

test("variations count as their opening", () => {
  for (const name of ["Sicilian Defense 2.Nf3 D6", "Sicilian Defense Bowdler Attack", "Sicilian Defense: Najdorf Variation"])
    assert.equal(openingFamily(name), "Sicilian Defense");
  assert.equal(openingFamily("Queens Pawn Opening Accelerated London System"), "Queens Pawn Opening");
  assert.equal(openingFamily("Ruy Lopez Berlin Variation"), "Ruy Lopez Berlin Variation");
  assert.equal(openingFamily("Unknown Opening"), "Unknown");
  assert.equal(openingFamily(""), "Unknown");
});
