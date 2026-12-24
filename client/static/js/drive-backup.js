/* ═══════════════════════════════════════════════════════
   ChessNow — Google Drive backup
   Copies recorded games to a ChessNow folder in the player's own Drive, and back.
   Off until the player taps Connect. Design: docs/designs/google-drive-backup.md
═══════════════════════════════════════════════════════ */

"use strict";

window.DriveBackup = (() => {
  // OAuth client IDs from Google Cloud Console (public, not secrets).
  // The Drive section stays hidden on a platform whose ID is empty.
  const CLIENT_IDS = {
    web: "",
    ios: "",
  };
  const SCOPE = "https://www.googleapis.com/auth/drive.file";
  const FOLDER_NAME = "ChessNow";
  const MAX_FILE = 1024 * 1024; // a game is a few KB; anything this big isn't one

  const CONNECTED_KEY = "chessnow_drive_connected";
  const FOLDER_KEY = "chessnow_drive_folder";
  const MEMORY_KEY = "chessnow_drive_memory";

  const fail = (code, message) => Object.assign(new Error(message || code), { code });

  // ── What was transferred ────────────────────────────
  // { [folderId]: { at, games: { [gameId]: { fileId, md5, key } }, ids: { [fileId]: gameId } } }
  // A folder belongs to one Google account, so accounts never mix.
  const memory = {
    all: () => JSON.parse(localStorage.getItem(MEMORY_KEY) || "{}"),
    folder(folderId) {
      return { at: null, games: {}, ids: {}, ...this.all()[folderId] };
    },
    change(folderId, edit) {
      const folder = this.folder(folderId);
      edit(folder);
      localStorage.setItem(MEMORY_KEY, JSON.stringify({ ...this.all(), [folderId]: folder }));
    },
  };

  // ── Comparing ───────────────────────────────────────
  const safeId = id => /^[\w-]{1,80}$/.test(id || "");
  const newId = id => `${id.slice(0, 40)}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

  /**
   * What happened to a game since its last transfer.
   * here / there: key of the copy on this device / in Drive (null: none, "damaged": unreadable).
   */
  function compare({ here, there, last, sameFile }) {
    if (here === null && there === null) return "none";
    if (there === null) return "only-here";
    if (here === null) return "only-there";
    if (sameFile) return here === last ? "same" : "changed-here"; // Drive's file wasn't touched
    if (here === there) return "same";
    if (last && here === last) return "changed-there";
    return "changed-both";
  }

  /** Run `work` over a list, a few at a time. */
  async function each(list, work, width = 6) {
    const queue = [...list];
    await Promise.all(Array.from({ length: width }, async () => {
      while (queue.length) await work(queue.shift());
    }));
  }

  /** Backup and restore over a games store and a Drive client; both are replaced in tests. */
  function createEngine({ games, drive }) {
    const readFile = async file => games.readBackup(file.size > MAX_FILE ? "" : await drive.read(file.fileId));

    /** Drive's files by game ID, newest first. Files without a usable ID end up in `loose`. */
    async function listFiles(folderId) {
      const known = memory.folder(folderId).ids;
      const byId = new Map();
      const loose = [];
      await each(await drive.list(folderId), async file => {
        let id = known[file.fileId] || file.gameId;
        if (!safeId(id)) {
          const { taggedId } = await readFile(file);
          id = taggedId;
        }
        if (safeId(id)) byId.set(id, [...(byId.get(id) || []), file]);
        else loose.push(file);
      });
      byId.forEach(files => files.sort((a, b) =>
        (b.modified || "").localeCompare(a.modified || "") || a.fileId.localeCompare(b.fileId)));
      return { byId, loose };
    }

    /** Compare one game with its Drive file. */
    async function check(id, file, last) {
      const here = await games.snapshot(id);
      const sameFile = !!(file && last && last.fileId === file.fileId && last.md5 === file.md5);
      const there = file && !sameFile ? await readFile(file) : null;
      return {
        here, there,
        status: compare({
          here: here ? here.key || "damaged" : null,
          there: !file ? null : sameFile ? last.key : there.damaged ? "unreadable" : there.key,
          last: last?.key, sameFile,
        }),
      };
    }

    async function backUp(onProgress = () => {}) {
      const folderId = await drive.folder(true);
      const { byId } = await listFiles(folderId);
      const out = { saved: 0, same: 0, newer: [], both: [], unreadable: [], error: null };
      const remember = (id, file, key) => memory.change(folderId, m => { m.games[id] = { fileId: file.fileId, md5: file.md5, key }; });
      const upload = async (snap, fileId) => {
        remember(snap.id, fileId ? await drive.update(fileId, snap) : await drive.create(folderId, snap), snap.key);
        out.saved++;
      };
      const ids = await games.ids();
      let done = 0;
      try {
        for (const id of ids) {
          onProgress(++done, ids.length);
          let file = byId.get(id)?.[0];
          const last = memory.folder(folderId).games[id];
          let { here, there, status } = await check(id, file, last);
          if (!here) continue; // deleted meanwhile
          if (here.damaged) { out.unreadable.push(here.label); continue; }
          if (status === "changed-here") {
            // Look again right before writing over the file
            const now = await drive.stat(file.fileId);
            if (!now) { file = null; status = "only-here"; }
            else if (now.md5 !== file.md5) {
              file = { ...file, ...now };
              ({ here, there, status } = await check(id, file, last));
              if (!here || here.damaged) continue;
            }
          }
          if (status === "only-here") await upload(here);
          else if (status === "changed-here") await upload(here, file.fileId);
          else if (status === "same") {
            if (there) remember(id, file, here.key);
            out.same++;
          } else if (status === "changed-there") {
            (there.damaged ? out.unreadable : out.newer).push(here.label);
          } else {
            // Keep both: this version gets its own ID and file, Drive's keeps the original
            const copyId = newId(id);
            await games.copyGame(id, copyId);
            memory.change(folderId, m => { delete m.games[id]; });
            await games.drop(id);
            await upload(await games.snapshot(copyId));
            out.both.push(here.label);
          }
        }
        memory.change(folderId, m => { m.at = Date.now(); });
      } catch (err) {
        out.error = err;
      }
      return out;
    }

    /** Work out what a restore would do, without changing anything. */
    async function planRestore() {
      const folderId = await drive.folder(false);
      const plan = { folderId, items: [], unreadable: [] };
      if (!folderId) return plan;
      const { byId, loose } = await listFiles(folderId);
      const saved = memory.folder(folderId);
      const deleted = new Set(games.deletedIds());
      const kinds = { "only-there": "new", "changed-there": "update", "changed-both": "both" };

      await each([...byId], async ([id, [file, ...others]]) => {
        let { here, there, status } = await check(id, file, saved.games[id]);
        const main = async () => (there = there || await readFile(file));
        if (here?.damaged) {
          plan.unreadable.push(here.label);
        } else if (kinds[status]) {
          await main();
          if (there.damaged) plan.unreadable.push(there.label);
          else {
            const kind = status === "only-there" && deleted.has(id) ? "deleted" : kinds[status];
            plan.items.push({ kind, id, file, backup: there, expected: here ? here.key : null });
          }
        }
        // A second file for the same game: only worth adding if it says something else
        for (const other of others) {
          const extra = await readFile(other);
          if (extra.damaged) plan.unreadable.push(extra.label);
          else if (extra.key !== (await main()).key && extra.key !== here?.key) {
            plan.items.push({ kind: "new", id: newId(id), file: other, backup: extra, expected: null, own: true });
          }
        }
      });
      await each(loose, async file => {
        const backup = await readFile(file);
        if (backup.damaged) plan.unreadable.push(backup.label);
        else plan.items.push({ kind: "new", id: newId("drive"), file, backup, expected: null, own: true });
      });
      return plan;
    }

    async function restore(plan, { bringBack = false, onProgress = () => {} } = {}) {
      const items = plan.items.filter(i => bringBack || i.kind !== "deleted");
      const out = { restored: 0, both: [], error: null };
      const { folderId } = plan;
      let done = 0;
      try {
        for (const item of items) {
          onProgress(++done, items.length);
          const { id, file, backup } = item;
          const write = expected => games.restore(id, backup, expected);
          let kept = item.kind === "both";
          let ok = !kept && await write(item.expected);
          if (!ok) {
            // Changed in both places, or it changed here since the summary was shown
            const now = await games.snapshot(id);
            if (!now) ok = await write(null);
            else if (now.key === backup.key) { ok = true; kept = false; }
            else if (now.damaged) throw fail("damaged", now.label);
            else {
              await games.copyGame(id, newId(id));
              memory.change(folderId, m => { delete m.games[id]; });
              ok = await write(now.key);
              kept = true;
            }
          }
          if (!ok) throw fail("busy");
          memory.change(folderId, m => {
            m.games[id] = { fileId: file.fileId, md5: file.md5, key: backup.key };
            if (item.own) m.ids[file.fileId] = id;
          });
          out.restored++;
          if (kept) out.both.push(backup.label);
        }
      } catch (err) {
        out.error = err;
      }
      return out;
    }

    return { backUp, planRestore, restore };
  }

  // ── Drive ───────────────────────────────────────────
  const API = "https://www.googleapis.com/drive/v3/files";
  const UPLOAD = "https://www.googleapis.com/upload/drive/v3/files";
  const FOLDER_TYPE = "application/vnd.google-apps.folder";

  function createDrive({ token, fetch: send = (...a) => window.fetch(...a), wait = ms => new Promise(r => setTimeout(r, ms)) }) {
    async function call(url, { missingOk = false, ...options } = {}) {
      for (let tries = 0; ; tries++) {
        let res;
        try {
          res = await send(url, { ...options, headers: { ...options.headers, Authorization: `Bearer ${token()}` } });
        } catch (_) {
          throw fail("offline");
        }
        if (res.ok) return res;
        if (res.status === 401) throw fail("signed-out");
        if (res.status === 404 && missingOk) return null;
        const reason = (await res.json().catch(() => null))?.error?.errors?.[0]?.reason || "";
        if (reason === "storageQuotaExceeded") throw fail("drive-full");
        const busy = res.status === 429 || /rateLimitExceeded/i.test(reason);
        // Creating a file again after a server error could make two of it
        const repeatable = busy || (res.status >= 500 && options.method !== "POST");
        if (!repeatable || tries >= 3) throw fail("drive", `Drive answered ${res.status} ${reason}`);
        await wait(1000 * 2 ** tries);
      }
    }
    const json = async (url, options) => (await call(url, options))?.json() ?? null;
    const toFile = f => ({
      fileId: f.id, md5: f.md5Checksum, modified: f.modifiedTime,
      size: Number(f.size || 0), gameId: f.appProperties?.chessnowId,
    });

    async function find(q, fields) {
      const found = [];
      let page = "";
      do {
        const params = new URLSearchParams({ q, fields: `nextPageToken,files(${fields})`, pageSize: "1000", spaces: "drive" });
        if (page) params.set("pageToken", page);
        const res = await json(`${API}?${params}`);
        found.push(...(res.files || []));
        page = res.nextPageToken;
      } while (page);
      return found;
    }

    async function sendFile(method, url, meta, text) {
      const edge = `chessnow${Math.random().toString(36).slice(2)}${Date.now().toString(36)}`;
      const body = `--${edge}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify(meta)}\r\n` +
        `--${edge}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n${text}\r\n--${edge}--`;
      return toFile(await json(`${url}?uploadType=multipart&fields=id,md5Checksum`, {
        method, body, headers: { "Content-Type": `multipart/related; boundary=${edge}` },
      }));
    }

    return {
      /** The ChessNow folder's ID; made when missing if `create`, else null. */
      async folder(create) {
        const last = localStorage.getItem(FOLDER_KEY);
        if (last) {
          const known = await json(`${API}/${encodeURIComponent(last)}?fields=id,trashed`, { missingOk: true });
          if (known && !known.trashed) return last;
        }
        const found = await find(
          `mimeType='${FOLDER_TYPE}' and trashed=false and (name='${FOLDER_NAME}' or appProperties has { key='chessnow' and value='games' })`,
          "id,createdTime");
        found.sort((a, b) => (a.createdTime || "").localeCompare(b.createdTime || ""));
        let id = found[0]?.id;
        if (!id) {
          if (!create) return null;
          id = (await json(`${API}?fields=id`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: FOLDER_NAME, mimeType: FOLDER_TYPE, appProperties: { chessnow: "games" } }),
          })).id;
        }
        localStorage.setItem(FOLDER_KEY, id);
        return id;
      },
      list: async folderId => (await find(
        `'${folderId}' in parents and trashed=false and mimeType!='${FOLDER_TYPE}'`,
        "id,md5Checksum,modifiedTime,size,appProperties")).map(toFile),
      read: async fileId => (await call(`${API}/${encodeURIComponent(fileId)}?alt=media`)).text(),
      /** The file as it is now; null when it's gone or in the trash. */
      async stat(fileId) {
        const f = await json(`${API}/${encodeURIComponent(fileId)}?fields=id,md5Checksum,modifiedTime,size,trashed`, { missingOk: true });
        return !f || f.trashed ? null : { md5: f.md5Checksum, modified: f.modifiedTime, size: Number(f.size || 0) };
      },
      create: (folderId, snap) => sendFile("POST", UPLOAD,
        { name: snap.name, parents: [folderId], mimeType: "text/plain", appProperties: { chessnowId: snap.id } }, snap.text),
      update: (fileId, snap) => sendFile("PATCH", `${UPLOAD}/${encodeURIComponent(fileId)}`,
        { name: snap.name, appProperties: { chessnowId: snap.id } }, snap.text),
    };
  }

  // ── Signing in ──────────────────────────────────────
  // Each platform supplies signIn() → { token, seconds }, called from a tap, and signOut().
  function webAuth(clientId) {
    let loading = null;
    const load = () => (loading = loading || new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.onload = resolve;
      script.onerror = () => { loading = null; script.remove(); reject(fail("offline")); };
      document.head.append(script);
    }));
    return {
      prepare: () => load().catch(() => {}), // a tap then opens Google's window without a delay
      async signIn() {
        if (!window.google?.accounts?.oauth2) await load();
        const { oauth2 } = window.google.accounts;
        return new Promise((resolve, reject) => {
          oauth2.initTokenClient({
            client_id: clientId,
            scope: SCOPE,
            prompt: localStorage.getItem(CONNECTED_KEY) ? "" : "select_account",
            callback: res => {
              if (res.error) reject(fail(res.error === "access_denied" ? "cancelled" : "sign-in", res.error));
              else if (!oauth2.hasGrantedAllScopes(res, SCOPE)) reject(fail("no-permission"));
              else resolve({ token: res.access_token, seconds: Number(res.expires_in) || 0 });
            },
            error_callback: err => reject(fail(
              { popup_closed: "cancelled", popup_failed_to_open: "popup" }[err.type] || "sign-in", err.type)),
          }).requestAccessToken();
        });
      },
      async signOut() {}, // the token was only ever in memory
    };
  }

  function iosAuth(clientId) {
    const plugin = () => window.Capacitor.Plugins.ChessNowGoogleAuth;
    const ask = async interactive => {
      const res = await plugin().getToken({ clientId, scope: SCOPE, interactive });
      return res?.token ? res : null; // iOS sends nothing at all for an empty answer
    };
    return {
      prepare() {},
      async signIn() {
        try {
          return await ask(false) || await ask(true);
        } catch (err) {
          throw fail(["cancelled", "no-permission", "offline"].includes(err.code) ? err.code : "sign-in", err.message);
        }
      },
      signOut: () => plugin().signOut(),
    };
  }

  function platformAuth() {
    const platform = window.Capacitor?.getPlatform?.() || "web";
    if (platform === "web") return CLIENT_IDS.web ? webAuth(CLIENT_IDS.web) : null;
    if (platform === "ios" && window.Capacitor.Plugins?.ChessNowGoogleAuth) {
      return CLIENT_IDS.ios ? iosAuth(CLIENT_IDS.ios) : null;
    }
    return null; // Android brings its own sign-in later
  }

  // ── Section in My games ─────────────────────────────
  const MESSAGES = {
    cancelled: "Google sign-in was closed, so nothing was changed.",
    popup: "The browser blocked Google's window. Tap the button again.",
    "no-permission": "ChessNow needs the Google Drive box ticked to save your games. Try again and leave it on.",
    "sign-in": "Google sign-in didn't work. Try again.",
    offline: "Google Drive can't be reached. Check your connection and try again.",
    "signed-out": "Google's permission ran out. Tap the button again to continue.",
    "drive-full": "Your Google Drive is full.",
    drive: "Google Drive had a problem. Try again in a few minutes.",
    busy: "A game changed while it was being restored. Try again.",
    storage: "There's no storage space left on this device.",
  };
  const explain = err => {
    if (!err.code || !MESSAGES[err.code]) console.error("Google Drive backup failed", err);
    if (err.name === "QuotaExceededError") return MESSAGES.storage;
    return MESSAGES[err.code] || "Something went wrong. Your games on this device are safe.";
  };
  const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
  const names = list => (list.length > 3 ? `${list.slice(0, 3).join(", ")} and ${list.length - 3} more` : list.join(", "));

  let auth;           // undefined until first shown, null where Drive isn't available
  let engine = null;
  let access = null;  // { token, until }: memory only
  let busy = false;
  let plan = null;    // a restore waiting for the player's OK
  let status = { text: "", failed: false };

  const connected = () => !!localStorage.getItem(CONNECTED_KEY);
  const root = () => document.getElementById("drive-backup");

  function setUp(options = {}) {
    auth = options.auth || platformAuth();
    engine = auth && createEngine({
      games: ClubGames.backup,
      drive: createDrive({ token: () => access?.token, ...options.drive }),
    });
  }

  function say(text, failed = false) {
    status = { text, failed };
    const el = root().querySelector("[role=status]");
    if (!el) return;
    el.textContent = text;
    el.classList.toggle("is-error", failed);
  }

  /** Games on this device that differ from their last backup. Needs no network. */
  async function waiting() {
    const { games } = memory.folder(localStorage.getItem(FOLDER_KEY));
    let count = 0;
    for (const id of await ClubGames.backup.ids()) {
      const snap = await ClubGames.backup.snapshot(id);
      if (snap && !snap.damaged && games[id]?.key !== snap.key) count++;
    }
    return count;
  }

  function planHtml() {
    const count = kind => plan.items.filter(i => i.kind === kind).length;
    const deleted = count("deleted");
    const lines = [
      count("new") && plural(count("new"), "new game"),
      count("update") && `${plural(count("update"), "game")} updated from Drive`,
      count("both") && `${plural(count("both"), "game")} changed in both places (both versions will be kept)`,
    ].filter(Boolean);
    return `<div class="drive-plan">
      <strong>Restore from Google Drive?</strong>
      ${lines.length ? `<ul>${lines.map(l => `<li>${l}</li>`).join("")}</ul>` : ""}
      ${deleted ? `<label><input type="checkbox" id="drive-bring-back"> Also bring back ${plural(deleted, "game")} you deleted on this device</label>` : ""}
      <div class="drive-actions">
        <button type="button" class="btn btn-primary btn-small" data-drive="confirm">Restore</button>
        <button type="button" class="btn-ghost btn-small" data-drive="cancel">Cancel</button>
      </div></div>`;
  }

  async function show() {
    if (auth === undefined) setUp();
    const el = root();
    if (!el || !auth) return;
    el.classList.remove("hidden");
    if (connected()) auth.prepare(); // Google's script never loads before Connect was tapped
    const off = busy ? "disabled" : "";
    const { at } = memory.folder(localStorage.getItem(FOLDER_KEY));
    el.innerHTML = `<h3 id="drive-title">Google Drive</h3>` + (!connected()
      ? `<p class="club-note">Back up your games to your own Google Drive. ChessNow can only see the files it makes there. <a href="/pages/privacy.html">Privacy</a></p>
         <button type="button" class="btn-ghost" data-drive="connect" ${off}>Connect Google Drive</button>`
      : `<p class="club-note" id="drive-waiting">${at ? `Last backup: ${escapeHtml(new Date(at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }))}.` : "No backup from this device yet."}</p>
         ${plan ? planHtml() : `<div class="drive-actions">
           <button type="button" class="btn btn-primary btn-small" data-drive="backup" ${off}>Back up</button>
           <button type="button" class="btn-ghost btn-small" data-drive="restore" ${off}>Restore</button>
           <button type="button" class="btn-ghost btn-small" data-drive="disconnect" ${off}>Disconnect</button>
         </div>`}`) +
      `<p class="club-note${status.failed ? " is-error" : ""}" role="status">${escapeHtml(status.text)}</p>`;
    el.onclick = e => {
      const action = e.target.closest("[data-drive]")?.dataset.drive;
      if (action && !busy) run(actions[action]);
    };
    if (connected() && !busy) {
      const count = await waiting().catch(() => 0);
      const note = document.getElementById("drive-waiting");
      if (note && count && !note.dataset.counted) {
        note.dataset.counted = "1";
        note.textContent += ` ${plural(count, "game")} not backed up yet.`;
      }
    }
  }

  /** Get a token first, straight from the tap: browsers block Google's window later on. */
  async function signIn() {
    if (access && access.until > Date.now() + 5 * 60000) return;
    const { token, seconds } = await auth.signIn();
    access = { token, until: Date.now() + seconds * 1000 };
    localStorage.setItem(CONNECTED_KEY, "1");
  }

  const actions = {
    async connect() {
      await signIn();
      return "Connected. Back up to copy your games to Drive, or Restore to bring them to this device.";
    },
    async backup() {
      await signIn();
      const r = await engine.backUp((n, all) => say(`Backing up ${n} of ${all}…`));
      const text = [
        `${r.saved} backed up, ${r.same} already up to date.`,
        r.both.length && `Changed here and in Drive, so both versions are kept: ${names(r.both)}. Restore to see Drive's version.`,
        r.newer.length && `Newer in Drive: ${names(r.newer)}. Restore to get it.`,
        r.unreadable.length && `Couldn't be read: ${names(r.unreadable)}.`,
      ];
      if (r.error) return stopped(r.error, text);
      return text.filter(Boolean).join(" ");
    },
    async restore() {
      await signIn();
      say("Looking in Google Drive…");
      const found = await engine.planRestore();
      const unreadable = found.unreadable.length ? ` Couldn't be read: ${names(found.unreadable)}.` : "";
      if (found.items.length) { plan = found; return unreadable.trim(); }
      return (found.folderId ? "This device already has everything that's in Drive." : "There's no ChessNow backup in this Google Drive yet.") + unreadable;
    },
    async confirm() {
      const bringBack = !!document.getElementById("drive-bring-back")?.checked;
      const chosen = plan;
      plan = null;
      const r = await engine.restore(chosen, { bringBack, onProgress: (n, all) => say(`Restoring ${n} of ${all}…`) });
      const text = [
        `${plural(r.restored, "game")} restored.`,
        r.both.length && `Both versions kept: ${names(r.both)}.`,
      ];
      if (r.error) return stopped(r.error, text);
      return text.filter(Boolean).join(" ");
    },
    async cancel() { plan = null; return "Nothing was changed."; },
    async disconnect() {
      await auth.signOut();
      access = plan = null;
      localStorage.removeItem(CONNECTED_KEY);
      return "Disconnected on this device. Your backup stays in Drive. To remove ChessNow's access everywhere, open myaccount.google.com/permissions.";
    },
  };

  /** A run that stopped partway: say why, and what was finished. */
  function stopped(err, finished) {
    if (err.code === "signed-out") access = null;
    throw Object.assign(fail("stopped"), { text: `${explain(err)} ${finished.filter(Boolean).join(" ")}` });
  }

  async function run(action) {
    busy = true;
    root().querySelectorAll("button").forEach(b => { b.disabled = true; });
    try {
      status = { text: await action(), failed: false };
    } catch (err) {
      if (err.code === "signed-out") access = null;
      status = { text: err.text || explain(err), failed: true };
    }
    busy = false;
    // Also redraws this section; leave the screen alone if the player has moved on
    if (window.location.hash === "#my-games") await ClubGames.refreshList();
  }

  /** Whether this game was ever backed up from here. */
  const hasCopy = id => connected() && Object.values(memory.all()).some(f => f.games[id]);

  return { show, hasCopy, setUp, compare, createEngine, createDrive };
})();
