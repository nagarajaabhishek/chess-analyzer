/* Turns the Lichess opening list into static/js/openings.js.
   Usage: node scripts/build-openings.js <folder with a.tsv … e.tsv> <commit they came from>
   Source: https://github.com/lichess-org/chess-openings (CC0) */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const [folder, commit] = process.argv.slice(2);
if (!folder || !/^[0-9a-f]{40}$/.test(commit || "")) throw new Error("Usage: node scripts/build-openings.js <folder> <commit>");
const STATIC = path.join(__dirname, "..", "static", "js");
const context = vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(STATIC, "vendor", "chess.min.js"), "utf8") + ";this.Chess = Chess;", context);
const TEMPLATE = fs.readFileSync(path.join(__dirname, "openings-template.js"), "utf8");
vm.runInContext(TEMPLATE.replace("__NAMES__", "").replace("__POSITIONS__", ""), context);
const { key, hash } = context.Openings;

const names = new Map();     // name → index
const positions = new Map(); // hash → { key, name }
const start = key(new context.Chess().fen());
positions.set(hash(start), { key: start, name: null });
for (const file of ["a", "b", "c", "d", "e"]) {
  const rows = fs.readFileSync(path.join(folder, `${file}.tsv`), "utf8").trim().split("\n").slice(1);
  for (const row of rows) {
    const [, name, pgn] = row.split("\t");
    const game = new context.Chess();
    const sans = pgn.split(/\s+/).filter(token => !/^\d+\.+$/.test(token));
    sans.forEach((san, i) => {
      if (!game.move(san)) throw new Error(`${name}: ${san} is not legal`);
      const at = key(game.fen()), h = hash(at);
      const entry = positions.get(h) || { key: at, name: null };
      if (entry.key !== at) throw new Error(`Two positions share a hash: ${at} and ${entry.key}`);
      if (i === sans.length - 1) {
        if (!names.has(name)) names.set(name, names.size);
        entry.name = names.get(name);
      }
      positions.set(h, entry);
    });
  }
}

let last = 0;
const packed = [...positions].sort((a, b) => a[0] - b[0]).map(([h, { name }]) => {
  const step = (h - last).toString(36);
  last = h;
  return name == null ? step : `${step}:${name.toString(36)}`;
}).join(",");
const out = TEMPLATE.replace("__NAMES__", () => [...names.keys()].join("|").replace(/["\\]/g, "\\$&")).replace("__POSITIONS__", packed)
  .replace("__COMMIT__", commit);
fs.writeFileSync(path.join(STATIC, "openings.js"), out);
console.log(`${names.size} names, ${positions.size} positions, ${out.length} bytes`);
