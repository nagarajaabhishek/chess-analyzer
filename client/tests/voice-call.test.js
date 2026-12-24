"use strict";

// The browser call against scripted server replies: a fake page, voice and microphone.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(path.join(__dirname, "..", "static", "js", "voice-call.js"), "utf8");

/** Just enough XML for the server's replies. */
function parseXml(xml) {
  const root = { tagName: "#root", children: [], text: "" };
  const stack = [root];
  for (const [, close, name, attrs, self, text] of xml.replace(/<\?.*?\?>/, "")
    .matchAll(/<(\/?)(\w+)([^>]*?)(\/?)>|([^<]+)/g)) {
    const top = stack.at(-1);
    if (text !== undefined) { stack.forEach(e => { e.text += text; }); continue; }
    if (close) { stack.pop(); continue; }
    const el = { tagName: name, children: [], text: "", get textContent() { return this.text.replaceAll("&amp;", "&"); },
      getAttribute: a => attrs.match(new RegExp(`${a}="([^"]*)"`))?.[1] ?? null };
    top.children.push(el);
    if (!self) stack.push(el);
  }
  return { documentElement: root.children[0] };
}

const wait = ms => new Promise(r => setTimeout(r, ms));
let activity = 0; // requests, sentences and microphone starts so far

/** At least `ms`, and until the page has been quiet for a while, however slow the machine. */
async function tick(ms = 5) {
  await wait(ms);
  for (let quiet = 0, seen = activity; quiet < 3; quiet++) {
    await wait(12);
    if (seen !== activity) { seen = activity; quiet = -1; }
  }
}

function page(replies, { microphone = true, token = "t", autoSpeak = true, clock = 1000 } = {}) {
  const elements = {}, storage = { sessionToken: token, userPhone: "1" };
  const element = id => elements[id] ??= {
    id, value: "", textContent: "", disabled: false, on: {},
    classes: new Set(id === "voice-call-overlay" ? ["hidden"] : []),
    classList: { add: c => element(id).classes.add(c), remove: c => element(id).classes.delete(c),
      toggle: (c, on) => element(id).classes[on ? "add" : "delete"](c) },
    addEventListener(type, f) { this.on[type] = f; },
    click() { if (!this.disabled) this.on.click(); },
  };
  const p = { said: [], sent: [], mics: [], signIns: [], storage, el: element, utterances: [] };
  class Recognition {
    start() { activity++; p.mics.push(this); }
    abort() { this.onerror?.({ error: "aborted" }); this.onend?.(); }
    hears(t) { this.onresult({ results: [[{ transcript: t }]] }); this.onend(); }
    fails(e) { this.onerror({ error: e }); this.onend(); }
    ends() { this.onend(); }
  }
  const context = vm.createContext({
    Date: { now: () => Date.now() * clock }, // the timers below run faster too
    console: { error() {} }, URL, URLSearchParams, AbortSignal: { timeout: () => undefined }, clearTimeout,
    setTimeout: (f, ms) => setTimeout(f, ms >= 4000 && !p.realTimers ? ms : ms / 100).unref(),
    location: { href: "https://chessnow.app/", origin: "https://chessnow.app" },
    localStorage: { getItem: k => storage[k] ?? null, removeItem: k => { delete storage[k]; } },
    document: { querySelectorAll: () => ["resign", "draw", "takeback"].map(w => element(`btn-call-${w}`)) },
    DOMParser: class { parseFromString(x) { return parseXml(x); } },
    SpeechSynthesisUtterance: class { constructor(t) { this.text = t; } },
    speechSynthesis: { getVoices: () => [], cancel() {}, speak(u) {
      activity++; p.said.push(u.text); p.utterances.push(u); if (autoSpeak) setTimeout(() => u.onend(), 0);
    } },
    $: element, loadUserSavedGames() {}, openSignIn: v => p.signIns.push(v),
    fetch: async (url, options) => {
      activity++;
      p.sent.push({ url, form: Object.fromEntries(new URLSearchParams(options.body)), auth: options.headers.Authorization });
      const reply = replies.length > 1 ? replies.shift() : replies[0];
      if (reply === "offline") throw new TypeError("Failed to fetch");
      if (typeof reply === "number") return { ok: false, status: reply, headers: new Headers(), text: async () => "" };
      return { ok: true, status: 200, headers: new Headers({ "X-Call-Id": "web_1" }), text: async () => `<?xml version="1.0"?><Response>${reply}</Response>` };
    },
  });
  vm.runInContext("var window = globalThis;", context);
  if (microphone) context.SpeechRecognition = Recognition;
  vm.runInContext(SOURCE, context);
  p.call = context.VoiceCall;
  p.call.init();
  p.open = () => !element("voice-call-overlay").classes.has("hidden");
  p.mic = () => p.mics.at(-1);
  p.start = async () => { p.call.start(); await tick(20); };
  return p;
}

const ask = (say, action = "/api/voice/process_move", after = "<Redirect>/api/voice</Redirect>") =>
  `<Say voice="x">${say}</Say><Gather action="${action}" timeout="5"><Say>Speak your move.</Say></Gather>${after}`;
const TURN = ask("What is your move?");

test("connects with the sign-in and never sends a phone number", async () => {
  const p = page([TURN]);
  p.el("difficulty-select").value = "800";
  p.el("personality-select").value = "minimal";
  await p.start();
  assert.deepEqual(p.sent, [{ url: "/api/voice", auth: "Bearer t", form: { resume: "1", elo: "800", personality: "minimal" } }]);
  assert.deepEqual(p.said, ["Calling Thara.", "What is your move?"]);
  assert.equal(p.mics.length, 1);
});

test("follows redirects and speaks what they carry, keeping the chosen strength", async () => {
  const p = page([TURN, "<Redirect>/api/voice?msg=Ok&amp;x=1</Redirect>", ask("Ok. I play e 5.")]);
  p.el("difficulty-select").value = "2000";
  await p.start();
  p.mic().hears("e4");
  await tick(20);
  assert.equal(p.sent[1].form.SpeechResult, "e4");
  assert.equal(p.sent[2].url, "/api/voice?msg=Ok&x=1");
  assert.equal(p.sent[2].form.elo, "2000");
  assert.equal(p.said.at(-1), "Ok. I play e 5.");
  assert.ok(!p.said.includes("I made a move."));
});

test("a hangup after a question waits for the answer", async () => {
  const p = page([TURN, ask("Another game?", "/api/voice/play_again", "<Say>Goodbye.</Say><Hangup/>"), "<Say>Goodbye.</Say><Hangup/>"]);
  await p.start();
  p.el("btn-call-resign").click();
  await tick(20);
  assert.ok(p.open());
  assert.equal(p.el("btn-call-draw").disabled, true);
  p.mic().hears("no");
  await tick(20);
  assert.equal(p.sent.at(-1).url, "/api/voice/play_again");
  assert.equal(p.open(), false);
});

test("a single digit is a key press, except when misheard on the main prompt", async () => {
  const p = page([TURN, ask("Which piece?", "/api/voice/process_promotion"), TURN]);
  await p.start();
  p.mic().hears("1");
  await tick(20);
  assert.equal(p.sent.at(-1).form.SpeechResult, "1");
  p.mic().hears("1");
  await tick(20);
  assert.equal(p.sent.at(-1).form.Digits, "1");
  p.el("call-text-input").value = "3";
  p.el("btn-call-text-send").click();
  await tick(20);
  assert.equal(p.sent.at(-1).form.Digits, "3");
});

test("silence keeps listening, then pauses until the microphone is tapped", async () => {
  const p = page([TURN]);
  await p.start();
  p.mic().fails("no-speech");
  assert.equal(p.mics.length, 2);
  p.mic().ends();
  assert.equal(p.mics.length, 3);
  p.mic().ends();
  assert.equal(p.mics.length, 3);
  assert.match(p.el("call-feedback").textContent, /Tap the microphone/);
  assert.equal(p.sent.length, 1);
  p.el("btn-call-mute").click();
  assert.equal(p.mics.length, 4);
});

const friend = (n, say = "") => `${say && `<Say>${say}</Say>`}<Gather action="/api/voice/process_move?heard=4.0.0" timeout="5"/><Redirect>/api/voice?heard=4.0.${n}</Redirect>`;

test("a friend game asks again after each silence and announces the friend's move", async () => {
  const p = page([friend(1, "Waiting."), friend(2), friend(3), friend(4), friend(5), friend(1, "They played e 5.")]);
  await p.start();
  for (let i = 0; i < 5; i++) { p.mic().ends(); await tick(20); }
  assert.equal(p.sent.at(-1).url, "/api/voice?heard=4.0.5");
  assert.equal(p.said.at(-1), "They played e 5.");
});

test("a microphone that stops early just listens again", async () => {
  const p = page([friend(1, "Waiting."), TURN], { clock: 1 });
  await p.start();
  for (let i = 0; i < 4; i++) { p.mic().ends(); await tick(20); }
  assert.equal(p.sent.length, 1);
  assert.equal(p.mics.length, 5);
});

test("a question that comes back unchanged is not repeated forever", async () => {
  const p = page([friend(0, "Which knight?")]);
  await p.start();
  for (let i = 0; i < 9; i++) { p.mic().ends(); await tick(20); }
  assert.ok(p.sent.length <= 4, `${p.sent.length} requests`);
  assert.match(p.el("call-feedback").textContent, /Tap the microphone/);
});

test("without a microphone a friend's move still arrives, but not while typing", async () => {
  for (const typing of [false, true]) {
    const p = page([friend(1, "Waiting."), TURN], { microphone: false });
    p.realTimers = true; // 5 s become 50 ms
    p.call.start();
    p.el("call-text-input").value = typing ? "kni" : "";
    await tick(250);
    assert.equal(p.sent.length, typing ? 1 : 2);
  }
});

test("a refused microphone is not retried, network trouble is retried twice", async () => {
  const p = page([TURN]);
  await p.start();
  p.mic().fails("not-allowed");
  await tick(30);
  assert.equal(p.mics.length, 1);
  assert.match(p.el("call-feedback").textContent, /Type your move/);
  const q = page([TURN]);
  await q.start();
  for (let i = 0; i < 3; i++) { q.mic().fails("network"); await tick(30); }
  assert.equal(q.mics.length, 3);
});

test("a lost reply asks where the game stands instead of listening at the old question", async () => {
  const p = page([TURN, "offline", ask("I play e 5.")]);
  await p.start();
  p.mic().hears("e4");
  await tick(30);
  assert.deepEqual({ ...p.sent.at(-1).form }, { resume: "1", CallId: "web_1", personality: "formal" });
  assert.equal(p.said.at(-1), "I play e 5.");
});

test("gives up after three failures in a row, also between redirects", async () => {
  const p = page([TURN, "<Redirect>/api/voice</Redirect>", 500, 500, 500, TURN]);
  await p.start();
  p.mic().hears("e4");
  await tick(80);
  assert.equal(p.open(), false);
  assert.match(p.said.at(-1), /can't reach ChessNow/);
});

test("a refused or broken connection says so and never claims to be connected", async () => {
  for (const reply of [403, "offline", "<Reject/>", "<Say>Hi</Say>", "<Redirect>/api/voice</Redirect>"]) {
    const p = page([reply]);
    p.call.start();
    await tick(80);
    assert.equal(p.open(), false, String(reply));
    assert.match(p.said.at(-1), /couldn't connect/);
  }
});

test("asks for a sign-in when there is none or it has expired", async () => {
  const p = page([TURN], { token: null });
  await p.start();
  assert.deepEqual(p.signIns, ["voice-call"]);
  assert.equal(p.sent.length, 0);
  const q = page([401]);
  await q.start();
  assert.deepEqual(q.signIns, ["voice-call"]);
  assert.equal(q.storage.sessionToken, undefined);
  assert.equal(q.open(), false);
});

test("the sign-in is never sent outside the voice service", async () => {
  for (const url of ["https://evil.example/api/voice", "//evil.example/api/voice", "/api/games", "/api/voicemail", "/api/voice/../games"]) {
    const p = page([`<Redirect>${url}</Redirect>`]);
    p.call.start();
    await tick(40);
    assert.equal(p.sent.length, 1, url);
  }
});

test("a double click sends once and typing interrupts Thara", async () => {
  const p = page([TURN], { autoSpeak: false });
  p.call.start();
  p.utterances.at(-1).onend();
  await tick(20); // she is still speaking the question
  assert.equal(p.mics.length, 0);
  p.el("btn-call-draw").click();
  p.el("btn-call-draw").click();
  p.call.answer("resign");
  await tick(20);
  assert.equal(p.sent.length, 2);
  assert.equal(p.mics.length, 0);
});

test("nothing happens after hanging up", async () => {
  const p = page([TURN]);
  await p.start();
  const mic = p.mic();
  p.mic().hears("e4");
  p.el("btn-call-hangup").click();
  const said = p.said.length;
  await tick(30);
  mic.hears("e5");
  assert.equal(p.said.length, said);
  assert.equal(p.sent.length, 2);
  assert.equal(p.mics.length, 1);
});

test("muting stops the microphone and unmuting waits for Thara to finish", async () => {
  const p = page([TURN], { autoSpeak: false });
  p.call.start();
  p.utterances.at(-1).onend();
  await tick(20);
  p.el("btn-call-mute").click();
  p.el("btn-call-mute").click();
  assert.equal(p.mics.length, 0);
  p.utterances.at(-1).onend();
  await tick();
  assert.equal(p.mics.length, 1);
  p.el("btn-call-mute").click();
  await tick(20);
  assert.equal(p.mics.length, 1);
});
