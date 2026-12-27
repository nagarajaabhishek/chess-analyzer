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

test("moves get one of the seven labels", () => {
  const label = (beforeWP, afterWP, more) => M.classifyMove({ beforeWP, afterWP, ...more });
  assert.equal(label(70, 70, { isBest: true }), "best");
  assert.equal(label(70, 70, { isBest: true, gap: 15 }), "great");
  assert.equal(label(70, 70, { isBest: true, gap: 15, obvious: true }), "best", "taking back is not a great move");
  assert.equal(label(30, 30, { isBest: true, gap: 15 }), "best", "nor is the least bad move in a lost game");
  assert.equal(label(70, 70, { isBest: true, idea: "sacrifice", secondWP: 60 }), "brilliant");
  assert.equal(label(99, 99, { isBest: true, idea: "sacrifice", secondWP: 98 }), "best", "everything wins");
  assert.equal(label(60, 54, { idea: "fork", hardReply: true }), "tricky");
  assert.equal(label(60, 54, { idea: "fork", bestIdea: "fork", hardReply: true }), "good");
  assert.equal(label(60, 54, { idea: "fork" }), "good", "the answer is easy");
  assert.equal(label(70, 66), "good");
  assert.equal(label(70, 63), "good");
  assert.equal(label(70, 62), "mistake");
  assert.equal(label(70, 66, { onlyReply: true }), "tricky");
  assert.equal(label(70, 40), "blunder");
  assert.equal(label(99.5, 99), "good", "a slower win is still a win");
});

test("a sacrifice gives up a piece; an even trade or a protected piece doesn't", () => {
  const idea = (fen, uci) => M.moveIdea(fen, uci, Chess);
  // Bxh7+ against a castled king
  assert.equal(idea("rnbq1rk1/ppp1bppp/4p3/3pP3/3P4/2NB1N2/PPP2PPP/R2QK2R w KQ - 0 8", "d3h7"), "sacrifice");
  // Bxc6 in the Ruy Lopez: a bishop for a knight
  assert.equal(idea("r1bqkbnr/1ppp1ppp/p1n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 4", "b5c6"), null);
  assert.equal(idea("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", "g1f3"), null);
});

test("a piece that was lost anyway isn't a sacrifice", () => {
  // The bishop on a5 is attacked by a pawn already; castling doesn't give it up
  assert.equal(M.moveIdea("4k3/8/8/8/1p6/B7/8/4K2R w K - 0 1", "e1g1", Chess), null);
});

test("the game rating follows the accuracy, starting from the player's own rating", () => {
  const rating = (acc, own, moves = 30) => M.gameRating({ white_accuracy: acc, white_moves_rated: moves }, "white", own);
  assert.equal(rating(86, 1100), 1100);
  assert.ok(rating(93, 1100) > rating(86, 1100) && rating(76, 1100) < rating(86, 1100));
  assert.ok(rating(86, 2400) > rating(86, 1100));
  assert.ok(rating(90, "?") > rating(80, "?"));
  assert.equal(rating(86, 1100, 5), null, "too short to say anything");
  assert.ok(rating(0, 300) >= 100 && rating(100, 3100) <= 3200);
});

test("what to take from a game: the turning point and one habit", () => {
  const move = (i, cls, eval_cp, more) => ({ color: i % 2 ? "black" : "white", move_num: (i >> 1) + 1, san: "x", cls, eval_cp, fen: "r1bqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w - -", ...more });
  const quick = [0, -300, 0, 0, -600, 0].map((cp, k) => move(k * 2, k % 2 ? "mistake" : "good", cp, { duration: k % 2 ? 2 : 14 }));
  const rest = Array.from({ length: 6 }, (_, k) => move(k * 2, "good", 0, { duration: 14 }));
  const { turn, habit } = M.insights([...quick, ...rest], "white");
  assert.equal(turn.index, 1);
  assert.ok(turn.before > turn.after);
  assert.match(habit, /2 seconds on average, other moves in 14/);
  assert.deepEqual({ ...M.insights(rest, "white") }, { turn: null, habit: null });
});

test("forks and mate threats are seen", () => {
  assert.equal(M.moveIdea("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7", Chess), "fork");
  // Qh5 threatens Qxf7 mate (scholar's mate)
  assert.equal(M.moveIdea("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/8/PPPP1PPP/RNBQK1NR w KQkq - 0 3", "d1h5", Chess), "mate");
});

test("only moves, taking back and free pieces are obvious", () => {
  const fen = "r1bqkbnr/1ppp1ppp/p1B5/4p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 0 4";
  assert.equal(M.isObvious(fen, "d7c6", "b5c6", Chess), true);
  assert.equal(M.isObvious(fen, "g8f6", "b5c6", Chess), false);
  assert.equal(M.isObvious("4k3/8/8/3r4/8/2N5/8/4K3 w - - 0 1", "c3d5", null, Chess), true);
});

/** A saved review: 1. e4 e5 2. Qh5 Ke7 3. Qxe5#, labelled the way older versions did. */
function oldReview() {
  const chess = new Chess();
  const line = (uci, cp) => ({ uci, san: uci, cp });
  const start_fen = chess.fen();
  const moves = [["e4", 30, line("e2e4", 30)], ["e5", 30, line("e7e5", 30)], ["Qh5", -80, line("g1f3", 40)],
    ["Ke7", 9990, line("b8c6", -80)], ["Qxe5#", 10000, line("h5e5", 9990)]].map(([san, eval_cp, best]) => {
    const m = chess.move(san);
    return { san, uci: m.from + m.to, color: m.color === "w" ? "white" : "black", fen: chess.fen(), eval_cp, cls: "book", candidates: [best], engine_lines: [], variations: [] };
  });
  moves[0].variations = [[{ san: "d5", cls: "variation", quality: "inaccuracy", variations: [[{ san: "exd5", cls: "variation", quality: "excellent" }]] }]];
  return { start_fen, moves, white_counts: { book: 3 }, black_counts: { miss: 1 } };
}

test("a saved review gets the new labels, side lines included, without a new analysis", () => {
  const review = M.labelReview(oldReview(), Chess);
  assert.deepEqual(review.moves.map(m => m.cls), ["best", "best", "mistake", "blunder", "best"]);
  assert.deepEqual({ ...review.white_counts }, { best: 2, mistake: 1 });
  assert.deepEqual({ ...review.black_counts }, { best: 1, blunder: 1 });
  assert.equal(review.moves[2].best_uci, "g1f3");
  assert.equal(review.moves[4].best_uci, null);
  const [line] = review.moves[0].variations;
  assert.deepEqual([line[0].quality, line[0].variations[0][0].quality], ["mistake", "good"]);
  assert.equal(review.labels, M.LABELS_VERSION);
});
