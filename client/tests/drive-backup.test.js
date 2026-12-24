// Run with: npm test (from client/). Google Drive is faked; nothing here uses the network.
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const crypto = require("node:crypto");

const JS = path.join(__dirname, "../static/js");
const source = f => fs.readFileSync(path.join(JS, f), "utf8");
const SCRIPTS = ["vendor/chess.min.js", "review-math.js", "game-lines.js", "club-games.js", "drive-backup.js"]
  .map(f => new vm.Script(source(f), { filename: f }));

/** A device: its own storage and its own copy of the app's scripts. */
function device() {
  const data = new Map();
  let room = Infinity;
  const methods = {
    getItem: k => (data.has(k) ? data.get(k) : null),
    setItem(k, v) {
      if (String(v).length > room) throw Object.assign(new Error("full"), { name: "QuotaExceededError" });
      data.set(k, String(v));
    },
    removeItem: k => { data.delete(k); },
    key: i => [...data.keys()][i],
  };
  const localStorage = new Proxy(methods, {
    get: (t, k) => (k === "length" ? data.size : t[k]),
    ownKeys: () => [...data.keys()],
    getOwnPropertyDescriptor: () => ({ enumerable: true, configurable: true }),
  });
  const quiet = { ...console, warn() {}, error() {} };
  const context = vm.createContext({
    localStorage, sessionStorage: { removeItem() {} }, console: quiet, setTimeout, URLSearchParams,
    state: {}, LAST_REVIEW_KEY: "last", ACTIVE_REVIEW_KEY: "active",
    readLastReview: () => JSON.parse(methods.getItem("last") || "null"),
  });
  context.window = context;
  SCRIPTS.forEach(s => s.runInContext(context));
  const { ClubGames, GameLines, DriveBackup } = context;
  return {
    ClubGames, GameLines, DriveBackup, data, state: context.state,
    fill: size => { room = size; },
    put: (id, moves, tags = {}) => data.set(`chessnow_club_${id}`, pgn(moves, tags)),
    text: id => data.get(`chessnow_club_${id}`),
    ids: () => [...data.keys()].filter(k => k.startsWith("chessnow_club_")).map(k => k.slice(14)).sort(),
    lines: (id, moves) => data.set(`chessnow_lines_${id}`, moves),
    engine: drive => DriveBackup.createEngine({ games: ClubGames.backup, drive }),
  };
}

const pgn = (moves, tags = {}) => Object.entries({
  Event: "Club night", Site: "?", Date: "2026.12.20", Round: "?", White: "Asha Rao", Black: "Ben Cole", Result: "*",
  ChessNowAnalysis: "off", ChessNowBoard: "white", ...tags,
}).map(([k, v]) => `[${k} "${v}"]`).join("\n") + `\n\n${moves} ${tags.Result || "*"}\n`;

/** One Google account's ChessNow folder. */
function fakeDrive(folderId = "folder") {
  const files = new Map();
  let n = 0;
  let made = false;
  const md5 = t => crypto.createHash("md5").update(t).digest("hex");
  const file = f => ({ fileId: f.id, md5: md5(f.text), modified: f.modified, size: f.text.length, gameId: f.gameId });
  const drive = {
    files, before: {}, log: [],
    put(gameId, text, id = `f${++n}`) {
      made = true;
      files.set(id, { id, gameId, text, modified: `2026-12-24T00:00:${String(++n).padStart(2, "0")}Z` });
      return id;
    },
    texts: () => [...files.values()].map(f => f.text),
    async step(name, arg) { drive.log.push(name); await drive.before[name]?.(arg); },
    async folder(create) { if (!made && !create) return null; made = true; return folderId; },
    async list() { await drive.step("list"); return [...files.values()].filter(f => !f.trashed).map(file); },
    async read(id) { await drive.step("read", id); return files.get(id).text; },
    async stat(id) { await drive.step("stat", id); const f = files.get(id); return f && !f.trashed ? file(f) : null; },
    async create(_, snap) {
      await drive.step("create", snap);
      const id = drive.put(snap.id, snap.text);
      await drive.step("created", snap);
      return file(files.get(id));
    },
    async update(id, snap) { await drive.step("update", snap); drive.put(snap.id, snap.text, id); return file(files.get(id)); },
  };
  return drive;
}

const plain = x => JSON.parse(JSON.stringify(x));
const kindsOf = plan => plain(plan.items.map(i => i.kind).sort());
async function restoreAll(engine, options) {
  const plan = await engine.planRestore();
  return { plan, ...(await engine.restore(plan, options)) };
}
/** Two devices holding the same backed-up game "g1". */
async function pair(moves = "1. e4 e5 2. Nf3") {
  const drive = fakeDrive();
  const a = device(), b = device();
  a.put("g1", moves);
  await a.engine(drive).backUp();
  await restoreAll(b.engine(drive));
  assert.deepEqual(b.ids(), ["g1"]);
  return { drive, a, b };
}

// ── Lines and PGN ─────────────────────────────────────
test("lines survive a round trip, nested and after the last move", () => {
  const { GameLines: L } = device();
  const text = "1. e4 (1. d4 d5 (1... Nf6 2. c4) 2. c4) 1... e5 2. Nf3 (2. f4 exf4) {[%line 2... Nc6 (2... d6 3. d4) 3. Bb5]}";
  const read = L.parse(text);
  assert.deepEqual(plain(read.sans), ["e4", "e5", "Nf3"]);
  assert.equal(L.toMovetext(read.sans, read.kids, read.notes), text);
});

test("the order lines were explored in doesn't count as a change", () => {
  const { GameLines: L } = device();
  const key = t => L.canonical(L.parse(t).kids);
  assert.equal(key("1. e4 (1. d4) (1. c4) 1... e5"), key("1. e4 (1. c4) (1. d4) 1... e5"));
  assert.notEqual(key("1. e4 (1. d4) 1... e5"), key("1. e4 (1. c4) 1... e5"));
});

test("reading a PGN: comments kept, bad variations cut short, bad games refused", () => {
  const { GameLines: L } = device();
  const read = L.parse("1. e4 {[%clk 0:05:00]} $1 (1. d4 Ke4 d5) 1... e5 1-0");
  assert.equal(L.toMovetext(read.sans, read.kids, read.notes), "1. e4 {[%clk 0:05:00]} $1 (1. d4) 1... e5");
  assert.equal(L.parse("1. e4 e5 2. Ke4"), null);
  assert.equal(L.parse("1. e4 (1. d4"), null);
  assert.equal(L.parse("1. e4 )"), null);
});

test("lines go into a review and come back out, beside the ones already there", () => {
  const { GameLines: L } = device();
  const move = (san, fen, cls = "best") => ({ san, fen, cls, variations: [] });
  const review = () => ({ moves: [
    move("e4", "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"),
    move("e5", "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"),
  ] });
  const read = L.parse("1. e4 (1. d4 d5 2. c4) 1... e5 (1... c5 2. Nf3) {[%line 2. Nf3 Nc6]}");
  const r = review();
  L.addToReview(r, read.sans, read.kids);
  L.addToReview(r, read.sans, read.kids); // twice changes nothing
  const more = L.parse("1. e4 (1. d4 Nf6) 1... e5");
  L.addToReview(r, more.sans, more.kids);
  assert.deepEqual(r.moves.map(m => m.san), ["e4", "e5"]);
  const out = L.fromReview(r);
  assert.equal(L.toMovetext(out.sans, out.kids), "1. e4 (1. d4 d5 (1... Nf6) 2. c4) 1... e5 (1... c5 2. Nf3) {[%line 2. Nf3 Nc6]}");
  // Old reviews hold engine lines tapped after the last move among the played moves
  const old = review();
  old.moves.push(move("Nf3", "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2", "variation"));
  const read2 = L.fromReview(old);
  assert.equal(L.toMovetext(read2.sans, read2.kids), "1. e4 e5 {[%line 2. Nf3]}");
});

test("exploring a line saves it apart from the review; undo and correction keep what fits", async () => {
  const d = device();
  d.put("g1", "1. e4 e5 2. Nf3 Nc6");
  const { ClubGames } = d;
  d.lines("g1", "1. e4 (1. d4) 1... e5 2. Nf3 (2. f4) 2... Nc6");
  d.put("g1", "1. e4 e5"); // two moves undone
  assert.match((await ClubGames.backup.snapshot("g1")).text, /1\. e4 \(1\. d4\) 1\.\.\. e5 \{\[%line 2\. f4\]\}/);
  d.put("g1", "1. e4 c5 2. Nf3"); // corrected
  assert.match((await ClubGames.backup.snapshot("g1")).text, /1\. e4 \(1\. d4\) 1\.\.\. c5 2\. Nf3 \*/);
});

test("clearing cached reviews doesn't lose or change the lines", async () => {
  const d = device();
  d.put("g1", "1. e4");
  d.data.set("review_v8_club_g1_x_normal", "{}");
  const fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
  const result = { moves: [{ san: "e4", fen, cls: "best", variations: [[{ san: "c5", cls: "variation", variations: [] }]] }] };
  d.ClubGames.keepLines({ club_id: "g1" }, result);
  const before = await d.ClubGames.backup.snapshot("g1");
  assert.match(before.text, /%line 1\.\.\. c5/);
  [...d.data.keys()].filter(k => k.startsWith("review_")).forEach(k => d.data.delete(k));
  assert.equal((await d.ClubGames.backup.snapshot("g1")).key, before.key);
  // A fresh review without the line gets it back, and saving that review doesn't drop it
  const fresh = { moves: [{ san: "e4", fen, cls: "best", variations: [] }] };
  d.ClubGames.keepLines({ club_id: "g1" }, fresh);
  d.ClubGames.addLines({ club_id: "g1" }, fresh);
  assert.equal(fresh.moves[0].variations[0][0].san, "c5");
});

// ── Backup and restore ────────────────────────────────
test("back up, then restore on a new device with details and lines", async () => {
  const drive = fakeDrive();
  const a = device(), b = device();
  a.put("g1", "1. e4 e5", { Description: "Round 3, board 2", Result: "1-0", Round: "3" });
  a.lines("g1", "1. e4 (1. d4 d5) 1... e5");
  const first = await a.engine(drive).backUp();
  assert.equal(first.error, null);
  assert.equal(first.saved, 1);
  assert.match(drive.texts()[0], /\[ChessNowId "g1"\]/);
  const again = await a.engine(drive).backUp();
  assert.deepEqual([again.saved, again.same], [0, 1]);

  const r = await restoreAll(b.engine(drive));
  assert.deepEqual(kindsOf(r.plan), ["new"]);
  assert.equal(b.text("g1").trim(), a.text("g1").trim());
  assert.match(b.data.get("chessnow_lines_g1"), /\(1\. d4 d5\)/);
  assert.equal((await b.engine(drive).planRestore()).items.length, 0);
  assert.equal((await b.engine(drive).backUp()).same, 1);
});

test("a restore changes nothing until it is confirmed", async () => {
  const { drive, a, b } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  await a.engine(drive).backUp();
  const before = plain([...b.data]);
  await b.engine(drive).planRestore();
  assert.deepEqual(plain([...b.data]), before);
});

test("changed here only: backup updates Drive, restore leaves it alone", async () => {
  const { drive, a } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  assert.equal((await a.engine(drive).planRestore()).items.length, 0);
  assert.equal((await a.engine(drive).backUp()).saved, 1);
  assert.equal(drive.files.size, 1);
  assert.match(drive.texts()[0], /Nc6/);
});

test("changed in Drive only: backup leaves it and says so, restore updates this device", async () => {
  const { drive, a, b } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  await a.engine(drive).backUp();
  const r = await b.engine(drive).backUp();
  assert.deepEqual([r.saved, plain(r.newer)], [0, ["Asha Rao vs Ben Cole"]]);
  assert.match(drive.texts()[0], /Nc6/);
  const done = await restoreAll(b.engine(drive));
  assert.deepEqual(kindsOf(done.plan), ["update"]);
  assert.match(b.text("g1"), /Nc6/);
});

test("changed in both: backup keeps both, and a restore brings Drive's version", async () => {
  const { drive, a, b } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  await a.engine(drive).backUp();
  b.put("g1", "1. e4 e5 2. Nf3 d6");
  b.lines("g1", "1. e4 (1. c4) 1... e5 2. Nf3 d6");
  const r = await b.engine(drive).backUp();
  assert.equal(r.both.length, 1);
  assert.equal(drive.files.size, 2);
  assert.ok(drive.texts().some(t => /Nc6/.test(t)) && drive.texts().some(t => /\(1\. c4\).*d6/.test(t)));
  const done = await restoreAll(b.engine(drive));
  assert.deepEqual(kindsOf(done.plan), ["new"]); // not "deleted"
  assert.equal(b.ids().length, 2);
  assert.equal((await b.engine(drive).backUp()).same, 2);
});

test("changed in both: restore keeps both", async () => {
  const { drive, a, b } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  await a.engine(drive).backUp();
  b.put("g1", "1. e4 e5 2. Nf3 d6");
  const r = await restoreAll(b.engine(drive));
  assert.deepEqual(kindsOf(r.plan), ["both"]);
  assert.match(b.text("g1"), /Nc6/);
  const other = b.ids().find(id => id !== "g1");
  assert.match(b.text(other), /d6/);
  assert.equal((await b.engine(drive).backUp()).saved, 1);
});

test("no memory of a transfer: equal copies match, different ones are both kept", async () => {
  const { drive, a } = await pair();
  a.data.delete("chessnow_drive_memory");
  assert.equal((await a.engine(drive).backUp()).same, 1);
  a.data.delete("chessnow_drive_memory");
  a.put("g1", "1. d4");
  assert.equal((await a.engine(drive).backUp()).both.length, 1);
  assert.equal(drive.files.size, 2);
});

test("deleted here: stays in Drive and only comes back when asked", async () => {
  const { drive, b } = await pair();
  b.data.delete("chessnow_club_g1");
  b.data.set("chessnow_deleted_games", '["g1"]');
  await b.engine(drive).backUp();
  assert.equal(drive.files.size, 1);
  const no = await restoreAll(b.engine(drive));
  assert.deepEqual([kindsOf(no.plan), no.restored], [["deleted"], 0]);
  assert.deepEqual(b.ids(), []);
  assert.equal((await restoreAll(b.engine(drive), { bringBack: true })).restored, 1);
  assert.deepEqual(b.ids(), ["g1"]);
  assert.equal(b.data.get("chessnow_deleted_games"), "[]");
});

test("a game missing without being deleted comes back", async () => {
  const { drive, b } = await pair();
  b.data.delete("chessnow_club_g1");
  assert.deepEqual(kindsOf(await b.engine(drive).planRestore()), ["new"]);
});

test("Drive file in the trash or gone: uploaded again as a new file", async () => {
  const { drive, a } = await pair();
  [...drive.files.values()][0].trashed = true;
  assert.equal((await a.engine(drive).planRestore()).items.length, 0);
  assert.equal((await a.engine(drive).backUp()).saved, 1);
  // Removed between listing and writing
  a.put("g1", "1. e4 c5");
  drive.before.stat = id => { drive.files.delete(id); };
  assert.equal((await a.engine(drive).backUp()).saved, 1);
  assert.ok(drive.texts().some(t => /c5/.test(t)));
});

test("Drive file changed between listing and writing: both kept", async () => {
  const { drive, a } = await pair();
  a.put("g1", "1. e4 c5");
  drive.before.stat = id => { drive.before.stat = null; drive.put("g1", pgn("1. d4 d5", { ChessNowId: "g1" }), id); };
  const r = await a.engine(drive).backUp();
  assert.equal(r.both.length, 1);
  assert.ok(drive.texts().some(t => /d4 d5/.test(t)) && drive.texts().some(t => /e4 c5/.test(t)));
});

test("game changed here between the summary and the restore: both kept", async () => {
  const { drive, a, b } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  await a.engine(drive).backUp();
  const plan = await b.engine(drive).planRestore();
  b.put("g1", "1. e4 e5 2. Nf3 d6");
  const r = await b.engine(drive).restore(plan);
  assert.equal(r.both.length, 1);
  assert.match(b.text("g1"), /Nc6/);
  assert.match(b.text(b.ids().find(id => id !== "g1")), /d6/);
});

test("a game open in a review is closed by a restore, so it can't save the old version", async () => {
  const { drive, a, b } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  await a.engine(drive).backUp();
  b.state.currentGame = { club_id: "g1" };
  b.state.result = {};
  b.data.set("last", JSON.stringify({ game: { club_id: "g1", pgn: "1. e4" } }));
  await restoreAll(b.engine(drive));
  assert.equal(b.state.currentGame, null);
  assert.equal(b.data.has("last"), false);
});

test("interrupted backup: finished games stay finished, and a lost reply makes no duplicate", async () => {
  const drive = fakeDrive();
  const a = device();
  a.put("g1", "1. e4");
  a.put("g2", "1. d4");
  const offline = Object.assign(new Error(), { code: "offline" });
  drive.before.created = snap => { if (snap.id === "g2") throw offline; }; // stored, but we never hear back
  const r = await a.engine(drive).backUp();
  assert.deepEqual([r.saved, r.error.code], [1, "offline"]);
  drive.before = {};
  const next = await a.engine(drive).backUp();
  assert.deepEqual([next.saved, next.same, drive.files.size], [0, 2, 2]);
});

test("interrupted keep-both leaves a duplicate, never a loss", async () => {
  const { drive, a, b } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  await a.engine(drive).backUp();
  b.put("g1", "1. e4 e5 2. Nf3 d6");
  drive.before.create = () => { throw Object.assign(new Error(), { code: "signed-out" }); };
  assert.equal((await b.engine(drive).backUp()).error.code, "signed-out");
  assert.ok(b.ids().some(id => /d6/.test(b.text(id))));
  drive.before = {};
  await b.engine(drive).backUp();
  await restoreAll(b.engine(drive));
  assert.ok(b.ids().some(id => /d6/.test(b.text(id))) && b.ids().some(id => /Nc6/.test(b.text(id))));
});

test("full storage during a restore: stops, keeps what's here, continues later", async () => {
  const { drive, a, b } = await pair();
  a.put("g1", "1. e4 e5 2. Nf3 Nc6");
  await a.engine(drive).backUp();
  const plan = await b.engine(drive).planRestore();
  const before = b.text("g1");
  b.fill(10);
  const r = await b.engine(drive).restore(plan);
  assert.equal(r.error.name, "QuotaExceededError");
  assert.equal(b.text("g1"), before);
  b.fill(Infinity);
  assert.equal((await restoreAll(b.engine(drive))).restored, 1);
});

test("unreadable files are named and never overwritten or restored", async () => {
  const { drive, a, b } = await pair();
  const [file] = drive.files.values();
  drive.put("g1", pgn("1. e4 Ke7 Ke7"), file.id);
  const r = await a.engine(drive).backUp();
  assert.deepEqual([r.saved, r.unreadable.length], [0, 1]);
  const done = await restoreAll(b.engine(drive));
  assert.deepEqual([done.restored, done.plan.unreadable.length], [0, 1]);
  a.put("g1", "1. e4 c5"); // an edit here is still backed up, in its own file
  await a.engine(drive).backUp();
  assert.equal(drive.files.size, 2);
  a.data.set("chessnow_club_bad", "not a game at all");
  assert.equal((await a.engine(drive).backUp()).unreadable.length, 1);
  assert.equal(a.data.get("chessnow_club_bad"), "not a game at all");
});

test("a file edited by hand in Drive is restored", async () => {
  const { drive, b } = await pair();
  const [file] = drive.files.values();
  drive.put("g1", '[White "Asha Rao"]\r\n[Black "Ben Cole"]\r\n\r\n1. e4 c5 $1 {sharp} 2. Nf3 *\r\n', file.id);
  assert.equal((await restoreAll(b.engine(drive))).restored, 1);
  assert.match(b.text("g1"), /c5 \$1 \{sharp\} 2\. Nf3/);
  assert.equal((await b.engine(drive).planRestore()).items.length, 0);
});

test("two Drive files for one game: newest used, a different one is added once", async () => {
  const drive = fakeDrive();
  const b = device();
  drive.put("g1", pgn("1. d4", { ChessNowId: "g1" }));
  drive.put("g1", pgn("1. e4", { ChessNowId: "g1" }));
  drive.put("g1", pgn("1. e4", { ChessNowId: "g1" }));
  assert.equal((await restoreAll(b.engine(drive))).restored, 2);
  assert.match(b.text("g1"), /1\. e4/);
  assert.match(b.text(b.ids().find(id => id !== "g1")), /1\. d4/);
  assert.equal((await b.engine(drive).planRestore()).items.length, 0);
});

test("unsafe IDs get a new one, once; a missing property falls back to the PGN tag", async () => {
  const drive = fakeDrive();
  const b = device();
  drive.put("../../x", pgn("1. d4", { ChessNowId: "../../x" }));
  drive.put(undefined, pgn("1. e4", { ChessNowId: "g7" }));
  assert.equal((await restoreAll(b.engine(drive))).restored, 2);
  assert.ok(b.ids().includes("g7"));
  assert.ok(b.ids().every(id => /^[\w-]+$/.test(id)));
  assert.equal((await b.engine(drive).planRestore()).items.length, 0);
});

test("two Google accounts don't mix", async () => {
  const a = device();
  a.put("g1", "1. e4");
  const one = fakeDrive("one"), two = fakeDrive("two");
  await a.engine(one).backUp();
  assert.equal((await a.engine(two).backUp()).saved, 1);
  assert.equal((await a.engine(one).backUp()).same, 1);
  assert.equal((await restoreAll(a.engine(two))).restored, 0);
});

test("restoring from a Drive without a backup finds nothing and makes nothing", async () => {
  const plan = await device().engine(fakeDrive()).planRestore();
  assert.deepEqual([plan.folderId, plan.items.length], [null, 0]);
});

// ── Drive requests ────────────────────────────────────
function client(answers) {
  const d = device();
  const calls = [];
  const drive = d.DriveBackup.createDrive({
    token: () => "tok", wait: async () => {},
    fetch: async (url, options) => {
      calls.push({ url, ...options });
      const [status, body] = answers.shift();
      if (status === 0) throw new TypeError("network");
      return { ok: status < 300, status, json: async () => body, text: async () => body };
    },
  });
  return { drive, calls, d };
}
const denied = reason => ({ error: { errors: [{ reason }] } });

test("Drive client: errors, retries and pages", async () => {
  await assert.rejects(client([[401, {}]]).drive.list("f"), { code: "signed-out" });
  await assert.rejects(client([[0]]).drive.list("f"), { code: "offline" });
  await assert.rejects(client([[403, denied("storageQuotaExceeded")]]).drive.create("f", { id: "g", name: "n", text: "t" }), { code: "drive-full" });
  const post = client([[500, {}]]);
  await assert.rejects(post.drive.create("f", { id: "g", name: "n", text: "t" }), { code: "drive" });
  assert.equal(post.calls.length, 1); // a create is never repeated after a server error
  const { drive, calls } = client([[429, {}], [200, { files: [{ id: "1" }], nextPageToken: "p" }], [200, { files: [{ id: "2" }] }]]);
  assert.deepEqual(plain((await drive.list("f")).map(f => f.fileId)), ["1", "2"]);
  assert.match(calls[2].url, /pageToken=p/);
  assert.equal(calls[0].headers.Authorization, "Bearer tok");
  assert.equal(await client([[404, {}]]).drive.stat("x"), null);
});

test("Drive client: finds the folder, remembers it, and replaces a trashed one", async () => {
  const { drive, calls, d } = client([
    [200, { files: [] }],
    [200, { files: [] }], [200, { id: "new" }],
    [200, { id: "new", trashed: true }], [200, { files: [{ id: "b", createdTime: "2" }, { id: "a", createdTime: "1" }] }],
  ]);
  assert.equal(await drive.folder(false), null);
  assert.equal(await drive.folder(true), "new");
  assert.equal(calls[2].method, "POST");
  assert.equal(await drive.folder(true), "a");
  assert.equal(d.data.get("chessnow_drive_folder"), "a");
});

test("the Drive section is off without a client ID", () => {
  const d = device();
  assert.equal(d.DriveBackup.hasCopy("g1"), false);
  assert.match(source("drive-backup.js"), /drive\.file"/);
});
