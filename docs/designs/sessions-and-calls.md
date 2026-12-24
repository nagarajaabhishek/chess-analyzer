# System design: sign-ins, calls, connections and storage

**Status:** approved 2026-12-23; steps 1 to 4 implemented
**Relates to:** [voice-browser-calls.md](voice-browser-calls.md)

## 1. Today

One Python process (`python app.py`, threaded) with one database: Postgres when `DATABASE_URL` is set, else SQLite.

| Thing | Where it lives | Survives a restart |
| --- | --- | --- |
| Games, unanswered questions, players | Database | Yes |
| Sign-ins (30 days) | Memory; the token also in the browser's `localStorage` | **No: everyone is signed out** |
| Sign-in codes and their limits | Memory | **No** |
| Phone call log (`call_logs`) | Database: one row per call with totals | Yes |
| Web calls | **Not logged** | n/a |
| Lock that keeps friend games consistent | Memory, one process | Released |

Also found:
- There is no way to sign out on the server.
- Callers with a hidden number all become `test_phone` or Twilio's stand-in number, so they share one player and game.
- A second server process would break sign-ins, the friend-game lock, analysis progress and the live-audio secret.

Three separate things are called "session". This design keeps them apart: a **sign-in** (who you are, 30 days), a **call** (one conversation, minutes) and a **game** (until it ends, across calls).

## 2. Sign-in storage

| Option | For | Against |
| --- | --- | --- |
| **A. Database table (recommended)** | Survives restarts, works with several processes, can be revoked, nothing new to run | One small query per request |
| B. Signed token, nothing stored | No query | Cannot be revoked before it expires |
| C. Redis | Fast, expires by itself | Another paid service for very little load |

**A in detail.** `auth_sessions`: hash of the token, phone number, created, expires. Only the hash is stored, so a leaked database does not let anyone sign in. Expired rows are deleted when a new code is requested. Sign-in codes stay in memory: they last five minutes, and after a restart the user asks for another. A sign-out route deletes the row. Everyone signs in once more after this ships.

## 3. Call logs

| Option | Shows | Cost |
| --- | --- | --- |
| A. One row per call, web included | How many calls, how long, how many misheard | Smallest |
| **B. A, plus one row per turn without the words (recommended)** | Also where calls go wrong: which step, what result, how slow | A few dozen small rows per call |
| C. B, plus what the caller said | Also why speech was misheard | Stores people's speech; needs notice, consent and deletion |

**B in detail.** `call_logs.call_type` is `inbound` for phone calls and `web` for web calls; web calls are left out of the phone figures. For a web call the server makes the call number and the page sends it back; it is accepted only for the signed-in player it was given to. `call_turns`: call, time, step (`voice`, `process_move`, `confirm_move`, ...), result (`played`, `confirm`, `command`, `misheard`, `silence`, `error`, `other`), speech confidence, server time in milliseconds. No words, moves or numbers. Turns are deleted after 90 days; call rows are kept.

A failed log write must never break a call.

## 4. Connection type

| Option | For | Against |
| --- | --- | --- |
| **A. One request per turn (recommended, as today)** | Works for phone and web with the same server code; a dropped connection loses nothing | Cannot interrupt Thara mid-sentence by voice; waiting for a friend means asking again |
| B. WebSocket for web calls | Friend's move arrives at once | Second path to build and test; reconnecting; state per connection |
| C. Live audio stream (Twilio Media Streams, or a voice model) | Natural conversation, interruptions | Running cost per minute; audio leaves for a speech service or heavy processing on our server |

Moves are short and minutes can pass between them, so A fits chess. An experimental live stream exists in the server (`TWILIO_USE_LOCAL_WHISPER`), switched off. It should stay off. Move to C only if measured turns show speech recognition is the main reason calls fail.

## 5. Where call state lives

**Recommended: in the database, never in the connection.** The game row already holds the position and the unanswered question, so a caller can hang up, change from phone to web, and continue. The page keeps only its sign-in token and the current call number.

**One process for now.** The friend-game lock works only inside one process. Before running two, it must become a database row lock. That is a later step; until then the server must stay at one process, and the README should say so.

## 6. Hidden numbers

A caller without a number gets an unrated guest game for that call, and Thara says so. It is closed when Twilio reports the end of the call, or after 6 hours. Guests get no text messages.

## 7. Later, only if needed

Several server processes; playing on the web without signing in; live audio.

## 8. Decisions approved by the owner

Sign-ins in the database; turn logs without the words, kept 90 days; one request per turn; web calls need a sign-in.
