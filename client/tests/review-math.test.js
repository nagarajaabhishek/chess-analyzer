"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { ReviewMath: M, Chess } = require("./load")("vendor/chess.min.js", "review-math.js");

test("mate scores become large centipawns, and mate 0 is lost for the side to move", () => {
  assert.equal(M.stmToCp(null, 3), 9970);
  assert.equal(M.stmToCp(null, -3), -9970);
  assert.equal(M.stmToCp(null, 0), -10000);
  assert.equal(M.stmToCp(35, null), 35);
});

test("scores switch to White's point of view", () => {
  assert.equal(M.stmCpToWhite(50, true), 50);
  assert.equal(M.stmCpToWhite(50, false), -50);
});

test("centipawn loss is measured from the mover and never negative", () => {
  assert.equal(M.cplFromStm(100, -100), 0);
  assert.equal(M.cplFromStm(100, 50), 150);
  assert.equal(M.cplFromStm(0, -80), 0);
});

test("win percent is 50 when equal and mirrored between the sides", () => {
  assert.equal(M.cpToWinPercent(0), 50);
  assert.ok(M.cpToWinPercent(300) > M.cpToWinPercent(100));
  assert.equal(M.winPercentForSide(200, true) + M.winPercentForSide(200, false), 100);
});

test("accuracy falls as win percent is lost and stays between 0 and 100", () => {
  assert.equal(M.moveAccuracyFromWinPercents(50, 60), 100);
  const small = M.moveAccuracyFromWinPercents(50, 45);
  const large = M.moveAccuracyFromWinPercents(50, 20);
  assert.ok(100 > small && small > large && large > 0);
  assert.equal(M.moveAccuracyFromWinPercents(100, 0), 0);
  assert.equal(M.gameAccuracyWeighted([]), 100);
  assert.equal(M.gameAccuracyWeighted([{ acc: 80 }, { acc: 80 }]), 80);
});

test("moves get the expected label", () => {
  const label = (beforeWP, afterWP, more) => M.classifyMove({ beforeWP, afterWP, ...more });
  assert.equal(label(70, 70, { isBest: true }), "best");
  assert.equal(label(50, 50, { isBest: true, plyIndex: 2 }), "book");
  assert.equal(label(70, 70, { isBest: true, onlyMoveGap: 15 }), "great");
  assert.equal(label(70, 70, { isBest: true, onlyMoveGap: 5, sacrificed: true }), "brilliant");
  assert.equal(label(70, 65, { opponentJustBlundered: true }), "miss");
  assert.equal(label(70, 62), "inaccuracy");
  assert.equal(label(70, 55), "mistake");
  assert.equal(label(70, 40), "blunder");
  assert.equal(label(99, 98, { missedMate: true }), "blunder");
});

test("a sacrifice is material given up, not an even trade", () => {
  const sacrificed = (before, after) => M.isMaterialSacrifice(new Chess(before), new Chess(after), true);
  const full = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
  const noWhiteKnight = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKB1R w KQkq - 0 1";
  const noKnights = "rnbqkb1r/pppppppp/8/8/8/8/PPPPPPPP/RNBQKB1R w KQkq - 0 1";
  assert.equal(sacrificed(full, noWhiteKnight), true);
  assert.equal(sacrificed(full, noKnights), false);
});
