"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { Openings: O, ReviewMath: M, Chess } = require("./load")("vendor/chess.min.js", "openings.js", "review-math.js");

const positions = text => {
  const chess = new Chess();
  return text.split(" ").map(san => { assert.ok(chess.move(san), san); return chess.fen(); });
};

/** A review where every move scores what `cps` says (White's view), and the engine would have kept the score before. */
function review(text, cps = []) {
  const chess = new Chess();
  let last = 30;
  const moves = text.split(" ").map((san, i) => {
    const color = chess.turn() === "w" ? "white" : "black";
    const other = chess.moves({ verbose: true }).find(m => m.san !== san);
    const before = [{ uci: other.from + other.to, san: other.san, cp: last }, { uci: "a1a1", san: "x", cp: last }];
    const { from, to } = chess.move(san);
    last = cps[i] ?? last;
    return { san, uci: from + to, color, move_num: (i >> 1) + 1, fen: chess.fen(), eval_cp: last, candidates: before };
  });
  return M.labelReview({ moves, opening: "Custom PGN" }, Chess);
}
const labels = r => Array.from(r.moves, m => m.cls);

test("openings are named by their moves, whatever the order", () => {
  assert.equal(O.name(positions("e4 c5")), "Sicilian Defense");
  assert.equal(O.name(positions("e4 d5")), "Scandinavian Defense");
  assert.equal(O.name(positions("c4 e6 d4 d5")), "Queen's Gambit Declined");
  assert.equal(O.name(positions("d4 d5 c4 e6")), "Queen's Gambit Declined");
  assert.equal(O.name([]), "");
});

test("the name stays when the game leaves the list", () => {
  assert.equal(O.name(positions("e4 e5 Nf3 Nc6 Bb5 a6 h4 h5 Rh3")), O.name(positions("e4 e5 Nf3 Nc6 Bb5 a6")));
});

test("known theory is Book from the first move, and stops where the game leaves it", () => {
  const r = review("e4 d5 exd5 Qxd5 Nc3 Qa5 h4 Kd8 a4");
  assert.deepEqual(labels(r).slice(0, 6), Array(6).fill("book"));
  assert.ok(!labels(r).slice(6).includes("book"));
  assert.match(r.opening, /^Scandinavian Defense/);
  assert.equal(r.white_counts.book, 3);
});

test("a named opening that loses a lot is still a mistake, and what punishes it is judged", () => {
  // The Damiano Defense
  const r = review("e4 e5 Nf3 f6 Nxe5", [30, 30, 30, 250, 250]);
  assert.deepEqual(labels(r).slice(0, 3), ["book", "book", "book"]);
  assert.equal(labels(r)[3], "mistake");
  assert.notEqual(labels(r)[4], "book");
});

test("an unnamed game keeps the name it came with", () => {
  const chess = new Chess("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1");
  const start_fen = chess.fen();
  chess.move("e4");
  const moves = [{ san: "e4", uci: "e2e4", color: "white", move_num: 1, fen: chess.fen(), eval_cp: 0, candidates: [{ uci: "e2e4", san: "e4", cp: 0 }] }];
  const r = M.labelReview({ start_fen, moves, opening: "Club game" }, Chess);
  assert.equal(r.opening, "Club game");
  assert.equal(r.moves[0].cls, "best");
});
