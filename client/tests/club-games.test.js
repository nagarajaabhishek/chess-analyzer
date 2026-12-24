"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { ClubGames } = require("./load")("vendor/chess.min.js", "club-games.js");

const { toPgn, fromPgn } = ClubGames;
// The sandbox has its own Array and Object, so copy before a deep compare.
const plain = value => JSON.parse(JSON.stringify(value));

const game = {
  white: "Asha", black: "Ben", event: "Club night", description: "Rapid, board 3", date: "2026-12-23", result: "1-0",
  analysis: true, board: "black",
  sans: ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#"],
};

test("a saved game comes back unchanged", () => {
  const back = plain(fromPgn("g1", toPgn(game, { internal: true })));
  const saved = Object.fromEntries(Object.keys(game).map(key => [key, back[key]]));
  assert.deepEqual(saved, game);
  assert.equal(back.damaged, false);
});

test("an imported game keeps its clock times and extra tags until its moves change", () => {
  const imported = fromPgn("g", '[White "A"]\n[Site "Lichess"]\n[WhiteElo "1500"]\n\n1. e4 { [%clk 0:05:00] } e5 *');
  const same = toPgn(imported);
  assert.match(same, /%clk 0:05:00/);
  assert.match(same, /\[Site "Lichess"\]/);
  assert.match(same, /\[WhiteElo "1500"\]/);
  const longer = toPgn({ ...imported, sans: ["e4", "e5", "Nf3"] });
  assert.doesNotMatch(longer, /%clk/);
  assert.deepEqual(plain(fromPgn("g", longer).sans), ["e4", "e5", "Nf3"]);
});

test("castling, promotion and a long game survive", () => {
  const sans = ["e4", "d5", "exd5", "c6", "dxc6", "Nf6", "cxb7", "e6", "bxa8=Q", "Be7", "Nf3", "O-O", "Be2", "Nd5", "O-O"];
  assert.deepEqual(plain(fromPgn("g", toPgn({ ...game, result: "*", sans })).sans), sans);
});

test("a game with no moves yet is not damaged", () => {
  const back = fromPgn("g", toPgn({ ...game, result: "*", sans: [] }, { internal: true }));
  assert.equal(back.damaged, false);
  assert.equal(back.sans.length, 0);
});

test("an exported PGN leaves out the app's own tags", () => {
  assert.doesNotMatch(toPgn(game), /ChessNow/);
});

test("names cannot break out of their PGN tag", () => {
  const back = fromPgn("g", toPgn({ ...game, white: 'A"]\n[Result "0-1' }));
  assert.equal(back.result, "1-0");
  assert.equal(back.black, "Ben");
  assert.equal(back.white, "A') (Result '0-1");
  assert.equal(back.sans.length, game.sans.length);
});

test("missing details fall back, and unreadable files are flagged", () => {
  const back = fromPgn("g", toPgn({ ...game, white: "", event: "", date: "" }));
  assert.equal(back.white, "White");
  assert.equal(back.event, "");
  assert.equal(back.date, "");
  assert.equal(fromPgn("g", "").damaged, true);
  assert.equal(fromPgn("g", '[White "A"]\n\n1. e4 Zz9 *').damaged, true);
});
