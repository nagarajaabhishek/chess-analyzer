/* ═══════════════════════════════════════════════════════
   ChessNow — Browser calls to Thara
   Plays the server's phone instructions (TwiML) the way a phone does: speak, follow
   redirects, stop at a question and send the answer where the question says.
   Loaded before app.js; uses its helpers ($, loadUserSavedGames) at call time.
═══════════════════════════════════════════════════════ */

"use strict";

window.VoiceCall = (() => {
  const VOICE_PATH = "/api/voice";
  const MOVE_PATH = "/api/voice/process_move";
  const PRACTICE_PATH = "/api/voice/practice/answer";
  const MAX_REDIRECTS = 6;
  const MAX_FAILURES = 3;       // in a row, then the call ends
  const MAX_SILENCES = 3;       // in a row, then we stop listening until asked
  const REPLY_TIMEOUT = 20000;  // ms

  let call = null;          // the running call; replies for an older one are ignored
  let finishSpeech = null;  // ends the sentence being spoken

  // ── Reading a reply ─────────────────────────────────

  /** What to do, in order, up to the first element that ends the reply. */
  function read(elements) {
    const say = [];
    for (let i = 0; i < elements.length; i++) {
      const el = elements[i];
      if (el.tagName === "Say") say.push(el.textContent.trim());
      else if (el.tagName === "Redirect") return { say, redirect: el.textContent.trim() };
      else if (el.tagName === "Hangup") return { say, hangup: true };
      else if (el.tagName === "Gather") {
        const reminder = [...el.children].filter(c => c.tagName === "Say").map(c => c.textContent.trim());
        return {
          say: say.length ? say : reminder,
          question: {
            action: el.getAttribute("action") || MOVE_PATH,
            timeout: Number(el.getAttribute("timeout")) || 5,
            onSilence: [...elements].slice(i + 1).find(e => e.tagName === "Redirect")?.textContent.trim() || "",
          },
        };
      } else throw new Error(`Unexpected instruction: ${el.tagName}`);
    }
    throw new Error("The reply ended without a next step");
  }

  function parse(xml) {
    const root = new DOMParser().parseFromString(xml, "application/xml").documentElement;
    if (root?.tagName !== "Response") throw new Error("Not a voice reply");
    return read([...root.children]);
  }

  // ── Talking to the server ───────────────────────────

  async function post(url, params) {
    const target = new URL(url, location.href);
    // The sign-in goes along, so never follow an address outside the voice service
    if (target.origin !== location.origin || !`${target.pathname}/`.startsWith(`${VOICE_PATH}/`)) {
      throw new Error("Unexpected address in a voice reply");
    }
    const body = new URLSearchParams(params);
    if (call.id) body.set("CallId", call.id);
    const c = call;
    if (target.pathname === VOICE_PATH) {
      if (call.elo) body.set("elo", call.elo);
      body.set("personality", call.personality);
    }
    const res = await fetch(target.pathname + target.search, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": `Bearer ${localStorage.getItem("sessionToken")}`,
      },
      body: body.toString(),
      signal: AbortSignal.timeout(REPLY_TIMEOUT),
    });
    if (res.status === 401) throw Object.assign(new Error("Signed out"), { signedOut: true });
    if (!res.ok) throw new Error(`Voice server answered ${res.status}`);
    c.id = res.headers.get("X-Call-Id") || c.id; // joins the turns of one call in the log
    return parse(await res.text());
  }

  /** Send something and play the reply until Thara asks a question or hangs up. */
  async function request(url, params = {}) {
    const c = call;
    c.question = null;
    stopListening();
    showState();
    try {
      for (let i = 0; i <= MAX_REDIRECTS; i++) {
        const step = await post(url, params);
        if (c !== call) return;
        if (step.question) {
          c.question = step.question;
          c.failures = 0;
          c.connected = true;
          $("call-status").textContent = "Connected";
          showState();
        }
        await speak(step.say.join(" "));
        // The caller may have hung up, or answered before the end of the sentence
        if (c !== call || (step.question && c.question !== step.question)) return;
        if (step.question) return listen();
        if (step.hangup) return end();
        url = step.redirect;
        params = {};
      }
      throw new Error("Too many redirects");
    } catch (err) {
      if (c === call) await recover(err);
    }
  }

  async function recover(err) {
    const c = call;
    console.error("Voice call:", err);
    if (err.signedOut) {
      localStorage.removeItem("userPhone");
      localStorage.removeItem("sessionToken");
      end();
      return signInFirst();
    }
    c.failures++;
    if (!c.connected || c.failures >= MAX_FAILURES) {
      await speak(c.connected ? "Sorry, I can't reach ChessNow. Please call again to continue your game."
                              : "Sorry, I couldn't connect the call.");
      if (c === call) end();
      return;
    }
    await speak("Sorry, I lost the connection. Let me check the board.");
    // The move may or may not have been saved, so ask where the game stands
    if (c === call) await request(VOICE_PATH, { resume: "1" });
  }

  // ── Speaking ────────────────────────────────────────

  function voice() {
    const voices = window.speechSynthesis.getVoices().filter(v => v.lang.startsWith("en"));
    const preferred = [/Google US English/i, /Microsoft Zira/i, /Samantha/i, /Karen/i, /Moira/i, /Tessa/i, /Susan/i, /female/i];
    for (const name of preferred) {
      const match = voices.find(v => name.test(v.name));
      if (match) return match;
    }
    return voices[0];
  }

  function speak(text) {
    stopSpeaking();
    if (!text) return Promise.resolve();
    $("call-feedback").textContent = text;
    if (!window.speechSynthesis) return Promise.resolve();
    return new Promise(resolve => {
      // Some browsers never report the end of a long sentence
      const timer = setTimeout(() => finish(), 4000 + text.length * 120);
      const finish = finishSpeech = () => {
        clearTimeout(timer);
        if (finishSpeech === finish) finishSpeech = null;
        resolve();
      };
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = "en-US";
      const chosen = voice();
      if (chosen) utterance.voice = chosen;
      utterance.onend = utterance.onerror = finish;
      window.speechSynthesis.speak(utterance);
    });
  }

  function stopSpeaking() {
    window.speechSynthesis?.cancel();
    finishSpeech?.();
  }

  // ── Listening ───────────────────────────────────────

  /** Some questions have the server act on a silence: a friend may have moved, or a puzzle
      or the first question goes on without an answer. It counts those silences itself. */
  const serverActsOnSilence = () =>
    /[?&]heard=|^\/api\/voice\/(practice|menu)\b/.test(call.question?.onSilence || "");

  function listen() {
    stopListening();
    const c = call;
    if (!c?.question || c.paused) return;
    c.question.since ??= Date.now();
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (c.muted || c.noMicrophone || !Recognition) {
      $("call-feedback").textContent = c.muted ? "Muted. You can still type your move." : "Type your move below.";
      if (serverActsOnSilence()) c.timer = setTimeout(silence, c.question.timeout * 1000);
      return;
    }

    const rec = c.recognition = new Recognition();
    let problem = "";
    rec.continuous = false;
    rec.interimResults = false;
    rec.lang = "en-US";
    rec.onstart = () => { if (rec === c.recognition) $("call-feedback").textContent = "Listening…"; };
    rec.onerror = e => { problem = e.error; };
    rec.onresult = e => { if (rec === c.recognition) answer(e.results[0][0].transcript, true); };
    rec.onend = () => { // always comes last, with or without a result or an error
      if (rec !== c.recognition || c !== call) return;
      c.recognition = null;
      if (!problem || problem === "no-speech" || problem === "aborted") return silence();
      if (problem === "network" && ++c.micFailures < 3) {
        c.timer = setTimeout(listen, 1000);
        return;
      }
      c.noMicrophone = true;
      listen();
    };
    try {
      rec.start();
    } catch (err) {
      console.error("Speech recognition:", err);
      c.noMicrophone = true;
      listen();
    }
  }

  function stopListening() {
    if (!call) return;
    clearTimeout(call.timer);
    const rec = call.recognition;
    call.recognition = null; // its late events are ignored
    try { rec?.abort(); } catch (_) {}
  }

  function silence() {
    const c = call;
    if (!c?.question) return;
    if ($("call-text-input").value.trim()) return waitForTyping();
    const next = c.question.onSilence;
    const serverActs = serverActsOnSilence();
    // The browser gives up listening after a few seconds, a puzzle allows more time to think
    if (serverActs && Date.now() - c.question.since < c.question.timeout * 1000 - 500) return listen();
    if (serverActs && next !== c.lastSilence) c.silences = 0;
    c.lastSilence = next;
    if (++c.silences >= MAX_SILENCES) {
      c.paused = true;
      $("call-feedback").textContent = "Tap the microphone or type your move.";
      return;
    }
    if (serverActs) request(next);
    else listen();
  }

  /** They are typing: leave them alone, and look again in a moment. */
  function waitForTyping() {
    stopListening();
    call.timer = setTimeout(silence, call.question.timeout * 1000);
  }

  // ── What the caller does ────────────────────────────

  /** Send an answer. Returns false if Thara cannot take one right now. */
  function answer(text, spoken = false) {
    const c = call;
    if (!c?.question) return false;
    const { action } = c.question;
    const menu = action.split("?")[0] !== MOVE_PATH;
    // 1 resigns a game and 4 leaves a puzzle, so a misheard number must not count as the key
    const key = /^\d$/.test(text) && (!spoken || (menu && action.split("?")[0] !== PRACTICE_PATH));
    c.silences = c.micFailures = 0;
    c.lastSilence = "";
    c.paused = false;
    c.question = null; // before stopping the speech, which would start listening
    stopSpeaking();
    $("call-feedback").textContent = spoken ? `You said: "${text}"` : "One moment…";
    request(action, key ? { Digits: text } : { SpeechResult: text });
    return true;
  }

  function showState() {
    const menu = call?.question && call.question.action.split("?")[0] !== MOVE_PATH;
    document.querySelectorAll("#call-action-buttons button").forEach(b => { b.disabled = !call?.question || menu; });
    $("btn-call-text-send").disabled = !call?.question;
  }

  function showMute() {
    $("btn-call-mute").classList.toggle("muted", !!call?.muted);
    $("btn-call-mute").textContent = call?.muted ? "🔇" : "🎙️";
  }

  function toggleMute() {
    const c = call;
    if (!c) return;
    if (c.paused || c.noMicrophone) c.muted = false; // the button wakes the microphone up
    else c.muted = !c.muted;
    c.paused = c.noMicrophone = false;
    c.silences = c.micFailures = 0;
    showMute();
    if (c.muted) stopListening();
    if (!finishSpeech) listen(); // else it starts when Thara has finished
  }

  function signInFirst() {
    window.openSignIn("voice-call");
  }

  function start() {
    if (call) return;
    if (!localStorage.getItem("sessionToken")) return signInFirst();
    call = {
      elo: $("difficulty-select")?.value || "",
      personality: $("personality-select")?.value || "formal",
      id: "", question: null, connected: false, muted: false, paused: false, noMicrophone: false,
      failures: 0, silences: 0, micFailures: 0, lastSilence: "", recognition: null, timer: 0,
    };
    $("call-avatar").textContent = "👩🏼‍💼";
    $("call-status").textContent = "Calling Thara…";
    $("call-feedback").textContent = "Connecting…";
    $("call-text-input").value = "";
    $("voice-call-overlay").classList.remove("hidden");
    showMute();
    const c = call;
    // Speak at once: some browsers only allow speech that starts from a tap
    speak("Calling Thara.").then(() => { if (c === call) request(VOICE_PATH, { resume: "1" }); });
  }

  function end() {
    if (!call) return;
    stopListening();
    call = null;
    stopSpeaking();
    $("voice-call-overlay").classList.add("hidden");
    loadUserSavedGames();
  }

  function init() {
    // btn-games-call lives on the games list page; the other two are on the analysis board.
    const buttons = ["btn-desktop-call", "btn-mobile-call", "btn-games-call"].map($).filter(Boolean);
    if (window.Capacitor?.isNativePlatform?.()) {
      // The app is bundled without a server address, so it cannot reach Thara yet
      buttons.forEach(b => b.classList.add("hidden"));
    } else {
      buttons.forEach(b => b.addEventListener("click", start));
    }
    $("btn-call-hangup").addEventListener("click", end);
    $("btn-call-mute").addEventListener("click", toggleMute);
    // On-screen equivalents of the phone keys, for callers with no keypad
    for (const word of ["resign", "draw", "takeback"]) {
      $(`btn-call-${word}`).addEventListener("click", () => answer(word));
    }
    const input = $("call-text-input");
    const send = () => {
      const text = input.value.trim();
      if (text && answer(text)) input.value = "";
    };
    $("btn-call-text-send").addEventListener("click", send);
    input.addEventListener("keydown", e => { if (e.key === "Enter") send(); });
  }

  return { init, start, end, answer, toggleMute, read };
})();
