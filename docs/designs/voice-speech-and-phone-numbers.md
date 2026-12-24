# ChessNow Voice: understanding speech and matching phone numbers

**Author:** Abhishek Nagaraja (drafted with Claude) · **Date:** 2026-12-23 · **Status:** approved 2026-12-23, implemented

## The problem

A ChessNow caller plays by voice alone, so a misheard move or a lost game cannot be spotted on a screen. Two faults break that trust.

1. **Speech.** The server glues a sentence into one string and swaps letters inside it. As a result "d four" fails, "b takes c4" can move the bishop, "I don't want to resign" resigns, "no, don't play it" plays the move, and a pawn that promotes by capturing cannot finish its move. Worse, "press 1 for yes" pressed a moment late resigns, because after a pause key 1 means resign again.
2. **Identity.** Accounts are keyed by whatever digits arrive. Twilio sends `+15550001111`; people type `5550001111` on the website. These become two accounts, so phone games are missing on the web and a challenge never reaches the friend's phone.

## Goals

- Each phrase in the voice guide works with digits, number words or NATO letters.
- When the words fit more than one move, or include words we do not know, ask. Never guess silently.
- A sentence that only mentions a command never ends a game.
- An open question owns the next key press or answer until it is settled.
- One US or Canadian number means one account, however it is typed.
- Existing split accounts can be joined without losing a game.

## Non-goals

- The browser call client (`client/static/app.js`), friend-game announcements and ratings, Thara's draw policy, and Whisper streaming. Each is a separate change.
- International sign-in on the website.
- Callers who hide their number. They currently share one account; that remains a known risk.
- Any language model in move parsing.
- Sign-in hardening (daily limits, and mock sign-in being on by default when Twilio settings are missing). Real, but separate.

## Overview

Two small modules with no Flask or database dependency take over the two jobs.

```
Twilio text ──> speech_moves.interpret(text, board) ──> play / ask / menu / unknown ──> existing TwiML replies
raw number  ──> phone_numbers.canonical(raw)        ──> account key used everywhere
```

### Reading a sentence

The sentence is split into words, and each word keeps its own meaning. Number words count as digits. Sound-alikes such as "for" or "to" count as digits only directly after a file letter, because "knight to f3" also contains "to". "Bishop" is a piece; the single letter "b" is a file. Written notation with a capital, such as `Bxc4`, means a bishop, unless a b-pawn could make the same capture; then we ask.

What was understood (piece, starting file or square, destination, capture, promotion piece) becomes a filter over the legal moves:

| Legal moves left | Unknown words in the sentence? | Result |
|---|---|---|
| One | No | Play it |
| One | Yes | "I heard ... yes or no?" |
| Several, same pawn and square | Either | Ask which promotion piece |
| Several | Either | "Which knight?" |
| None | Either | Say it is not legal; play nothing |

"Unknown" includes negations and question words, so "don't castle" and "can I castle" never castle. A destination is required before anything plays, and "takes d5" with no piece named considers every piece, not only pawns. A piece named before the capture word moves; one named after it is the piece being taken and must really be there. A promotion piece must follow the destination or the word "promote" or "equals".

If a stated detail contradicts every legal move, the detail is never dropped to force a match. The one relaxation: "b takes c4" with no b-pawn capture but a legal bishop capture asks about the bishop.

### Commands and answers

Resign, draw and takeback act only when the whole sentence is that command, allowing polite filler ("I resign", "please take that back"). If the word merely appears, the caller hears: "I heard the word resign. To resign, say: I resign." Nothing changes.

While a yes/no, "which one" or promotion question is open, keys and answers belong to that question. Silence repeats it. A complete new move replaces it; a board question is answered and then the question is repeated. This also repairs yes/no prompts in the browser client, which re-requests `/api/voice` after each prompt.

In yes/no questions, a "no" word wins over a "yes" word. An unclear answer repeats the question instead of dropping the move.

### Phone numbers

The account key stays digits only, always with the country code. Ten digits typed on the website become `1` plus those digits. A number starting with `+`, as Twilio sends, is trusted as complete. Website sign-in and challenges accept US and Canadian numbers only, and say so; today other numbers are accepted but the code is texted to a wrong `+1` number.

Matching numbers properly means a challenge now reaches a real person, and today a challenge ends whatever game that person is playing. So a challenge to someone in a game with moves is refused: "Your friend is in the middle of a game. Try again later."

Accounts already split are joined by a script that the owner runs once, after the new server is live. It previews by default and changes data only with `--apply`.

## Alternatives considered

- **Add more replacements to the current string.** Smallest change, but "b" and "bishop" have already become the same letter by then, so silent wrong moves remain.
- **Send speech to a language model.** Handles more phrasing, but adds delay and cost to every move and can return a plausible wrong move.
- **Always confirm every move.** Safe, but doubles the length of each turn.
- **Store numbers as `+1555...`.** Clearer, but every existing row and signed-in browser would have to change, not only the split ones.
- **Join accounts automatically at startup.** No manual step, but an irreversible edit to production data would run with no preview.

## Detailed implementation plan

### `server/speech_moves.py` (new)

Pure functions over text and a `chess.Board`.

- `tokenize(text) -> list[Token]`: drop `. , ? !`, split on spaces and hyphens, split joined squares (`e4`, `e2e4`), lower-case. Map NATO words, number words one to eight, piece names (`night`, `nite`, `horse` = knight), capture words (`take(s)`, `capture(s)`, `x`).
- Sound-alike ranks (`for`, `fore` = 4; `to`, `too`, `two` = 2; `won` = 1; `ate` = 8; `tree`, `free` = 3) apply only directly after a file, and `to` only when no square follows it.
- Sound-alike files (`see`, `sea` = c; `bee`, `be` = b; `dee` = d; `gee` = g) apply only directly before a rank. `before`, `befour` = b4.
- Single `n`, `q`, `k`, `r` are pieces. Single `a` to `h` are files. `a` is a file after a piece name or before a rank or capture word; otherwise it is the article.
- Filler, ignored without lowering confidence: move, play, my, the, a (article), to, on, from, at, with, please, i, check, checkmate, mate, uh, um. Any other word is unknown.
- `interpret(text, board) -> Interpretation(kind, moves)`, `kind` one of `play`, `confirm`, `which`, `promotion`, `illegal`, `unknown`:
  1. If the text is one word with no spaces and is valid SAN or UCI, `play` it. Exception: when a leading `B`/`b` fits both a bishop and a b-pawn capture, return `which`.
  2. Castling (`castle`, `castles`, `castling`, `O-O`, `O-O-O`): kingside, king side, short; queenside, queen side, long. A stated illegal side is `illegal`. No side: kingside if legal, else `confirm` queenside. Any word beyond side and filler, including a square: `confirm`.
  3. Otherwise build the filter and apply the table. No destination: `unknown`. No piece and no capture: pawn, unless a full starting square is given. A file directly before a capture word means that file's pawn.
  4. Moves differing only in promotion piece return `promotion`. If two pawns fit, `which` comes first, one entry per starting square, then the promotion question.
- `command(text) -> (name, certain)`, matched on raw words. Certain phrases, after removing please/uh/um: resign: "resign", "I resign", "I want to resign", "resign the game"; draw: "draw", "offer a draw", "I offer a draw", "accept the draw", "I accept the draw"; takeback: "takeback", "take back", "take that back", "take it back", "undo". Any other sentence holding a command word is uncertain.
- `yes_no(text, extra_yes=()) -> True | False | None`, whole words. No: no, nope, not, don't, never, cancel, wrong, "try again". Yes: yes, yeah, yep, sure, correct, play. No wins.
- `promotion_piece(text) -> q | r | b | n | None`, whole words; `None` if there is a negation or more than one piece.

### `server/phone_numbers.py` (new)

- `canonical(raw) -> str`: digits; when `raw` has no `+` and is ten digits, prefix `1`. Empty stays empty.
- `canonical_nanp(raw) -> str | None`: the same, but returns `None` unless the result is `1` + a ten-digit number whose area code starts 2-9.
- Stored keys are never passed back through `canonical`, because a foreign key can also be ten digits long.

### `server/app.py`

- `process_voice_move`: replace the replacement chains, castling, SAN, UCI, promotion and ambiguity blocks with `interpret`. Order: board questions, open question, commands, turn check, move. Both `illegal` and `unknown` say "Sorry, ... is not a legal move."
- Open questions: a helper `_pending_prompt(game, board)` returns the TwiML for whichever of `pending_confirmation_uci`, `pending_promotion_uci` or `pending_ambiguous_moves` is set. `voice_call` returns it instead of "What is your move?", so silence repeats the question. `process_voice_move` sends keys and speech to the open question first. Every played move, takeback and refusal clears all three fields.
- The "which" menu accepts a lone starting square or file, or a key. Negation or no match repeats it. Prompts keep starting with "Which " and keep the `process_promotion` action, because the browser client detects menus by them.
- `process_voice_promotion` uses `promotion_piece`; `voice_confirm_move` uses `yes_no`. Unclear answers are tried as a new move, then repeat the question.
- `voice_play_again` uses `yes_no` with "again" as an extra yes; unclear repeats the question once, then says goodbye.
- An uncertain resign or draw says "I heard the word resign. To resign, say: I resign." and changes nothing. Key 1 still resigns when no question is open.
- Board questions keep their current matching, but run on tokenized text so "what's on e four" works.
- Twilio routes (`voice_call`, `voice_calibrate`, `process_voice_move`, `process_voice_promotion`, `voice_confirm_move`, `voice_play_again`, `voice_call_status`) use `canonical(From)`, keeping today's `test_phone` fallback (`None` in `voice_call_status`).
- `auth_phone`, `auth_verify` and the opponent in `voice_challenge` use `canonical_nanp` and return 400 with "Please enter a US or Canadian phone number." The caller's own `phone` in signed-in routes and `/api/analyze` uses `canonical`, then is compared with the token as today.
- The three SMS senders use `+` plus the stored key, without adding `1`.
- `voice_challenge`: before creating anything, return 409 with the message above if the friend has an unfinished game with moves. A never-started game is still replaced.
- `_parse_piece_and_target` is deleted.

### `server/scripts/merge_phone_accounts.py` (new)

- Does not import `app`, because that import alters the database. Requires `DATABASE_URL`, exits without it, and prints the host and database name.
- Joins a user only if the key is ten digits with an area code starting 2-9, it owns at least one game (`games.user_phone`), and it has no `call_logs` row. Owning a game without a call means the person signed in on the web, with a code sent to `+1`. Other ten-digit accounts are listed and left alone: some may be foreign numbers.
- Per account, in one transaction: create the 11-digit user if missing. Rating: if the 11-digit account has no finished voice game, take the ten-digit rating; otherwise keep its own. Opt-out is kept if either opted out. Repoint `games.user_phone`, `white_phone`, `black_phone`, `draw_offered_by`. Delete the old user last.
- Aborts only `voice_bot`/`voice_pvp` games that are unfinished and either have the same person on both sides, or have no moves while another unfinished game has moves. Sets both acknowledged flags on them, so nobody hears about it.
- Uses SQL statements, not ORM deletes: `User.games` cascades and could remove the games being moved.
- Preview prints counts, both ratings and masked numbers. Safe to run twice.

### Tests

- `server/tests/test_speech.py`, `test_phone_identity.py`: remove each `xfail` mark as its case passes. No assertion is weakened.
- `server/tests/test_speech_moves.py` (new): for a set of positions, every legal move spoken in digit, word and NATO form is played or asked about, and never plays a different move. Also every counter-example from the design review.
- `server/tests/test_merge_phone_accounts.py` (new): preview changes nothing; rename, join, opt-out, unfinished games, foreign caller, challenged-only account, analysed games with result `*`, second run.

### Documentation

- `client/static/pages/voice-commands.html` already describes the intended behaviour; no change. `README.md`: add the test command.

### Release order

1. Deploy the server. 2. Back up the database. 3. Run the script without `--apply` and read the counts. 4. Run it with `--apply`. Between 1 and 4, games on ten-digit accounts are not visible on the web; nothing is deleted.
