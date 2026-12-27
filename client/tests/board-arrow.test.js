"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const app = fs.readFileSync(path.join(__dirname, "../static/app.js"), "utf8");
const part = (from, to) => app.slice(app.indexOf(from), app.indexOf(to, app.indexOf(from)));

function arrow({ move, sideLine = false, lines = [{ uci: "c2c3" }, { uci: "d2c4" }], on = true }) {
  const state = {
    result: {}, showBestArrow: on, moveIndex: move ? 0 : -1, liveEvalLines: lines,
    currentVariationPath: sideLine ? [{ moveIdx: 3, varIdx: 0 }] : [],
  };
  const context = vm.createContext({ state, ERROR_CLS: new Set(["mistake", "blunder"]), getActiveMoves: () => (move ? [move] : []) });
  vm.runInContext(part("function displayCls(", "/** The game move an explored")
    + part("function arrowMove(", "function drawBoardArrow("), context);
  return context.arrowMove();
}

test("a game move with a better one points at it, and only at that", () => {
  for (const cls of ["good", "mistake", "blunder"])
    assert.equal(arrow({ move: { cls, uci: "f8h6", best_uci: "g8h6" } }), "g8h6");
});

test("the best and special moves and the start have no arrow", () => {
  for (const cls of ["best", "tricky", "great", "brilliant"])
    assert.equal(arrow({ move: { cls, uci: "f8h6", best_uci: "g8h6" } }), null);
  assert.equal(arrow({}), null);
});

test("a side line points at the best next move, whatever the last move was worth", () => {
  for (const quality of [undefined, "good", "blunder"])
    assert.equal(arrow({ sideLine: true, move: { cls: "variation", quality, uci: "f8h6", best_uci: "g8h6" } }), "c2c3");
  assert.equal(arrow({ sideLine: true }), "c2c3"); // where the line branches off
  assert.equal(arrow({ sideLine: true, move: { cls: "variation" }, lines: [] }), null); // still thinking, or game over
});

test("no arrow at all when arrows are off", () => {
  assert.equal(arrow({ on: false, move: { cls: "blunder", uci: "f8h6", best_uci: "g8h6" } }), null);
  assert.equal(arrow({ on: false, sideLine: true, move: { cls: "variation" } }), null);
});

test("the pop-up leaves the loss out when an explored move has none", () => {
  const elements = {};
  const context = vm.createContext({
    CLS: {}, positionTooltip() {},
    $: id => (elements[id] ||= { style: {}, classList: { add() {}, remove() {} } }),
  });
  vm.runInContext(part("function showTooltip(", "function positionTooltip("), context);
  context.showTooltip({}, { cls: "variation", best_san: "h4" });
  assert.equal(elements["tooltip-cpl"].textContent, "");
  context.showTooltip({}, { cls: "good", cpl: 0 });
  assert.equal(elements["tooltip-cpl"].textContent, "Centipawn loss: 0");
});

test("the pop-up closes when the move list is rebuilt or another page opens", () => {
  let closed = 0;
  const list = { innerHTML: "old", appendChild() {} };
  const context = vm.createContext({
    state: { result: {} }, $: () => list, hideTooltip() { closed++; },
    renderMovesRange() {}, renderMobileMoveList() {}, setReviewing() {},
    document: { querySelectorAll: () => [] },
  });
  vm.runInContext(part("function renderMoveList(", "/** Phone move list")
    + part("function showView(", "function setReviewing("), context);
  context.renderMoveList([]);
  assert.equal(closed, 1);
  context.showView("view-games");
  assert.equal(closed, 2);
});
