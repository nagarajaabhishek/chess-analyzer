/* ═══════════════════════════════════════════════════════
   ChessNow — Explored lines
   Reads and writes the side lines of a game as PGN variations, and moves them
   in and out of a review. No storage, network or screen code here.

   A game's lines are `kids`: kids[p] holds the moves explored after p played
   moves, as nodes { san, kids: [node…] }. The played moves are not in there.
   `notes[p]` are the comments and marks written there, kept word for word.
═══════════════════════════════════════════════════════ */

"use strict";

window.GameLines = (() => {
  const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
  const isEmpty = kids => !kids.some(list => list?.length);

  /** The node for `san` in a list of alternatives, added when missing. */
  function nodeFor(list, san) {
    let node = list.find(n => n.san === san);
    if (!node) list.push(node = { san, kids: [] });
    return node;
  }

  /** Add every line of `from` to `into`. Nothing is ever removed. */
  function mergeList(into, from) {
    (from || []).forEach(n => mergeList(nodeFor(into, n.san).kids, n.kids));
    return into;
  }

  /** Lines recorded for `oldSans`, as they apply to `sans`. Those that no longer fit are left out. */
  function fit(oldSans, kids, sans) {
    let same = 0;
    while (same < sans.length && oldSans[same] === sans[same]) same++;
    const out = sans.map(() => []).concat([[]]);
    const place = (ply, list) => (list || []).forEach(n => {
      // An explored move that was since played: its replies belong to the next position
      if (n.san === sans[ply]) place(ply + 1, n.kids);
      else mergeList(out[ply], [n]);
    });
    for (let p = 0; p <= same; p++) place(p, kids[p]);
    return out;
  }

  const merge = (sans, a, b) => sans.concat("").map((_, p) => mergeList(mergeList([], a[p]), b[p]));

  // ── PGN ─────────────────────────────────────────────
  function moveLabel(ply, san, needsNumber) {
    const n = Math.floor(ply / 2) + 1;
    return (ply % 2 === 0 ? `${n}. ` : needsNumber ? `${n}... ` : "") + san;
  }

  /** One line from a list of alternatives: the first continues, the others are variations. */
  function listToPgn(list, ply) {
    const out = [];
    let needsNumber = true;
    while (list.length) {
      const [first, ...others] = list;
      out.push(moveLabel(ply, first.san, needsNumber));
      others.forEach(n => out.push(`(${listToPgn([n], ply)})`));
      needsNumber = others.length > 0;
      list = first.kids;
      ply++;
    }
    return out.join(" ");
  }

  /** Moves with every explored line, without the result. */
  function toMovetext(sans, kids, notes = []) {
    const out = [...(notes[0] || [])];
    let needsNumber = false;
    sans.forEach((san, ply) => {
      out.push(moveLabel(ply, san, needsNumber), ...(notes[ply + 1] || []));
      const lines = kids[ply] || [];
      lines.forEach(n => out.push(`(${listToPgn([n], ply)})`));
      needsNumber = lines.length > 0 || !!notes[ply + 1]?.length;
    });
    // PGN has no place for lines after the last move, so they go in a comment
    const after = kids[sans.length] || [];
    if (after.length) out.push(`{[%line ${listToPgn(after, sans.length)}]}`);
    return out.join(" ");
  }

  /**
   * Read moves and variations. Returns { sans, kids, notes }, or null when a played move
   * is illegal or the text isn't a game. A variation stops at its first illegal move.
   */
  function parse(text) {
    const tokens = String(text || "").match(/\{[^}]*\}|;[^\n]*|\(|\)|\$\d+|[^\s(){};]+/g) || [];
    const root = { san: null, kids: [] };
    const sans = [];
    const notes = [[]];
    let at = 0;
    let bad = false;

    const readLine = (node, fen, main, depth) => {
      const chess = new Chess(fen);
      let before = null; // the position a "(" goes back to
      let dead = !node;
      if (depth > 200) { bad = true; return; }
      while (at < tokens.length && !bad) {
        const t = tokens[at++];
        if (t === "(") {
          readLine(dead ? null : before?.node, before?.fen || START, false, depth + 1);
        } else if (t === ")") {
          if (main) bad = true;
          return;
        } else if (t[0] === "{") {
          const after = main && t.match(/^\{\s*\[%line\s+([^\]]*)\]\s*\}$/);
          if (after) mergeList(node.kids, parse.from(chess.fen(), after[1]));
          else if (main) notes[sans.length].push(t.replace(/\s+/g, " "));
        } else if (t[0] === "$") {
          if (main) notes[sans.length].push(t);
        } else if (t[0] === ";" || /^(1-0|0-1|1\/2-1\/2|\*|[!?]+)$/.test(t)) {
          continue;
        } else {
          const san = t.replace(/^\d+\.*/, "").replace(/[!?]+$/, "").replace(/0-0-0/, "O-O-O").replace(/0-0/, "O-O");
          if (!san || /^\.+$/.test(san) || dead) continue;
          const fenBefore = chess.fen();
          const move = chess.move(san);
          if (!move) {
            if (main) bad = true;
            dead = true;
            continue;
          }
          before = { node, fen: fenBefore };
          node = nodeFor(node.kids, move.san);
          if (main) { sans.push(move.san); notes.push([]); }
        }
      }
      if (!main) bad = true; // a "(" that was never closed
    };

    readLine(root, START, true, 0);
    if (bad) return null;

    const kids = [];
    let list = root.kids;
    sans.forEach(san => {
      kids.push(list.filter(n => n.san !== san));
      list = list.find(n => n.san === san).kids;
    });
    kids.push(list);
    return { sans, kids, notes };
  }

  /** Alternatives from a position, read from the text of a [%line …] comment. */
  parse.from = (fen, text) => {
    const tokens = text.match(/\(|\)|[^\s()]+/g) || [];
    const top = { kids: [] };
    let at = 0;
    const read = (node, startFen, depth) => {
      const chess = new Chess(startFen);
      let before = null;
      let dead = !node || depth > 200;
      while (at < tokens.length) {
        const t = tokens[at++];
        if (t === ")") return;
        if (t === "(") { read(dead ? null : before?.node, before?.fen || startFen, depth + 1); continue; }
        const san = t.replace(/^\d+\.*/, "").replace(/[!?]+$/, "");
        if (!san || dead) continue;
        const fenBefore = chess.fen();
        const move = chess.move(san);
        if (!move) { dead = true; continue; }
        before = { node, fen: fenBefore };
        node = nodeFor(node.kids, move.san);
      }
    };
    read(top, fen, 0);
    return top.kids;
  };

  /** The same lines give the same text here, whatever order they were explored in. */
  function canonical(kids) {
    const sorted = list => (list || []).map(n => [n.san, sorted(n.kids)])
      .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
    const out = kids.map(sorted);
    return isEmpty(kids) ? "" : JSON.stringify(out);
  }

  // ── Reviews ─────────────────────────────────────────
  // In a review, move.variations holds the lines that continue from that move
  function addReviewLine(list, line) {
    let node = null;
    const seen = [];
    line.forEach(m => {
      node = nodeFor(node ? node.kids : list, m.san);
      seen.push([node, m]);
    });
    seen.forEach(([n, m]) => (m.variations || []).forEach(v => addReviewLine(n.kids, v)));
  }

  /** { sans, kids } of a review result. */
  function fromReview(result) {
    // Tapping an engine line at the end of a game used to append to the played moves
    const extra = result.moves.findIndex(m => m.cls === "variation");
    const played = extra < 0 ? result.moves : result.moves.slice(0, extra);
    const sans = played.map(m => m.san);
    const kids = [[], ...sans.map(() => [])];
    (result.root_variations || []).forEach(v => addReviewLine(kids[0], v));
    played.forEach((m, i) => (m.variations || []).forEach(v => addReviewLine(kids[i + 1], v)));
    if (extra >= 0) addReviewLine(kids[sans.length], result.moves.slice(extra));
    return { sans, kids: fit(sans, kids, sans) };
  }

  function reviewMove(fen, san) {
    const chess = new Chess(fen);
    const mv = chess.move(san);
    if (!mv) return null;
    return {
      move_num: parseInt(fen.split(" ")[5], 10),
      color: mv.color === "b" ? "black" : "white",
      san: mv.san,
      uci: mv.from + mv.to + (mv.promotion || ""),
      fen: chess.fen(),
      eval_cp: 0,
      eval_str: "0.0", // placeholder until the line is opened and scored
      cls: "variation",
      variations: [],
    };
  }

  /** Add lines to a review in place, beside the ones it already has. */
  function addToReview(result, sans, kids) {
    const place = (lines, node, fen) => {
      let line = lines.find(l => l[0]?.san === node.san);
      if (!line) {
        const first = reviewMove(fen, node.san);
        if (!first) return;
        lines.push(line = [first]);
      }
      follow(line, 0, node.kids);
    };
    const follow = (line, i, nodes) => nodes.forEach(n => {
      if (!line[i + 1]) {
        const next = reviewMove(line[i].fen, n.san);
        if (!next) return;
        line.push(next);
      }
      if (line[i + 1].san === n.san) follow(line, i + 1, n.kids);
      else place(line[i].variations || (line[i].variations = []), n, line[i].fen);
    });

    const review = fromReview(result);
    const lines = fit(sans, kids, review.sans);
    if (isEmpty(lines)) return;
    lines.forEach((nodes, p) => nodes.forEach(n => {
      if (p === 0) {
        place(result.root_variations || (result.root_variations = []), n, result.start_fen || START);
      } else {
        const owner = result.moves[p - 1];
        if (result.moves[p]?.cls === "variation" && result.moves[p].san === n.san) follow(result.moves, p, n.kids);
        else place(owner.variations || (owner.variations = []), n, owner.fen);
      }
    }));
  }

  return { isEmpty, fit, merge, toMovetext, parse, canonical, fromReview, addToReview };
})();
