# Browser calls that work

**Status:** approved 2026-12-23, implemented
**Scope:** the "Call Thara" call in the web page (`client/static/app.js`, voice section) and who the server lets in (`server/app.py`). Step 1 of [sessions-and-calls.md](sessions-and-calls.md). The direct phone call is the main product; the browser call is the alternative for people who cannot or do not want to dial.

## 1. Problems, reproduced in the real page with simulated speech

| # | What happens | Cause |
| --- | --- | --- |
| 1 | With Twilio's signature check on, as in production, every web call is refused (403). The page still says "Connected to Thara", then "I made a move." | A browser cannot sign requests like Twilio; the page ignores the status |
| 2 | "I made a move." after the caller's own move and after "help" | The page reads the first `<Say>` and ignores `<Redirect>`, which carries the message |
| 3 | After a game, "Would you like to play another game?" hangs up at once | The page ends the call if the reply contains `Hangup` anywhere, even after a question |
| 4 | After one silence the call stays open but no longer listens | `no-speech` is not handled |
| 5 | With the microphone refused, it retries every second forever | Every other error restarts listening |
| 6 | Without a sign-in all visitors share one player, `test_phone`, and one game | The page's fallback number |
| 7 | Where unsigned requests are accepted, anyone can act as any number. In a test, a stranger resigned someone's game | The server trusts `From` |

Number 7 is why number 1 cannot be fixed by letting web requests through.

From reading the code, not reproduced: a double click sends two moves; a reply that arrives after hanging up is still acted on; typing is offered only where speech recognition is missing.

## 2. Server: who is calling

`twilio_webhook` stays for `call_status`. The six conversation routes (`/api/voice`, `calibrate`, `process_move`, `process_promotion`, `confirm_move`, `play_again`) use a new `voice_caller` decorator:

1. Request has `Authorization: Bearer …`: the session token must be valid. The caller is the token's phone number. `From` and `CallSid` in the request are ignored. Invalid or expired: 401.
2. Otherwise: Twilio's signature is required exactly as today, and the caller is `From`.

The routes read the caller from one place (`request.caller_phone`, `request.call_sid`) instead of each reading `From`; the call-log helpers do the same. Web calls never get the live-audio reply. `/api/voice/stream` and SMS are unchanged.

The token is accepted only in the header, never in the address, so it does not reach logs. CORS already allows that header. Problem 7 remains on a server that accepts unsigned requests, which is for local development only.

If Thara has not answered the caller's last move, for example after a lost reply, `process_move` sends the caller to `/api/voice` first, so nobody can play her move.

**Calling back continues the game.** `force_new` is removed: it dropped an unfinished game on every web call. With `resume=1` the server names the opponent and Thara's last move.

## 3. Page: behave like a phone

The voice section moves to `client/static/js/voice-call.js`, with a pure function that turns a reply into steps, so it can be tested in Node.

**Reading a reply**, in order, as Twilio does: speak each `<Say>`; at `<Redirect>`, request that address with the token, only inside `/api/voice` on the same site (at most 6 until the next question); at `<Gather>`, stop and listen, and send the answer to its `action`; `<Hangup>` ends the call only when it is reached. The prompt inside a `<Gather>` is spoken only if nothing was said before it. A reply that ends without a next step is an error. "I made a move." is removed.

**Digits:** an answer that is one digit is sent as a key press, except when it was spoken on the main prompt, where 1 resigns.

**Choices:** the chosen strength and style go with every `/api/voice` request, so redirects keep them.

**Silence:**
- Friend game (the redirect after the `<Gather>` carries `heard=`): follow that redirect, as a phone does. The server then reports the friend's move or ends a long wait. When only typing is possible, this happens after the `<Gather>`'s timeout, unless something is being typed. The same applies when muted. If the same address comes back three times, stop as below.
- Otherwise: listen again without speaking. After three silent rounds, stop and show "Tap the microphone or type your move".

**Microphone errors:** refused or missing: show the typing box and stop retrying. Network errors: try twice more, then the same.

**Typing** is always offered. Sending typed text stops Thara's speech.

**One request at a time:** Send, Resign, Draw and Takeback are disabled while one is running. Replies or speech events from an older call are ignored.

**Menus:** Resign, Draw and Takeback are disabled when the `<Gather>` action is not `process_move`.

**Signing in:** pressing Call without a sign-in opens the existing sign-in box and then starts the call. `test_phone` is removed from the page.

**Errors:** 401: forget the sign-in, end the call, open the sign-in box. Any other failure when connecting: "Sorry, I couldn't connect the call.", then end. During a game: "Sorry, I lost the connection. Let me check the board.", then ask `/api/voice` where the game stands, because the move may have been saved; after three in a row, end the call. The game is saved.

## 4. Tests

- Server: token works and `From`/`CallSid` are ignored; expired, unknown and missing tokens; signature still required without a token and still accepted for phones; a stranger cannot act on another number; every conversation route is covered by one parametrised test; `call_status` rejects tokens.
- Page, in Node: redirects, hangup after a question, reminder rule, menus, redirect limit, silence rules, late replies, double send.
- Real page with simulated speech, on a server with signatures on: sign in, play, help, promotion, draw, resign, play again, friend game, refused microphone, expired sign-in.
- Real microphones are not tested.

## 5. Not included

- **iPhone app:** it bundles the page without a server address, so its Call button cannot reach the server. It needs a server address and its origin allowed. Until then: hide the button in the app.
- Playing without signing in (see the system design).
- Callers with a hidden number still share one player on the phone line (see the system design).
- `claude/website-bugs-68d000` changes two places in the voice section (checks the reply status). This design covers both, so the merge keeps this version.

## 6. Decisions approved by the owner

1. Web calls need the existing sign-in by text message.
2. The Call button is hidden in the iPhone app until the app can reach the server.
