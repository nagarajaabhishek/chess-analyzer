"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const load = require("./load");

const { Explain, Chess } = load("vendor/chess.min.js", "openings.js", "review-math.js", "explain.js");

/** A game up to its last move, with Stockfish's lines for that move: `best` before it, `reply` after it. */
function game(sans, { best, reply, cp = 0, bestCp = 0, replyCp = cp, start, ...move } = {}) {
  const chess = start ? new Chess(start) : new Chess();
  const startFen = chess.fen();
  const line = (san, score) => {
    const m = chess.move(san);
    chess.undo();
    return { san, uci: m.from + m.to + (m.promotion || ""), cp: score };
  };
  const moves = sans.split(" ").map((san, i, all) => {
    const last = i === all.length - 1;
    const candidates = last && best ? [line(best, bestCp)] : [];
    const m = chess.move(san);
    assert.ok(m, `${san} is legal`);
    return {
      san, uci: m.from + m.to, color: m.color === "w" ? "white" : "black", fen: chess.fen(), eval_cp: cp, candidates,
      best_san: candidates[0]?.san, best_uci: candidates[0]?.uci,
      engine_lines: last && reply ? [line(reply, replyCp)] : [], ...(last ? move : {}),
    };
  });
  return [moves, moves.length - 1, startFen, Chess];
}

// A real game: Black's 11...O-O, 13...Kh7, 21...Nd4 and 27...Qe5
const REAL = "e4 c5 d4 cxd4 Qxd4 Nc6 Qd1 d6 Bb5 Bd7 Nf3 a6 Ba4 e5 O-O h6 Nc3 Nf6 Be3 Be7 Nd5 O-O Nxe7+ Qxe7 Qd2 Kh7 "
  + "Ng5+ hxg5 Bxg5 b5 Bb3 a5 c4 a4 Bc2 bxc4 Qe2 Rh8 f4 exf4 Rxf4 Nd4 Rh4+ Kg8 Rxh8+ Kxh8 Qxc4 Nxc2 Qxc2 Qxe4 Qc3 Rc8 Qd2 Qe5";
const upTo = (move, color) => REAL.split(" ").slice(0, move * 2 - (color === "w" ? 1 : 0)).join(" ");

test("a check that also attacks a piece is named, and can be shown on the board", () => {
  const why = Explain.mistake(...game(upTo(21), { best: "Qe5", reply: "e5+" }));
  assert.equal(why.text, "It allows *e5+*, which gives check and attacks the knight on f6. The best move was *Qe5*.");
  assert.equal(why.show.san, "e5+");
});

test("a missed chance says what the best move would have done", () => {
  const why = Explain.mistake(...game(upTo(13), { best: "Nxe4", reply: "Ng5+", missed: true }));
  assert.equal(why.text, "The best move was *Nxe4*, which takes the pawn on e4 and attacks the queen on d2.");
  assert.equal(why.show, null);
});

test("an attack that can be answered is mentioned, but not given as the reason", () => {
  const why = Explain.mistake(...game(upTo(11), { best: "Nxd5", reply: "Bb6" }));
  assert.equal(why.text, "The strongest answer is *Bb6*, which attacks the queen on d8. The best move was *Nxd5*.");
});

test("a bigger win let go by a good move is not called a little better", () => {
  assert.equal(Explain.strongerWin(...game(upTo(27), { best: "Rc2", bestCp: -652, cp: -544 })),
    "*Rc2* was stronger.", "no reason: the attacked queen can leave with check");
  assert.equal(Explain.strongerWin(...game(upTo(13), { best: "Nxe4", bestCp: -650, cp: -350 })),
    "*Nxe4* was much stronger, which takes the pawn on e4 and attacks the queen on d2.");
  assert.equal(Explain.strongerWin(...game(upTo(27), { best: "Nh5", bestCp: -552, cp: -544 })), "");
  assert.equal(Explain.strongerWin(...game(upTo(27), { best: "Rc2", bestCp: -1800, cp: -1500 })), "", "won either way");
  assert.equal(Explain.strongerWin(...game(upTo(27), { best: "Rc2", bestCp: 100, cp: 400 })), "", "not winning");
});

test("mates are named", () => {
  assert.match(Explain.mistake(...game("f3 e5 g4", { reply: "Qh4#" })).text, /^It allows \*Qh4#\*, which is checkmate\./);
  assert.match(Explain.mistake(...game("f3 e5 g4", { reply: "d5", replyCp: -9970 })).text, /which forces checkmate in 3\./);
});

test("taking back is not called winning a piece", () => {
  const even = Explain.mistake(...game("e4 e5 Nf3 Nc6 Bb5 a6 Bxc6", { best: "Ba4", reply: "dxc6" }));
  assert.equal(even.text, "The strongest answer is *dxc6*. The best move was *Ba4*.");
  const lost = Explain.mistake(...game("e4 e5 Nf3 Nc6 Nxe5", { best: "Bb5", reply: "Nxe5" }));
  assert.match(lost.text, /^It allows \*Nxe5\*, which wins the knight on e5 for a pawn\./);
});

test("something the best move allows as well is not the reason", () => {
  // The e5 pawn hangs after both moves
  const [moves, ...rest] = game("e4 e5 Nf3 h6", { best: "a6", reply: "Nxe5" });
  assert.equal(Explain.mistake(moves, ...rest).text, "The strongest answer is *Nxe5*. The best move was *a6*.");
  assert.match(Explain.mistake(...game("e4 e5 Nf3 h6", { best: "Nc6", reply: "Nxe5" })).text, /takes the pawn on e5, and nothing guards it/);
});

test("older reviews without saved lines still get a sentence", () => {
  assert.deepEqual({ ...Explain.mistake(...game("e4 e5 Nf3 h6")) }, { text: "", show: null });
});
