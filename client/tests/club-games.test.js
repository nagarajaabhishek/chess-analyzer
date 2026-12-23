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
  assert.deepEqual(back, { id: "g1", damaged: false, ...game });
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
