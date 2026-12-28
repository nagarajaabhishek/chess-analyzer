/* ChessNow: why a move was a mistake, in words that can be checked on the board.
   Stockfish says which reply punishes a move (or which better move was missed). This works out what
   that move does: mates, wins a piece, gives check and attacks something. When none of it can be
   shown on the board, there is no reason to give, and the review says only what the move was. */
(function (global) {
  "use strict";

  const NAME = { p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen", k: "king" };
  const { PIECE_VAL, exchangeGain, passTurn, MATE_SCORE } = global.ReviewMath;

  const parts = uci => ({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] || "q" });
  const on = (type, square) => `the ${NAME[type]} on ${square}`;

  /** Moves to a forced mate for the side to move, or 0. `cp` is White's score, as saved with the line. */
  function mateIn(line, color) {
    const cp = color === "w" ? line.cp : -line.cp;
    return cp >= MATE_SCORE - 1000 ? Math.max(1, Math.round((MATE_SCORE - cp) / 10)) : 0;
  }

  /** True when every answer to the attack on these squares still loses at least two points. */
  function nothingSaves(chess, squares) {
    return chess.moves({ verbose: true }).every(answer => {
      chess.move(answer);
      const least = 2 + (PIECE_VAL[answer.captured] || 0);
      const takes = chess.moves({ verbose: true }).filter(m => m.captured && PIECE_VAL[m.captured] >= least).map(m => m.to);
      // The attacked pieces first: they are nearly always the answer, and looking is slow
      const order = [...new Set([...squares.filter(square => takes.includes(square)), ...takes])];
      const loses = order.some(square => exchangeGain(chess, square) >= least);
      chess.undo();
      return loses;
    });
  }

  /**
   * What the first move of this engine line does: { text, strength } or null.
   * `text` continues a sentence: "Nxe4, which …". Stronger: 4 mate, 3 material, 2 a big threat, 1 an attack
   * that can simply be answered, which is worth saying but is not the reason a move was wrong.
   * `last` is the move just played, so that taking back is not called winning a piece.
   */
  function purpose(fen, line, last, Chess) {
    const before = new Chess(fen);
    const chess = new Chess(fen);
    const move = line?.uci && chess.move(parts(line.uci));
    if (!move) return null;
    if (chess.in_checkmate()) return { text: "which is checkmate", strength: 4 };
    const mate = mateIn(line, move.color);
    if (mate) return { text: `which forces checkmate in ${mate}`, strength: 4 };
    if (chess.game_over()) return null;

    // What it attacks now and didn't before
    const lost = exchangeGain(chess, move.to); // what the other side gets back there
    const check = chess.in_check();
    const next = passTurn(chess, Chess);
    const hits = {};
    if (!lost) for (const m of next.moves({ verbose: true })) {
      if (!m.captured || m.captured === "k" || hits[m.to]) continue;
      if (exchangeGain(next, m.to) >= 2 && exchangeGain(before, m.to) < 2) hits[m.to] = m.captured;
    }
    const targets = Object.entries(hits).sort((a, b) => PIECE_VAL[b[1]] - PIECE_VAL[a[1]]).slice(0, 2)
      .map(([square, type]) => on(type, square));

    if (move.captured) {
      const takesBack = last?.captured && last.to === move.to;
      const net = PIECE_VAL[move.captured] - lost - (takesBack ? PIECE_VAL[last.captured] : 0);
      if (net >= 1) {
        const square = move.flags.includes("e") ? move.to[0] + move.from[1] : move.to; // en passant
        const guarded = chess.moves({ verbose: true }).some(m => m.to === move.to);
        const what = on(move.captured, square);
        const text = takesBack && !lost ? `which wins ${what} for a ${NAME[last.captured]}`
          : !takesBack && lost && lost === PIECE_VAL[move.piece] && !move.promotion ? `which wins ${what} for a ${NAME[move.piece]}`
          : lost ? `which comes out ahead in the exchanges on ${square}`
          : targets.length ? `which takes ${what} and attacks ${targets[0]}`
          : !guarded ? `which takes ${what}, and nothing guards it`
          : `which wins ${what}`;
        return { text, strength: 3 };
      }
    }
    if (move.promotion && !lost) return { text: `which makes a new ${NAME[move.promotion]}`, strength: 3 };
    if (lost) return null; // it gives something up: the point lies deeper than this can show

    if (targets.length) {
      const wins = nothingSaves(chess, Object.keys(hits));
      if (check) return { text: `which gives check and attacks ${targets[0]}`, strength: wins ? 3 : 2 };
      if (targets.length === 2) return { text: `which attacks ${targets[0]} and ${targets[1]} at once`, strength: wins ? 3 : 2 };
      if (wins) return { text: `which attacks ${targets[0]}, and there is no way to save everything`, strength: 3 };
    }
    if (!check && next.moves().some(san => san.endsWith("#"))) return { text: "which threatens checkmate", strength: 2 };
    return targets.length ? { text: `which attacks ${targets[0]}`, strength: 1 } : null;
  }

  /**
   * Why the move at `index` was wrong, or what was missed: { text, show } to follow "X is a blunder."
   * `text` has moves between asterisks. `show` is the reply to play on the board, when there is one to show.
   */
  function mistake(moves, index, startFen, Chess) {
    const move = moves[index];
    const fenBefore = i => (i > 0 ? moves[i - 1].fen : startFen);
    const fen = fenBefore(index);
    const played = new Chess(fen).move(parts(move.uci));
    const last = index > 0 ? new Chess(fenBefore(index - 1)).move(parts(moves[index - 1].uci)) : null;
    const answer = move.engine_lines?.[0];
    const best = move.best_san && move.best_uci !== move.uci && move.candidates?.find(line => line.uci === move.best_uci);

    let reply = purpose(move.fen, answer, played, Chess);
    if (reply && reply.strength < 4 && best) {
      // If the best move allows the very same thing, it isn't what was wrong with this one
      const other = new Chess(fen);
      const instead = other.move(parts(best.uci));
      if (instead && purpose(other.fen(), { uci: answer.uci, cp: 0 }, instead, Chess)?.text === reply.text) reply = null;
    }
    const missed = best ? purpose(fen, best, last, Chess) : null;
    const reason = reply?.strength > 1 ? reply : null;

    // Say the bigger of the two. When equal: what was missed if there was a chance, else what it allowed
    if (missed?.strength > 1 && (!reason || missed.strength > reason.strength || (missed.strength === reason.strength && move.missed)))
      return { text: `The best move was *${move.best_san}*, ${missed.text}.`, show: null };
    const text = [
      reason ? `It allows *${answer.san}*, ${reason.text}.`
        : answer?.san ? `The strongest answer is *${answer.san}*${reply ? `, ${reply.text}` : ""}.` : "",
      move.best_san ? `The best move was *${move.best_san}*.` : "",
    ];
    return { text: text.filter(Boolean).join(" "), show: answer?.san ? answer : null };
  }

  /** For a good move that let a much bigger win go: what the best move did, as "Rc2 was much stronger, …", or "". */
  function strongerWin(moves, index, startFen, Chess) {
    const move = moves[index];
    const best = move.candidates?.find(line => line.uci === move.best_uci);
    if (!best || !move.best_san || best.uci === move.uci) return "";
    const side = move.color === "white" ? 1 : -1;
    // Only while winning, and not once the game is as good as won either way
    const [could, did] = [side * best.cp, side * move.eval_cp];
    if (could - did < 100 || could < 300 || (did >= 1000 && !mateIn(best, move.color[0]))) return "";
    const last = index > 0 ? new Chess(moves[index - 2]?.fen || startFen).move(parts(moves[index - 1].uci)) : null;
    const reason = purpose(index > 0 ? moves[index - 1].fen : startFen, best, last, Chess);
    const much = could - did >= 200;
    return `*${move.best_san}* was ${much ? "much " : ""}stronger${reason?.strength > 1 ? `, ${reason.text}` : ""}.`;
  }

  global.Explain = { purpose, mistake, strongerWin };
})(typeof window !== "undefined" ? window : globalThis);
