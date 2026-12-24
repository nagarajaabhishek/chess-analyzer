/* ═══════════════════════════════════════════════════════
   ChessNow — Club games
   Record over-the-board games with the engine off, keep them on this device,
   and open the normal review only when analysis is switched on.
   Loaded before app.js; uses its helpers ($, escapeHtml, showView…) at call time.
═══════════════════════════════════════════════════════ */

"use strict";

window.ClubGames = (() => {
  const RESULTS = ["*", "1-0", "0-1", "1/2-1/2"];
  const WEB_PREFIX = "chessnow_club_";
  const OPEN_KEY = "chessnow_open_club_game"; // reopened after a refresh
  const FOLDER = "games";

  // ── Storage ─────────────────────────────────────────
  // One PGN file per game: in the app's Documents folder on iPhone (visible in the
  // Files app), in localStorage in a browser.
  const nativePlugin = name =>
    window.Capacitor?.isNativePlatform?.() ? window.Capacitor.Plugins?.[name] : null;
  const files = () => nativePlugin("Filesystem");
  const fileOptions = id => ({ path: `${FOLDER}/${id}.pgn`, directory: "DOCUMENTS" });

  const store = {
    async write(id, text) {
      if (files()) {
        await files().writeFile({ ...fileOptions(id), data: text, encoding: "utf8", recursive: true });
      } else {
        localStorage.setItem(WEB_PREFIX + id, text);
      }
    },
    async read(id) {
      if (files()) return (await files().readFile({ ...fileOptions(id), encoding: "utf8" })).data;
      return localStorage.getItem(WEB_PREFIX + id);
    },
    async remove(id) {
      if (files()) await files().deleteFile(fileOptions(id));
      else localStorage.removeItem(WEB_PREFIX + id);
    },
    async ids() {
      if (!files()) {
        return Object.keys(localStorage)
          .filter(k => k.startsWith(WEB_PREFIX)).map(k => k.slice(WEB_PREFIX.length));
      }
      await files().mkdir({ path: FOLDER, directory: "DOCUMENTS", recursive: true }).catch(() => {}); // already there
      const { files: found } = await files().readdir({ path: FOLDER, directory: "DOCUMENTS" });
      return found.map(f => f.name || f).filter(n => n.endsWith(".pgn")).map(n => n.slice(0, -4));
    },
  };

  // ── PGN <-> game ────────────────────────────────────
  // PGN tags are one line in double quotes; swap what would break them for look-alikes
  const cleanTag = s => String(s || "").replace(/"/g, "'").replace(/\[/g, "(").replace(/\]/g, ")")
    .replace(/[\\\s]+/g, " ").trim();
  const today = () => {
    const d = new Date();
    return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, "0")).join("-");
  };

  function toPgn(game, { internal = false } = {}) {
    const tags = {
      Event: cleanTag(game.event) || "?",
      Site: "?",
      Date: (game.date || "????-??-??").replace(/-/g, "."),
      Round: "?",
      White: cleanTag(game.white) || "White",
      Black: cleanTag(game.black) || "Black",
      Result: game.result,
    };
    if (game.description) tags.Description = cleanTag(game.description);
    if (internal) {
      tags.ChessNowAnalysis = game.analysis ? "on" : "off";
      tags.ChessNowBoard = game.board;
    }
    const chess = new Chess();
    game.sans.forEach(san => chess.move(san));
    const head = Object.entries(tags).map(([k, v]) => `[${k} "${v}"]`).join("\n");
    return `${head}\n\n${[chess.pgn(), game.result].filter(Boolean).join(" ")}\n`;
  }

  function fromPgn(id, text) {
    const tags = {};
    const body = String(text || "").replace(/^\s*\[(\w+)\s+"(.*)"\]\s*$/gm, (_, k, v) => { tags[k] = v; return ""; }).trim();
    const known = v => (v && !/^\?/.test(v) ? v : "");
    const chess = new Chess();
    const hasMoves = /\d+\./.test(body);
    return {
      id,
      damaged: !text || (hasMoves && !chess.load_pgn(body)),
      white: tags.White || "White",
      black: tags.Black || "Black",
      event: known(tags.Event),
      description: tags.Description || "",
      date: known(tags.Date).replace(/\./g, "-"),
      result: RESULTS.includes(tags.Result) ? tags.Result : "*",
      analysis: tags.ChessNowAnalysis === "on",
      board: tags.ChessNowBoard === "black" ? "black" : "white",
      sans: chess.history(),
    };
  }

  // ── Explored lines ──────────────────────────────────
  // Kept per game, apart from the cached reviews: those are cleared when the engine changes
  const LINES_PREFIX = "chessnow_lines_";
  const reviewKeys = prefix => Object.keys(localStorage)
    .filter(k => k.startsWith(ReviewMath.REVIEW_CACHE_PREFIX + prefix));

  const readLines = id => {
    const text = localStorage.getItem(LINES_PREFIX + id);
    return text === null ? null : GameLines.parse(text);
  };

  /** Every line known for a game, as it applies to `sans`. */
  function linesFor(id, sans) {
    const saved = readLines(id);
    if (saved) return GameLines.fit(saved.sans, saved.kids, sans);
    // Games reviewed before lines had their own record
    let kids = sans.map(() => []).concat([[]]);
    reviewKeys(`${reviewPrefix(id)}${hash(sans.join(" "))}_`).forEach(k => {
      try {
        const old = GameLines.fromReview(JSON.parse(localStorage.getItem(k)));
        kids = GameLines.merge(sans, kids, GameLines.fit(old.sans, old.kids, sans));
      } catch (err) { console.warn("Skipped an unreadable review", k, err); }
    });
    return kids;
  }

  /** Save the lines explored in a review of a recorded game. */
  function keepLines(reviewed, result) {
    const id = reviewed?.club_id;
    if (!id || !result?.moves) return;
    const now = GameLines.fromReview(result);
    const saved = readLines(id) || { sans: now.sans, kids: linesFor(id, now.sans) };
    // After an undo the record can cover more moves than the review: keep those too
    const longer = now.sans.every((san, i) => saved.sans[i] === san) ? saved.sans : now.sans;
    const kids = GameLines.merge(longer,
      GameLines.fit(saved.sans, saved.kids, longer), GameLines.fit(now.sans, now.kids, longer));
    if (GameLines.isEmpty(kids)) return;
    const text = GameLines.toMovetext(longer, kids);
    if (text === localStorage.getItem(LINES_PREFIX + id)) return;
    try {
      localStorage.setItem(LINES_PREFIX + id, text);
    } catch (err) {
      console.warn("Could not save the explored lines (storage full?)", err);
    }
  }

  /** Put the saved lines into a review that is about to be shown. */
  function addLines(reviewed, result) {
    if (!reviewed?.club_id || !result?.moves) return;
    const { sans } = GameLines.fromReview(result);
    GameLines.addToReview(result, sans, linesFor(reviewed.club_id, sans));
  }

  // ── Copies for backup (used by drive-backup.js) ─────
  const DELETED_KEY = "chessnow_deleted_games";
  const deletedIds = () => JSON.parse(localStorage.getItem(DELETED_KEY) || "[]");
  const setDeleted = (id, deleted) => {
    const ids = deletedIds().filter(x => x !== id);
    localStorage.setItem(DELETED_KEY, JSON.stringify(deleted ? [...ids, id] : ids));
  };

  /** A 53-bit fingerprint: enough to notice that a game changed. */
  function fingerprint(text) {
    let a = 0xdeadbeef, b = 0x41c6ce57;
    for (let i = 0; i < text.length; i++) {
      const c = text.charCodeAt(i);
      a = Math.imul(a ^ c, 2654435761);
      b = Math.imul(b ^ c, 1597334677);
    }
    a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
    b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
    return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
  }

  // View settings and the ID don't make a game "changed"
  const NOT_COMPARED = ["ChessNowId", "ChessNowAnalysis", "ChessNowBoard"];

  /** Read a game's PGN with all its tags, lines and comments. `damaged` when it can't be read. */
  function readCopy(text) {
    const tags = {};
    const body = String(text || "").replace(/^\uFEFF/, "")
      .replace(/^\s*\[(\w+)\s+"(.*)"\]\s*$/gm, (_, k, v) => { tags[k] = v; return ""; });
    const label = `${tags.White || "White"} vs ${tags.Black || "Black"}`;
    let read = null;
    try { read = GameLines.parse(body); } catch (err) { console.warn("Unreadable game", label, err); }
    // Without tags or moves it isn't a game; one from a set-up position can't be replayed
    if (!read || tags.FEN || !(Object.keys(tags).length || read.sans.length)) return { damaged: true, label };
    return { damaged: false, label, tags, ...read };
  }

  const writeTags = tags => Object.entries(tags).map(([k, v]) => `[${k} "${v}"]`).join("\n");
  const withResult = (moves, tags) => [moves, RESULTS.includes(tags.Result) ? tags.Result : "*"].filter(Boolean).join(" ");
  const copyKey = c => fingerprint(JSON.stringify([
    Object.entries(c.tags).filter(([k]) => !NOT_COMPARED.includes(k)).sort((a, b) => (a[0] < b[0] ? -1 : 1)),
    c.sans, c.notes, GameLines.canonical(c.kids),
  ]));

  /** The saved game as it goes into a backup; null when there is no such game. */
  async function snapshot(id) {
    const text = await store.read(id).catch(() => null);
    if (text === null || text === undefined) return null;
    const copy = readCopy(text);
    if (copy.damaged) return { id, damaged: true, label: copy.label };
    copy.kids = GameLines.merge(copy.sans, copy.kids, linesFor(id, copy.sans));
    const date = (copy.tags.Date || "").replace(/\./g, "-");
    return {
      id, damaged: false, label: copy.label, key: copyKey(copy),
      name: `${copy.label} ${/^\d/.test(date) ? date : ""}`.replace(/[\\/:*?"<>|\x00-\x1f]+/g, " ").trim() + ".pgn",
      text: `${writeTags({ ...copy.tags, ChessNowId: id })}\n\n${withResult(GameLines.toMovetext(copy.sans, copy.kids, copy.notes), copy.tags)}\n`,
    };
  }

  /** Read a backup file. */
  function readBackup(text) {
    const copy = readCopy(text);
    if (copy.damaged) return copy;
    const { ChessNowId: taggedId, ...tags } = copy.tags;
    const local = `${writeTags(tags)}\n\n${withResult(GameLines.toMovetext(copy.sans, [], copy.notes), tags)}\n`;
    if (fromPgn("", local).damaged) return { damaged: true, label: copy.label };
    return {
      damaged: false, label: copy.label, key: copyKey(copy), taggedId, local,
      lines: GameLines.isEmpty(copy.kids) ? null : GameLines.toMovetext(copy.sans, copy.kids),
    };
  }

  /** Run after any save in progress, without letting a failure block later saves. */
  function queued(work) {
    const done = saving.then(work);
    saving = done.catch(() => {});
    return done;
  }

  /** Close every open copy of a game, so a later move can't save the old version again. */
  function forget(id) {
    if (readLastReview()?.game.club_id === id) localStorage.removeItem(LAST_REVIEW_KEY);
    if (state.currentGame?.club_id === id) {
      state.currentGame = state.result = null;
      sessionStorage.removeItem(ACTIVE_REVIEW_KEY);
    }
    if (game?.id === id) game = null;
  }

  /**
   * Save a backup over game `id`, but only if the game here still has the key we
   * compared (null: no such game). Returns false, changing nothing, if it doesn't.
   */
  const restoreCopy = (id, backup, expectedKey) => queued(async () => {
    const now = await snapshot(id);
    if ((now ? now.key : null) !== expectedKey) return false;
    const oldLines = localStorage.getItem(LINES_PREFIX + id);
    const putLines = text => (text === null ? localStorage.removeItem(LINES_PREFIX + id) : localStorage.setItem(LINES_PREFIX + id, text));
    try {
      putLines(backup.lines);
      await store.write(id, backup.local);
    } catch (err) {
      putLines(oldLines);
      throw err;
    }
    forget(id);
    setDeleted(id, false);
    return true;
  });

  /** Copy a game, its lines and its reviews to a new ID. The original stays. */
  const copyGame = (id, newId) => queued(async () => {
    const text = await store.read(id);
    const lines = GameLines.toMovetext(fromPgn(id, text).sans, linesFor(id, fromPgn(id, text).sans));
    localStorage.setItem(LINES_PREFIX + newId, lines);
    try {
      await store.write(newId, text);
    } catch (err) {
      localStorage.removeItem(LINES_PREFIX + newId);
      throw err;
    }
    const start = ReviewMath.REVIEW_CACHE_PREFIX;
    try {
      reviewKeys(reviewPrefix(id)).forEach(k => {
        const rest = k.slice((start + reviewPrefix(id)).length);
        const review = JSON.parse(localStorage.getItem(k));
        if (review.game_id) review.game_id = review.game_id.replace(reviewPrefix(id), reviewPrefix(newId));
        localStorage.setItem(start + reviewPrefix(newId) + rest, JSON.stringify(review));
      });
    } catch (_) { /* out of space: a review can be run again */ }
    if (localStorage.getItem(OPEN_KEY) === id) localStorage.setItem(OPEN_KEY, newId);
  });

  /** Remove a game from this device with everything kept beside it. */
  async function dropGame(id) {
    await store.remove(id);
    reviewKeys(reviewPrefix(id)).forEach(k => localStorage.removeItem(k));
    localStorage.removeItem(LINES_PREFIX + id);
    if (localStorage.getItem(OPEN_KEY) === id) localStorage.removeItem(OPEN_KEY);
    forget(id);
  }

  const backup = {
    ids: () => saving.then(() => store.ids()),
    snapshot, readBackup, deletedIds, copyGame,
    restore: restoreCopy,
    drop: id => queued(() => dropGame(id)),
  };

  // ── Recording ───────────────────────────────────────
  let game = null;      // the open game
  let ply = 0;          // moves shown on the board; < sans.length while looking back
  let chess = null;     // position at `ply`
  let board = null;
  let selected = null;
  let ignoreTap = null; // { square, until } — the click that follows a same-square drag
  let saving = Promise.resolve();
  let list = [];

  function save() {
    const { id } = game;
    const text = toPgn(game, { internal: true });
    // One at a time, so an older write can never land on top of a newer one
    saving = saving.then(() => store.write(id, text)).then(
      () => showSaveState("Saved on this device"),
      err => {
        console.error("Saving the game failed", err);
        showSaveState("Not saved. Export this game now so you don't lose it.", true);
      }
    );
    return saving;
  }

  function showSaveState(text, failed = false) {
    const el = $("rec-save-state");
    el.textContent = text;
    el.classList.toggle("is-error", failed);
  }

  const atEnd = () => ply === game.sans.length;

  function goTo(n) {
    ply = Math.max(0, Math.min(n, game.sans.length));
    chess = new Chess();
    for (let i = 0; i < ply; i++) chess.move(game.sans[i]);
    selected = null;
    render();
  }

  function afterMove() {
    const history = chess.history();
    game.sans = history;
    ply = history.length;
    if (chess.in_checkmate()) game.result = chess.turn() === "w" ? "0-1" : "1-0";
    else if (chess.in_stalemate() || chess.insufficient_material()) game.result = "1/2-1/2";
    save();
    render();
  }

  /** Play from→to; false when illegal. A promotion waits for the piece picker. */
  function play(from, to) {
    if (!atEnd() || !chess.moves({ square: from, verbose: true }).some(m => m.to === to)) return false;
    selected = null;
    if (isPromotionMove(chess, from, to)) {
      const fen = chess.fen();
      askPromotion(chess.turn()).then(piece => {
        if (!piece || chess.fen() !== fen) { render(); return; }
        chess.move({ from, to, promotion: piece });
        afterMove();
      });
      return false; // the pawn waits on its square until a piece is chosen
    }
    return !!chess.move({ from, to });
  }

  const ownPiece = square => atEnd() && chess.get(square)?.color === chess.turn();

  function tapSquare(square) {
    const ignore = ignoreTap;
    ignoreTap = null;
    if (ignore && ignore.square === square && Date.now() < ignore.until) return;
    const from = selected;
    if (from && from !== square && play(from, square)) { afterMove(); return; }
    selected = from !== square && ownPiece(square) ? square : null;
    markSquares();
  }

  function markSquares() {
    const root = $("record-board");
    root.querySelectorAll(".legal-move, .legal-capture, .legal-origin, .rec-last")
      .forEach(el => el.classList.remove("legal-move", "legal-capture", "legal-origin", "rec-last"));
    const sq = s => root.querySelector(`.square-${s}`);
    const last = chess.history({ verbose: true }).pop();
    if (last) [last.from, last.to].forEach(s => sq(s)?.classList.add("rec-last"));
    if (!selected) return;
    sq(selected)?.classList.add("legal-origin");
    chess.moves({ square: selected, verbose: true })
      .forEach(m => sq(m.to)?.classList.add(m.captured ? "legal-capture" : "legal-move"));
  }

  function buildBoard() {
    if (board) board.destroy();
    const el = $("record-board");
    board = Chessboard("record-board", {
      position: chess.fen(),
      orientation: game.board,
      pieceTheme: p => `/pieces/${p}.svg`,
      draggable: true,
      onDragStart: source => {
        if (!ownPiece(source)) return false;
        selected = source;
        markSquares();
        return true;
      },
      onDrop: (source, target) => {
        if (source !== target && play(source, target)) return undefined;
        if (source === target) ignoreTap = { square: source, until: Date.now() + 350 };
        return "snapback";
      },
      onSnapEnd: () => { if (chess.history().length !== game.sans.length) afterMove(); },
    });
    bindTouchDragging(el, tapSquare);
    if (!el.dataset.tapBound) {
      el.dataset.tapBound = "1";
      el.addEventListener("click", e => {
        const square = squareFromBoardEventTarget(e.target);
        if (square) tapSquare(square);
      });
    }
  }

  function statusText() {
    if (!atEnd()) return `Looking back at move ${Math.ceil(ply / 2)}. Go to the last move to keep recording.`;
    if (chess.in_checkmate()) return "Checkmate";
    if (chess.in_draw()) return "Draw";
    if (game.result !== "*") return `Result: ${game.result}`;
    return `Move ${Math.floor(ply / 2) + 1}, ${chess.turn() === "w" ? "White" : "Black"} to play`;
  }

  function render() {
    board.position(chess.fen(), false);
    markSquares();
    $("rec-title").textContent = `${game.white} vs ${game.black}`;
    $("rec-sub").textContent = [game.event, game.date, game.description].filter(Boolean).join(" · ");
    $("rec-status").textContent = statusText();
    $("rec-result").value = game.result;
    $("rec-analysis").checked = game.analysis;
    $("rec-analysis").disabled = !game.sans.length;

    const moves = $("rec-moves");
    moves.innerHTML = game.sans.length ? game.sans.map((san, i) =>
      (i % 2 ? "" : `<span class="rec-num">${i / 2 + 1}.</span>`) +
      `<button type="button" class="rec-move${i + 1 === ply ? " active" : ""}" data-ply="${i + 1}">${escapeHtml(san)}</button>`
    ).join("") : `<span class="rec-empty">Play the first move on the board.</span>`;
    // Scroll the list only — scrollIntoView() would drag the page along
    const active = moves.querySelector(".active");
    if (active) moves.scrollTop = active.offsetTop - moves.clientHeight / 2;

    $("rec-first").disabled = $("rec-prev").disabled = ply === 0;
    $("rec-next").disabled = $("rec-last").disabled = atEnd();
    $("rec-undo").disabled = !game.sans.length;
    $("rec-undo").textContent = atEnd() ? "Undo" : "Undo to here";
  }

  function undo() {
    if (atEnd()) chess.undo();
    else if (!window.confirm(`Delete every move after move ${Math.ceil(ply / 2)}?`)) return;
    game.result = "*";
    game.sans = chess.history();
    ply = game.sans.length;
    selected = null;
    save();
    render();
  }

  // ── Analysis on / off ───────────────────────────────
  function hash(text) {
    let h = 5381;
    for (const c of text) h = (h * 33 + c.charCodeAt(0)) >>> 0;
    return h.toString(36);
  }
  const reviewPrefix = id => `club_${id}_`;

  function openReview() {
    const pgn = toPgn(game);
    const reviewed = gameFromPgn(pgn);
    // The moves are part of the id: a corrected game must not reopen its old review
    reviewed.id = reviewed.url = reviewPrefix(game.id) + hash(game.sans.join(" "));
    reviewed.club_id = game.id;
    reviewed.opening = game.event || "Club game";
    reviewed.player_color = game.board === "black" ? "Black" : "White";
    state.games = state.games || [];
    startAnalysis(reviewed);
  }

  async function setAnalysis(on) {
    game.analysis = on;
    await save();
    if (on) openReview();
  }

  /** From the review back to the plain scoresheet. */
  async function turnAnalysisOff(id) {
    if (game?.id !== id) {
      const text = await store.read(id).catch(() => null);
      if (!text) { window.location.hash = "my-games"; return; } // deleted meanwhile
      game = fromPgn(id, text);
    }
    game.analysis = false;
    await save();
    localStorage.setItem(OPEN_KEY, id);
    window.location.hash = "record";
  }

  // ── Details form ────────────────────────────────────
  let editing = false;

  function showForm(edit) {
    editing = edit;
    $("rec-form-title").textContent = edit ? "Game details" : "New game";
    $("rec-form-submit").textContent = edit ? "Save details" : "Start game";
    $("rec-white").value = edit ? game.white : "";
    $("rec-black").value = edit ? game.black : "";
    $("rec-event").value = edit ? game.event : "";
    $("rec-date").value = edit ? game.date : today();
    $("rec-description").value = edit ? game.description : "";
    $("rec-form").classList.remove("hidden");
    $("rec-game").classList.add("hidden");
  }

  function submitForm() {
    if (!editing) {
      game = {
        id: `${today()}-${Date.now().toString(36)}`,
        result: "*", analysis: false, board: "white", sans: [],
      };
    }
    game.white = cleanTag($("rec-white").value) || "White";
    game.black = cleanTag($("rec-black").value) || "Black";
    game.event = cleanTag($("rec-event").value);
    game.date = $("rec-date").value;
    game.description = cleanTag($("rec-description").value);
    localStorage.setItem(OPEN_KEY, game.id);
    save();
    showGame();
  }

  function showGame() {
    $("rec-form").classList.add("hidden");
    $("rec-game").classList.remove("hidden"); // must be visible before the board measures itself
    chess = new Chess();
    buildBoard();
    goTo(game.sans.length);
  }

  // ── Screens ─────────────────────────────────────────
  function newGame() {
    game = null;
    localStorage.removeItem(OPEN_KEY);
    if (window.location.hash === "#record") showRecord();
    else window.location.hash = "record";
  }

  async function showRecord() {
    showView("view-record");
    window.scrollTo(0, 0);
    const id = localStorage.getItem(OPEN_KEY);
    if (id && game?.id !== id) {
      const text = await store.read(id).catch(() => null);
      game = text ? fromPgn(id, text) : null;
    }
    if (window.location.hash !== "#record") return; // moved on while loading
    if (id && game && !game.damaged) showGame();
    else showForm(false);
  }

  async function open(id) {
    await saving;
    game = fromPgn(id, await store.read(id));
    localStorage.setItem(OPEN_KEY, id);
    if (game.analysis && game.sans.length) openReview();
    else window.location.hash = "record";
  }

  async function showList() {
    showView("view-my-games");
    window.scrollTo(0, 0);
    await refreshList();
  }

  async function refreshList() {
    await saving;
    $("my-games-where").textContent = files()
      ? "Saved on this iPhone. Also in the Files app under On My iPhone, ChessNow, games."
      : "Saved in this browser on this device. Clearing site data deletes them.";
    try {
      const ids = await store.ids();
      list = await Promise.all(ids.map(async id => fromPgn(id, await store.read(id).catch(() => null))));
      list.sort((a, b) => b.date.localeCompare(a.date) || b.id.localeCompare(a.id));
      renderList();
      window.DriveBackup?.show();
    } catch (err) {
      console.error("Reading saved games failed", err);
      $("my-games-list").innerHTML = `<p class="inline-error">Your saved games couldn't be read. Close the app and try again.</p>`;
    }
  }

  function renderList() {
    const query = $("my-games-search").value.trim().toLowerCase();
    const shown = list.filter(g => `${g.white} ${g.black} ${g.event} ${g.date} ${g.description}`.toLowerCase().includes(query));
    $("my-games-export").disabled = !list.some(g => !g.damaged);
    $("my-games-list").innerHTML = shown.map(g => {
      const moves = Math.ceil(g.sans.length / 2);
      const info = g.damaged ? "This file can't be read" : [
        g.date, g.result === "*" ? "Unfinished" : g.result,
        `${moves} ${moves === 1 ? "move" : "moves"}`, g.event,
      ].filter(Boolean).join(" · ");
      const id = escapeHtml(g.id);
      const names = escapeHtml(`${g.white} vs ${g.black}`);
      return `<div class="my-game">
        <button type="button" class="my-game-open" data-open="${id}" ${g.damaged ? "disabled" : ""}>
          <strong>${names}</strong><span>${escapeHtml(info)}</span>
          ${g.description ? `<span>${escapeHtml(g.description)}</span>` : ""}
        </button>
        <button type="button" class="btn-ghost btn-small" data-delete="${id}" aria-label="Delete ${names}">Delete</button>
      </div>`;
    }).join("") || `<p class="rec-empty">${list.length ? "No games match your search." : "No saved games yet."}</p>`;
  }

  async function remove(id) {
    const g = list.find(x => x.id === id);
    if (!g || !window.confirm(
      `Delete ${g.white} vs ${g.black}? This can't be undone.${window.DriveBackup?.hasCopy(id) ? " Its copy in Google Drive stays." : ""}`
    )) return;
    try {
      await queued(() => dropGame(id));
    } catch (err) {
      console.error("Deleting the game failed", err);
      window.alert("That game couldn't be deleted.");
      return;
    }
    setDeleted(id, true); // so a restore from Drive asks before bringing it back
    list = list.filter(x => x.id !== id);
    renderList();
    window.DriveBackup?.show();
  }

  const fileName = g => `${g.white} vs ${g.black} ${g.date}`.replace(/[^\w\- ]+/g, "").trim().replace(/\s+/g, "-") + ".pgn";

  function init() {
    $("btn-home-record").addEventListener("click", newGame);
    $("my-games-new").addEventListener("click", newGame);
    $("my-games-search").addEventListener("input", renderList);
    $("my-games-export").addEventListener("click", () => sharePgnFile(
      list.filter(g => !g.damaged).map(g => toPgn(g)).join("\n"), `ChessNow-games-${today()}.pgn`
    ));
    $("my-games-list").addEventListener("click", e => {
      const btn = e.target.closest("button");
      if (btn?.dataset.open) open(btn.dataset.open);
      else if (btn?.dataset.delete) remove(btn.dataset.delete);
    });

    $("rec-form").addEventListener("submit", e => { e.preventDefault(); submitForm(); });
    $("rec-form-cancel").addEventListener("click", () => {
      if (editing) showGame();
      else window.location.hash = "my-games";
    });
    $("rec-back").addEventListener("click", () => { window.location.hash = "my-games"; });
    $("rec-edit").addEventListener("click", () => showForm(true));
    $("rec-moves").addEventListener("click", e => {
      const btn = e.target.closest("[data-ply]");
      if (btn) goTo(Number(btn.dataset.ply));
    });
    $("rec-first").addEventListener("click", () => goTo(0));
    $("rec-prev").addEventListener("click", () => goTo(ply - 1));
    $("rec-next").addEventListener("click", () => goTo(ply + 1));
    $("rec-last").addEventListener("click", () => goTo(game.sans.length));
    $("rec-undo").addEventListener("click", undo);
    $("rec-flip").addEventListener("click", () => {
      game.board = game.board === "white" ? "black" : "white";
      board.orientation(game.board);
      save();
      render();
    });
    $("rec-result").addEventListener("change", e => { game.result = e.target.value; save(); render(); });
    $("rec-analysis").addEventListener("change", e => setAnalysis(e.target.checked));
    $("rec-share").addEventListener("click", () =>
      openShareSheet({ pgn: toPgn(game), fen: chess.fen(), filename: fileName(game) }));
    window.addEventListener("resize", () => {
      if (board && window.location.hash === "#record" && !$("rec-game").classList.contains("hidden")) {
        board.resize();
        markSquares();
      }
    });
  }

  const count = async () => (await store.ids()).length;

  return { init, count, showRecord, showList, refreshList, turnAnalysisOff, toPgn, fromPgn, keepLines, addLines, backup };
})();
