# ChessNow Voice: puzzles, a learning mode and an agent as backup

**Date:** 2026-12-23 · **Status:** approved 2026-12-24
**Scope:** `server/`, on top of `claude/thara-comments`. Puzzles and lessons use no AI. The agent uses the AI setting already built for comments (local Gemma, or Gemini later). The website changes only in step 6.

## 1. Goal

Today a call can only be a game. A game by ear is long, and a beginner has nowhere to learn how to say a move. This adds two shorter things to do on a call:

- **Puzzles:** hear a position, find the best move, say it.
- **Lessons:** learn to say moves, how the pieces move, and simple checkmates, by doing it.

It also lets people talk normally. Today a phrase the fixed rules don't know gets "Sorry, that is not a legal move" An **AI agent** now steps in there, and only there.

Every position, legal move and answer comes from `python-chess`, the puzzle library or a tested lesson file. Nothing is made up during a call.

## 2. What a caller hears

**Starting.** With no open game, Thara asks: *"Welcome back! Would you like a game, a puzzle or a lesson? Press 1, 2 or 3."* Silence twice starts a game. Everyone gets this question, hidden numbers included. With an open game, the call goes straight to it, as today.

- **"New, casual or rated"** is asked only before someone's first game, not before a puzzle. Someone who says "new" is then asked: *"Would you like a short lesson first, or shall we play?"*
- **During a game against Thara**, "puzzle" or "lesson" gets: *"Let's finish this game first, or say I resign."* A game is never silently left.
- **After a game**, the question becomes *"Another game, or a puzzle?"*

**A puzzle.** A real one from the library:

> "White has: king f 5, rook b 7, pawns c 5, e 6 and h 2. Black has: king g 7, rook f 1, pawns f 7, g 4 and h 5. You are White, and you are in check. Find the best move. Take your time."
> — "King takes g 5"
> "That isn't legal here. Try again."
> — "King g 5"
> "Yes! Black plays pawn to g 3. What now?"
> — "Pawn takes g 3"
> "That's it. Puzzle solved. Another one?"

| Caller says | Key | Thara |
| --- | --- | --- |
| "repeat" | 1 | Reads the position again |
| "hint" | 2 | First names the piece to move, then the square it goes to |
| "show me the answer" | 3 | Says the whole solution, then offers another puzzle |
| "stop", "menu" | 4 | Back to the first question |
| "what's on e 4?" | | Answers, as in a game |

- **Legal but wrong:** *"Not the best move. Try again."* After the second wrong move she offers a hint.
- **Right:** the library's move is right. So is any move that gives checkmate at once.
- **Did you mean:** if Thara is unsure what she heard, or two knights can go there, she asks first. Until that is answered, 1 means yes and 2 means no, as in a game, and the keys above wait.
- **Check** is always announced with the position.
- **Thinking time:** 30 seconds of quiet, then *"Still thinking? Say repeat, hint, or take your time."* After three quiet spells in a row, about 90 seconds, she says goodbye, so nobody pays for a forgotten call.

**A lesson.** Two or three sentences, then a try on a small board:

> "A rook moves in straight lines: along a row or a column, as far as it likes. You have one rook, on a 1. Move it to a 8."

Each lesson has two to four tries. If the caller names a square the piece can't reach, Thara gives the lesson's one-line reminder: *"A rook only moves in straight lines."* Lessons 1, 9 and 11 also ask questions with a spoken answer, such as a square, a number, or "checkmate or stalemate?".

| # | Lesson |
| --- | --- |
| 1 | The board: letters, numbers and naming squares |
| 2 | Saying a move, and what to do when Thara mishears |
| 3–8 | Rook, bishop, queen, king, knight, pawn |
| 9 | Taking a piece, and what pieces are worth |
| 10 | Check and three ways out |
| 11 | Checkmate and stalemate |
| 12 | Castling and promotion |

After lesson 12, Thara moves the caller on to checkmate-in-one puzzles. Later (not in this design): memory training, such as "what colour is e 4?" and following moves without a board.

## 3. The puzzle library

**Source:** the Lichess puzzle database: 6.2 million puzzles, CC0 (free for any use, no credit needed; we credit Lichess anyway). It is one 311 MB download, made once on a developer's computer, never by the server.

`server/scripts/build_puzzles.py` keeps a puzzle only if:

- it has at most 10 pieces, kings included, when the caller starts
- the caller makes at most 2 moves
- it has been played at least 500 times, is liked (popularity 80 or more) and has a settled rating (deviation 100 or less)
- it promotes to a queen or not at all
- Stockfish agrees that the first move is best

It takes up to 400 per 100 rating points, preferring fewer pieces at lower ratings, and writes `server/data/puzzles.csv` with id, position, moves, rating and themes: about 5,000 puzzles, under 1 MB, committed and read into memory at start.

**Is that realistic?** In samples of 50, at ratings of about 1,240 to 1,700:

| Topic | 10 pieces or fewer | …and at most 2 moves |
| --- | --- | --- |
| Mixed | 8 | 3 |
| Pawn endings | 38 | 13 |
| Rook endings | 28 | 14 |
| Queen endings | 32 | 22 |

Even 1 in 20 of 6.2 million is far more than 5,000. **Not known yet:** how many easy ones (below 1,000) pass. The script prints the count per level. If a level has fewer than 100, we decide then whether to allow 12 pieces there.

## 4. How it works

**New routes**, so the game code stays as it is:

- `/api/voice/menu` handles the first question and the one after a game. It looks for "puzzle", "lesson" and "game" before yes or no, because "no, a puzzle" must not end the call. "Another one" counts as yes.
- `/api/voice/practice` speaks the current puzzle or lesson step.
- `/api/voice/practice/answer` takes the reply.

`/api/voice` creates games itself, so choosing a game goes to `/api/voice?start=game`, which skips the menu. The strength question and "Starting a new game" pass it on too. Otherwise callers would loop back to the menu.

All three use the existing `voice_caller` check, so they work for phone and browser calls. "King g 5" is understood by the existing `speech_moves.interpret`. It only classifies: the "did you mean" and "which knight" questions belong to games today, so practice gets its own. It also works on lesson boards without kings (checked).

**State.** One new table, `Practice`, one row per caller: kind (puzzle or lesson), item id, moves made so far, wrong tries, hints, open question, `call_sid`, time. The row belongs to one call: after a dropped call, the menu offers *"Shall we go on with your puzzle?"* for one hour. Every answer address carries a step number. An old number only repeats the current prompt, so a repeated request can't be judged against the next move or use up two hints. Row changes use the live-games lock.

**Browser calls** need a small change in `client/static/js/voice-call.js`: on practice pages, follow the server after silence (today it does so only in friend games), and stop treating a spoken "1" to "4" as a key press, so a misheard "4" can't end a puzzle.

**Errors and hang-ups.** After a server error in a puzzle or lesson, the call returns to `/api/voice/practice`, not to the game. When a hidden number's call ends, its practice rows are deleted; a daily clean-up catches any that were missed.

**Progress**, on `User`: `puzzle_level` and `lessons_done`. A second table, `PuzzleResult` (caller, puzzle id, result, time), stops repeats.

- **Start level:** the caller's rating minus 200, kept between 600 and 2,000, because solving by ear is harder. This is a guess to adjust after real calls.
- **Up 50** when solved without help, **down 50** when the answer was shown, otherwise unchanged. The next puzzle is the unseen one nearest that level.
- It never touches the game rating.
- **Hidden numbers** can use everything, but nothing is kept after the call. `merge_phone_accounts.py` must carry over both new tables and both new `User` columns, keeping the newer `Practice` row and the higher progress.
- **The two `User` columns need the start-up migration** other columns use (`ALTER TABLE` in `app.py`). New tables are created by themselves, new columns are not, and without this every call would fail online.

**Friend games.** While waiting for a friend's move, a caller can say "puzzle". Between puzzles, and at least every quiet spell, Thara checks the game: *"Your friend has moved. Let's go back to your game."* The three-day rule is unaffected.

**Lessons** live in `server/lessons.py` as data: text, position, accepted moves or spoken answers, and the one-line reminder. We write the words ourselves. Lichess's own lesson texts are AGPL-licensed, so we use only the order of topics as a guide.

**Failures.** If the puzzle file is missing or empty, the menu offers only a game or a lesson, and the server logs it. Calls never depend on Stockfish here.

## 5. Rules first, agent as backup

1. **The rules go first**, exactly as today: moves, keys, plain commands and open questions. They are instant, free and predictable, and handle most replies.
2. **The agent is asked only when the rules answer "unknown"** (`speech_moves.interpret` and `command` both find nothing, and no board question matches). Phrases that name a square usually count as a move attempt, so they stay with the rules ("is my knight safe on f 3" still gets "I heard knight f 3").
   - **Only in Thara games, puzzles and lessons, never in friend games.** Those are rated and handled while all live games are locked, so a wait would hold up every caller, and "explain" would be engine help.
   - Not while Thara is waiting for an answer to her own question.
   - It runs without the lock. The position is checked again before anything is done.
3. **It chooses one action from a fixed list.** It never writes what the caller hears, so it cannot invent chess.

| The agent may choose | What happens |
| --- | --- |
| read the position, what is on a square, last move, whose turn, help | Done at once by the existing code |
| hint | Thara asks *"Would you like a hint?"* first, because a game has only three |
| explain my last move | Stockfish's verdict in the prewritten sentences of `commentary.py`, or *"That was a reasonable move."* when they have nothing to add. "Explain" and "why" also become a rule, checked before "last move", which would catch them today |
| start a puzzle, start a lesson | As in section 2 |
| play a move | The agent rewords it as a short move, such as "castle kingside". Only if `interpret` finds exactly one legal move in that does Thara ask *"Did you mean castling kingside?"* It is always stored as a question, never played without a yes |
| take back, offer a draw, resign | Thara tells the caller the exact words: *"To resign, say: I resign."* She does this today for unclear requests |
| ask again | *"Sorry, I didn't catch that. Say help to hear what you can do."* |

**Limits.** It has its own settings (two seconds, no randomness), apart from the comments'. One try per reply, and at most 30 a call. If it is slow, fails, gives an unknown action, or no AI is set up, the caller hears today's answer. It is told what the caller said, whether a game, puzzle or lesson is on, and the list of actions. It gets no phone number, name or puzzle solution. During a puzzle, "hint" is the puzzle's own hint and "explain" is not offered.

**First trial:** with Gemma on this Mac, 23 of 25 phrases that callers might use got the right action, in about 0.2 seconds each. "Where is everybody standing" read the position, and "what's the weather like" was turned away. One miss did nothing. The other took a joke about the queen for a move, which is why a move always needs a yes. This was typed text and one position, not real speech.

**Where it runs.** Gemma works only while the server runs on this Mac. The online server needs a Gemini key, which costs money per use; without one, callers get the rules alone. When Gemini is used, the caller's words go to Google, so the privacy page must say so first.

**Later, not now:** open conversation, such as "what's my plan here?". That needs an answer in the AI's own words, which the comment checker is not yet made for.

## 6. Order of work

1. Puzzle library and its script (needs the 311 MB download).
2. Menu and puzzles.
3. Lessons 1 to 8, then 9 to 12.
4. The agent, with every action tested.
5. Test calls on a real phone, by you and at least one person who hasn't seen it. Adjust wording and waiting times.
6. **Website, once it is live:** the voice section, the FAQ and the accessibility page, plus the comparison page, which now says "No lessons or puzzles".

The free voice being tested in the audio chess session can replace the current one later, without changing this design.

## 7. Tests

- every puzzle in the file: legal position, legal solution, within the limits above
- every lesson step: accepted moves are legal and do what the text says; no other move is accepted
- a full puzzle by phone and by browser: solved, wrong, illegal, hint twice, answer shown, any-checkmate rule, promotion
- menu: keys, words, silence; an open game skips it; "puzzle" during a game
- quiet spells, a dropped call, a repeated webhook, a hidden number, a missing puzzle file
- a friend's move arriving during a puzzle; no agent in friend games
- choosing a game never loops back to the menu; "no, a puzzle" and "another one"
- an old step number, a server error mid-puzzle, an existing database without the new columns
- level changes, no repeats, game rating unchanged
- agent: every action; never asked when the rules understand; a move without a yes, a resignation and a draw are impossible; slow, broken and missing AI; words like "ignore your rules"; nothing personal is sent

## 8. Risks

- **Ten pieces may still be too many to hold in your head.** Reading them takes roughly 15 seconds. Only real calls will tell; the limit is one number in the script.
- **Longer calls cost more.** Every listening turn is paid speech recognition until the free one is ready. The quiet-spell limit is the only cap.
- **The first question slows regular players** by a few seconds on each new game.

## 9. For you to decide

1. **First question:** ask "game, puzzle or lesson" on each call without an open game *(suggested)*, or start a game at once and let callers say "puzzle".
2. **Order:** puzzles first *(suggested, because the parts are ready)*, or lessons first.
