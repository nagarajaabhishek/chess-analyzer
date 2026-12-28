/**
 * ChessNow Analyzer — local review math (Lichess-style win% → accuracy → labels).
 * Loaded before app.js. Pure functions; no DOM.
 *
 * References:
 * - https://lichess.org/page/accuracy
 * - open-game-review / Wazir-style Brilliant / Great / Miss heuristics
 */
(function (global) {
  "use strict";

  const WIN_K = 0.00368208;
  /** Bump when review math / POV / depth / label / accuracy policy changes. */
  const REVIEW_CACHE_PREFIX = "review_v8_";
  const MATE_SCORE = 10000;

  function clamp(n, lo, hi) {
    return Math.max(lo, Math.min(hi, n));
  }

  /**
   * Normalize a Stockfish side-to-move score to centipawns.
   * Mate scores become large synthetic CP (same idea as server get_cp).
   */
  function stmToCp(cp, mate) {
    if (mate != null) {
      const m = mate | 0;
      // mate 0 = side to move is already checkmated
      if (m === 0) return -MATE_SCORE;
      return (MATE_SCORE - Math.abs(m) * 10) * (m > 0 ? 1 : -1);
    }
    return cp == null ? 0 : cp | 0;
  }

  /** Side-to-move CP → White POV. whiteToMove = true if White is STM for this score. */
  function stmCpToWhite(stmCp, whiteToMove) {
    return whiteToMove ? stmCp : -stmCp;
  }

  /**
   * CPL from mover's seat.
   * beforeStm = eval before move (STM = mover), afterStm = eval after move (STM = opponent).
   */
  function cplFromStm(beforeStm, afterStm) {
    const afterMover = -afterStm;
    return clamp(beforeStm - afterMover, 0, 1000);
  }

  /** White-perspective centipawns → win percent 0–100. */
  function cpToWinPercent(cp) {
    const x = clamp(cp == null ? 0 : cp, -1500, 1500);
    return 50 + 50 * (2 / (1 + Math.exp(-WIN_K * x)) - 1);
  }

  /** Win% from the side about to move / that just moved. */
  function winPercentForSide(cpWhite, isWhite) {
    const wpWhite = cpToWinPercent(cpWhite);
    return isWhite ? wpWhite : 100 - wpWhite;
  }

  /**
   * Per-move accuracy from mover's win% before → after the move.
   * Lichess: Accuracy% = 103.1668 * exp(-0.04354 * drop) - 3.1669
   */
  function moveAccuracyFromWinPercents(beforeWP, afterWP) {
    if (afterWP >= beforeWP) return 100;
    const winDiff = beforeWP - afterWP;
    const raw = 103.1668100711649 * Math.exp(-0.04354415386753951 * winDiff) - 3.166924740191411;
    return clamp(raw, 0, 100);
  }

  /** Simple game accuracy: mean of move accuracies (1 decimal). */
  function gameAccuracyFromMoveAccuracies(accs) {
    if (!accs || !accs.length) return 100;
    const avg = accs.reduce((a, b) => a + b, 0) / accs.length;
    return Math.round(clamp(avg, 0, 100) * 10) / 10;
  }

  /**
   * Weighted game accuracy (Lichess-inspired).
   * Volatile / imbalanced seats weigh more; early opening plies weigh less.
   * @param {Array<{acc:number, beforeWP?:number, plyIndex?:number}>} entries
   */
  function gameAccuracyWeighted(entries) {
    if (!entries || !entries.length) return 100;
    let num = 0;
    let den = 0;
    for (let i = 0; i < entries.length; i++) {
      const e = entries[i];
      const acc = e.acc == null ? e : e.acc; // allow bare number arrays
      if (typeof acc !== "number") continue;
      const beforeWP = e.beforeWP == null ? 50 : e.beforeWP;
      const plyIndex = e.plyIndex == null ? i : e.plyIndex;
      const vol = Math.abs(beforeWP - 50);
      // Equal quiet seats ~0.4 weight; ±50 win% seats ~1.0
      let w = clamp(0.4 + 0.6 * (vol / 50), 0.35, 1.15);
      if (plyIndex < 12) w *= 0.65; // opening soft-discount
      num += acc * w;
      den += w;
    }
    if (!den) return 100;
    return Math.round(clamp(num / den, 0, 100) * 10) / 10;
  }

  /** Piece values (pawn=1 … queen=9). The king is only ever the last to take. */
  const PIECE_VAL = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 100 };

  /** What the side to move wins, in points, by starting an exchange on this square. */
  function exchangeGain(chess, square) {
    const target = chess.get(square);
    const takes = chess.moves({ verbose: true }).filter(m => m.to === square && m.captured);
    if (!target || !takes.length) return 0;
    const cheapest = takes.reduce((a, b) => (PIECE_VAL[b.piece] < PIECE_VAL[a.piece] ? b : a));
    chess.move(cheapest);
    const reply = exchangeGain(chess, square);
    chess.undo();
    return Math.max(0, PIECE_VAL[target.type] - reply);
  }

  /** The same position with the other side to move, to see what a move threatens. */
  function passTurn(chess, Chess) {
    const parts = chess.fen().split(" ");
    parts[1] = parts[1] === "w" ? "b" : "w";
    parts[3] = "-";
    return new Chess(parts.join(" "));
  }

  /**
   * What a move sets up: "sacrifice" (gives up a piece), "mate" (threatens mate in one),
   * "fork" (the moved piece attacks two things worth taking) or null.
   */
  function moveIdea(fen, uci, Chess) {
    const chess = new Chess(fen);
    const threatened = chess.in_check() ? null : passTurn(chess, Chess); // what was hanging already
    const move = chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    if (!move || chess.game_over()) return null;
    const pieces = [...new Set(chess.moves({ verbose: true })
      .filter(m => m.captured && PIECE_VAL[m.captured] >= 3).map(m => m.to))];
    // The piece that moved, or one this move leaves behind; not one that was lost anyway
    const wasLost = square => (threatened
      ? exchangeGain(threatened, square === move.to ? move.from : square) >= 2
      : square !== move.to); // getting out of check
    const offered = Math.max(0, ...pieces.filter(square => !wasLost(square)).map(square => exchangeGain(chess, square)));
    if (offered - (PIECE_VAL[move.captured] || 0) >= 2) return "sacrifice";

    const check = chess.in_check();
    const next = passTurn(chess, Chess);
    const attacks = next.moves({ verbose: true }).filter(m => m.from === move.to && m.captured && m.captured !== "k");
    const forked = attacks.filter(m => exchangeGain(next, m.to) >= 2).length + (check ? 1 : 0);
    if (forked >= 2 && !pieces.includes(move.to)) return "fork";
    if (!check && next.moves().some(san => san.endsWith("#"))) return "mate";
    return null;
  }

  /** Moves anyone would find: the only legal one, taking back, or taking something for free. */
  function isObvious(fen, uci, previousUci, Chess) {
    const chess = new Chess(fen);
    const legal = chess.moves({ verbose: true });
    if (legal.length < 2) return true;
    const to = uci.slice(2, 4);
    if (!chess.get(to)) return false;
    return previousUci?.slice(2, 4) === to || exchangeGain(chess, to) >= 3;
  }

  /**
   * The seven labels. The limits are the share of the winning chances a move gives away.
   * Chess.com has Inaccuracy from 5% to 10% and Mistake to 20%; with one label for both, it starts at 7.5%.
   * @param {object} o
   * @param {number} o.beforeWP the player's winning chances with the best move
   * @param {number} o.afterWP and with the move played
   * @param {boolean} o.isBest it is the engine's first choice, or as good
   * @param {number} [o.gap] how much worse the engine's second choice is
   * @param {number} [o.secondWP] the winning chances with that second choice
   * @param {string|null} [o.idea] see moveIdea()
   * @param {boolean} [o.obvious] see isObvious()
   * @param {boolean} [o.hardReply] the opponent has one good answer, and it isn't simply taking the piece
   * @param {boolean} [o.onlyReply] that answer is all that saves them
   * @param {string|null} [o.bestIdea] moveIdea() of the best move
   */
  function classifyMove(o) {
    const drop = o.beforeWP - o.afterWP;
    if (o.isBest || drop <= 2) {
      // Not from a lost position, and not when everything wins
      if (o.idea === "sacrifice" && !o.obvious && o.afterWP >= 50 && (o.secondWP ?? 100) <= 90) return "brilliant";
    }
    if (o.isBest) return (o.gap || 0) >= 12 && !o.obvious && o.afterWP >= 40 ? "great" : "best";
    const trap = o.onlyReply || (o.hardReply && o.idea && o.idea !== o.bestIdea);
    if (drop <= 10 && trap && !o.obvious && o.afterWP >= 30) return "tricky";
    if (drop <= 7.5) return "good";
    return drop <= 20 ? "mistake" : "blunder";
  }

  /**
   * Label one move from the engine's lines before and after it.
   * @param {object} move uci, color, eval_cp (White's side) and engine_lines (after the move)
   * @param {Array} before the engine's lines for the position before it, best first
   */
  /** Known opening theory (js/openings.js): from one listed position to another. A listed move that
      loses more than 10% is still called what it is; the Damiano Defense has a name and is bad. */
  function isBook(fenBefore, fenAfter, drop) {
    const book = global.Openings;
    return !!book && drop <= 10 && book.has(fenBefore) && book.has(fenAfter);
  }

  function labelMove(move, before, fenBefore, previousUci, Chess, afterError = false) {
    const isWhite = move.color === "white";
    const wp = cp => winPercentForSide(cp, isWhite);
    const best = before?.[0];
    const second = before?.[1];
    const afterWP = wp(move.eval_cp);
    if (!best) return { cls: "good", isBest: false, missed: false };
    const beforeWP = wp(best.cp);
    // Another move the engine scores exactly the same is just as good
    const isBest = move.uci === best.uci || before.some(line => line.uci === move.uci && line.cp === best.cp);
    const [reply, otherReply] = move.engine_lines || [];
    const drop = beforeWP - afterWP;
    // Punishing a listed mistake is worth its own label
    if (!afterError && isBook(fenBefore, move.fen, drop)) return { cls: "book", isBest, missed: false };
    const replyGap = reply && otherReply && reply.uci.slice(2, 4) !== move.uci.slice(2, 4) && !/[+#]$/.test(move.san)
      ? wp(otherReply.cp) - wp(reply.cp) : 0;
    const idea = isBest || drop <= 10 ? moveIdea(fenBefore, move.uci, Chess) : null;
    return {
      isBest,
      // The opponent had just gone wrong, and this move let most of it go
      missed: !isBest && drop > 7.5 && beforeWP >= 65 && afterWP >= 35,
      cls: classifyMove({
        beforeWP, afterWP, isBest, idea,
        gap: second ? beforeWP - wp(second.cp) : 0,
        secondWP: second ? wp(second.cp) : undefined,
        obvious: isObvious(fenBefore, move.uci, previousUci, Chess),
        hardReply: replyGap >= 8,
        onlyReply: replyGap >= 20,
        bestIdea: idea ? moveIdea(fenBefore, best.uci, Chess) : null,
      }),
    };
  }

  /** Bump when the labels, accuracy or game rating change: saved reviews are then labelled again. */
  const LABELS_VERSION = 2;
  /** Labels that no longer exist, still stored with explored moves in saved reviews. */
  const OLD_LABELS = { excellent: "good", book: "good", inaccuracy: "mistake", miss: "mistake" };

  /** Set every label, count, accuracy and game rating of a review from its saved engine lines. */
  function labelReview(result, Chess) {
    const sides = { white: { counts: {}, acc: [] }, black: { counts: {}, acc: [] } };
    let fen = result.start_fen || new Chess().fen();
    result.moves.forEach((move, i) => {
      const last = result.moves[i - 1];
      const before = move.candidates?.length ? move.candidates : last?.engine_lines;
      const side = sides[move.color];
      if (before?.length) {
        const lastSlip = !!last && (last.cls === "mistake" || last.cls === "blunder");
        const { cls, isBest, missed } = labelMove(move, before, fen, last?.uci, Chess, lastSlip);
        const wp = cp => winPercentForSide(cp, move.color === "white");
        const beforeWP = wp(before[0].cp);
        Object.assign(move, { cls, is_best: isBest, missed: missed && lastSlip });
        move.best_uci = isBest ? null : before[0].uci;
        move.best_san = isBest ? null : before[0].san;
        move.move_accuracy = Math.round(moveAccuracyFromWinPercents(beforeWP, wp(move.eval_cp)) * 10) / 10;
        side.acc.push({ acc: move.move_accuracy, beforeWP, plyIndex: i });
      } else {
        move.cls = OLD_LABELS[move.cls] || move.cls;
      }
      side.counts[move.cls] = (side.counts[move.cls] || 0) + 1;
      fen = move.fen;
    });
    const renameLines = list => (list || []).forEach(m => {
      if (Array.isArray(m)) return renameLines(m);
      if (m.quality) m.quality = OLD_LABELS[m.quality] || m.quality;
      renameLines(m.variations);
    });
    renameLines(result.root_variations);
    result.moves.forEach(m => renameLines(m.variations));
    for (const color of ["white", "black"]) {
      const { counts, acc } = sides[color];
      result[`${color}_counts`] = counts;
      if (acc.length) result[`${color}_accuracy`] = gameAccuracyWeighted(acc);
      result[`${color}_moves_rated`] = acc.length;
    }
    // The real name, over the game file's own tag or none at all
    result.opening = global.Openings?.name(result.moves.map(m => m.fen)) || result.opening;
    result.labels = LABELS_VERSION;
    return result;
  }

  /**
   * What a player can take from a game.
   * turn: the move that gave away the most winning chances.
   * habit: the one pattern in this player's mistakes that stands out, or null.
   */
  function insights(moves, color) {
    let turn = null;
    moves.forEach((move, index) => {
      const before = moves[index - 1]?.eval_cp ?? 0;
      const wp = cp => winPercentForSide(cp, move.color === "white");
      const drop = wp(before) - wp(move.eval_cp);
      if ((move.cls === "mistake" || move.cls === "blunder") && drop >= 15 && drop > (turn?.drop || 0))
        turn = { index, move, drop, before: Math.round(wp(before)), after: Math.round(wp(move.eval_cp)) };
    });

    const mine = moves.filter(m => m.color === color);
    const isError = m => m.cls === "mistake" || m.cls === "blunder";
    const errors = mine.filter(isError);
    if (errors.length < 3) return { turn, habit: null };
    const most = Math.ceil(errors.length * 0.6);
    const seconds = text => String(text).split(":").reduce((sum, part) => sum * 60 + parseFloat(part), 0);
    const count = n => (n === errors.length ? `All ${n}` : `${n} of ${errors.length}`);

    const start = Math.max(0, ...mine.filter(m => m.clk).map(m => seconds(m.clk)));
    const low = errors.filter(m => m.clk && seconds(m.clk) < start * 0.1).length;
    if (low >= most) return { turn, habit: `${count(low)} mistakes came with almost no time left. Play the early moves faster to save time for later.` };

    const average = list => list.reduce((sum, m) => sum + m.duration, 0) / list.length;
    const timed = list => list.filter(m => m.duration != null);
    const others = timed(mine.filter(m => !isError(m)));
    if (timed(errors).length === errors.length && others.length >= 5) {
      const [wrong, right] = [average(errors), average(others)];
      if (right >= 4 && wrong <= right * 0.6)
        return { turn, habit: `Mistakes were played in ${Math.max(1, Math.round(wrong))} seconds on average, other moves in ${Math.round(right)}. Take a second look before a quick move.` };
    }
    // A phase is only a pattern when it isn't simply where most of the moves were
    const pieces = m => m.fen.split(" ")[0].replace(/[^nbrqNBRQ]/g, "").length;
    const phases = [
      ["opening", m => m.move_num <= 10, "Look up the main ideas of this opening."],
      ["endgame", m => m.move_num > 10 && pieces(m) <= 6, "Endgame practice would pay off."],
    ];
    for (const [name, inPhase, advice] of phases) {
      const n = errors.filter(inPhase).length;
      if (n >= most && n / errors.length > 1.3 * mine.filter(inPhase).length / mine.length)
        return { turn, habit: `${count(n)} mistakes were in the ${name}. ${advice}` };
    }
    const missed = errors.filter(m => m.missed).length;
    if (missed >= 2) return { turn, habit: `${missed} times the opponent slipped and it wasn't used. After every move, ask what it left undefended.` };
    return { turn, habit: null };
  }

  /**
   * How strong the play in one game was, as a Chess.com rating. An estimate: a single game says little,
   * so it starts from the player's own rating when that is known.
   * The numbers come from 202 rated Chess.com games between players rated 200 to 3000 (December 2026),
   * scored with this file: accuracy is about 83.5 + 0.0023 × rating, and two games in three are within 4.7 of that.
   */
  function gameRating(result, color, ownRating) {
    const accuracy = result[`${color}_accuracy`];
    if (accuracy == null || !(result[`${color}_moves_rated`] >= 10)) return null;
    const own = Number(ownRating);
    const estimate = own >= 100
      ? own + 300 * clamp((accuracy - (83.5 + 0.00235 * own)) / 4.7, -2.5, 2.5)
      : -2314 + 45 * accuracy;
    return Math.round(clamp(estimate, 100, 3200) / 50) * 50;
  }

  /** Legacy CPL bands (kept for server parity / fallback). */
  function classifyCpl(cpl, isBest) {
    if (isBest || cpl <= 5) return "best";
    if (cpl <= 20) return "excellent";
    if (cpl <= 50) return "good";
    if (cpl <= 100) return "inaccuracy";
    if (cpl <= 200) return "mistake";
    return "blunder";
  }

  function calculateAccuracyFromCpls(cpls) {
    if (!cpls.length) return 100;
    const avg = cpls.reduce((a, b) => a + b, 0) / cpls.length;
    return Math.round(clamp(100 * Math.exp(-avg / 400), 0, 100) * 10) / 10;
  }

  /** Drop keys from older review cache generations. */
  function purgeStaleReviewCaches(storage) {
    if (!storage) return;
    const keep = REVIEW_CACHE_PREFIX;
    const toRemove = [];
    for (let i = 0; i < storage.length; i++) {
      const k = storage.key(i);
      if (!k) continue;
      if (k.startsWith("review_") && !k.startsWith(keep)) toRemove.push(k);
    }
    toRemove.forEach((k) => storage.removeItem(k));
  }

  global.ReviewMath = {
    REVIEW_CACHE_PREFIX,
    stmToCp,
    stmCpToWhite,
    cplFromStm,
    cpToWinPercent,
    winPercentForSide,
    moveAccuracyFromWinPercents,
    gameAccuracyFromMoveAccuracies,
    gameAccuracyWeighted,
    LABELS_VERSION,
    exchangeGain,
    PIECE_VAL,
    exchangeGain,
    passTurn,
    MATE_SCORE,
    moveIdea,
    isObvious,
    labelMove,
    labelReview,
    insights,
    gameRating,
    classifyMove,
    classifyCpl,
    calculateAccuracyFromCpls,
    purgeStaleReviewCaches,
  };
})(typeof window !== "undefined" ? window : globalThis);
