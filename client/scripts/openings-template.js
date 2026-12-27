/* ChessNow: which positions are known opening theory, and what the openings are called.
   Made by client/scripts/build-openings.js; don't edit static/js/openings.js by hand.
   Names and moves: https://github.com/lichess-org/chess-openings (CC0), commit __COMMIT__

   Every position on the way to a named opening counts, whatever order the moves came in.
   POSITIONS holds their hashes in order, each as the step from the one before (base 36),
   with ":" and the number of its name where the position has one. */
(function (global) {
  "use strict";

  const NAMES = "__NAMES__";
  const POSITIONS = "__POSITIONS__";
  let book = null; // hash → name, or "" for a position on the way to one

  /** The pieces, whose turn it is and the castling rights. */
  const key = fen => fen.split(" ").slice(0, 3).join(" ");
  /** FNV-1a, 32 bits. The build stops if two positions in the list share one. */
  function hash(text) {
    let h = 0x811c9dc5;
    for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 0x01000193);
    return h >>> 0;
  }
  function find(fen) {
    if (!book) {
      const names = NAMES.split("|");
      let at = 0;
      book = new Map(POSITIONS.split(",").map(entry => {
        const [step, name] = entry.split(":");
        return [at += parseInt(step, 36), name ? names[parseInt(name, 36)] : ""];
      }));
    }
    return book.get(hash(key(fen)));
  }

  global.Openings = {
    key,
    hash,
    /** Is this position in the list? */
    has: fen => find(fen) !== undefined,
    /** The last named opening a game went through, or "". Give it the positions in order. */
    name(fens) {
      for (let i = fens.length - 1; i >= 0; i--) {
        const name = find(fens[i]);
        if (name) return name;
      }
      return "";
    },
  };
})(typeof window !== "undefined" ? window : globalThis);
