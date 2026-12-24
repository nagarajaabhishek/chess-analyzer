# Friend games by phone: each player hears their own game

**Date:** 2026-12-23 · **Status:** approved 2026-12-23, implemented
**Scope:** `server/app.py` and `server/tests/`. No client change, no database column, no new environment variable.
Builds on PR #13 (`docs/designs/voice-speech-and-phone-numbers.md`).

## 1. Problem

A friend game (`Game.source == "voice_pvp"`) has two callers, but the code answers both as if they were the challenger, who is White. Each of these was reproduced with the fake phone:

| # | Today | Cause |
| --- | --- | --- |
| 1 | Black hears White's pieces as "your pieces", and material from White's side | `game.player_color` is never set for friend games and defaults to white |
| 2 | Black mates and hears "I win. Your rating changed by -16". Stored ratings are right | same default |
| 3 | The opponent's move is never spoken, only "It is your turn" | only Thara's moves are announced |
| 4 | Your own move is not confirmed, and questions asked while waiting are not answered | the waiting prompt drops `msg` |
| 5 | A draw offer is never told to the other player, and the offerer's own next move cancels it | |
| 6 | A challenged friend's first call says only "Waiting for your opponent to move" | the greeting is skipped when it is not your turn |
| 7 | Resigning changes both ratings even if the friend never played | |
| 8 | An aborted game is announced as "The result was aborted. It was a draw" | |
| 9 | With an old result still to announce, "yes" to "play again" aborts a different, active friend game | `voice_play_again` aborts whatever is active |
| 10 | Pressing Accept on the website aborts the challenge | the web call always sends `force_new=1` |
| 11 | A losing player can escape: decline the game, challenge someone else, or start a web call | all three abort a game in progress |
| 12 | After White's first move the challenge disappears from the friend's website | the list requires an empty PGN |
| 13 | Black's friend games are missing from their website list | the list matches `user_phone`, the challenger |
| 14 | The recap text goes to the challenger whoever finished, and reads "Ok, you played Queen h 4, checkmate." | |
| 15 | A friend game closes after 6 hours without a move | same limit as Thara games |
| 16 | After playing only as Black, a caller counts as new, so the first-call question can reset their rating (1016 became 1600) | games are counted by `user_phone` only |
| 17 | Two people challenging each other at once leaves two open games | check and insert are not in one lock |
| 18 | The waiting message repeats in full every few seconds, for as long as the call lasts | |

## 2. Rules

**R1. Colour comes from the caller's number.** `_caller_color(game, phone)` returns black if `phone == game.black_phone`, else white. It replaces every read of `game.player_color` in speech and rating code, and is also right for Thara games. The opponent is called "Player 2222" (last four digits), as today. "Has this caller played before" counts games where they are `user_phone`, `white_phone` or `black_phone`, in `voice_call` and `voice_calibrate`.

**R2. A friend game has started once both players have moved** (two half-moves). Before that, "resign", "cancel" or key 1 cancels it: result `aborted`, no rating change, "The challenge is cancelled.", then the play question (section 3). A draw offer gets "You can offer a draw once you have both moved." After that, a game ends only by a board result, resignation, an agreed draw or R4.

**R3. Nothing else ends a started friend game.**
- `force_new` and "play again" replace only Thara games. With any open friend game they lead into it. This also fixes Accept.
- `voice_challenge` answers 409 if the caller's friend game has started ("Finish your current friend game first."), or if the friend has a started friend game or a Thara game with moves (as today). Every other open game of either player is replaced, not only the newest.
- `voice_decline_challenge` answers 409 "This game has already started." once Black has moved. `voice_pending_challenges` lists games in which Black has not moved.

**R4. Quiet games.** A challenge that has not started closes after 24 hours, unrated. A started game that waits 3 days for one player's move is lost by that player, with ratings. Players are told the limit whenever they are left waiting or hang up. Thara games keep 6 hours, unrated.
- Only games that start under these rules can be lost on time. When the second half-move is saved, the PGN gets the standard header `TimeControl "1/259200"`. A quiet game without it closes unrated, because its players were never told about a limit.

**R5. One lock, one commit.** `_friend_games()` is a context manager around one process-wide `threading.RLock`. The outermost entry rolls back the session, so every row is read fresh; nested entries do not, because that would discard unsaved work. An exception rolls back. It replaces `_lock_for_phone`.
- Held for the whole of: choosing or creating a game in `voice_call` and, if it is a friend game, building the reply without releasing the lock in between; a friend-game request in `process_voice_move` and `voice_answer_question`; challenge, decline and "play again"; and closing a quiet game in `find_active_live_game`.
- Never held while Thara's engine runs or while the network is used (texts are sent from their own thread). Everything inside is a few short queries, and the server is one process, as the current lock already assumes.
- `_finish_game(game, board, result)` is the only code that ends a rated game. It does nothing if the result is already set. It sets moves, result, told flags and both ratings, then commits once. `_save_pgn` and the rating helper stop committing, so each caller commits: `_play_move`, takeback, and Thara's move, which commits before the commentary request. Call statistics are updated afterwards.
- `voice_call` no longer ends friend games, except an old row with a finished board and result `*`, which goes through `_finish_game`.

**R6. A reply counts only against the position the caller heard.** Friend-game prompts carry one value in their Gather and Redirect URLs, `heard=PLY.OFFER.POLLS`: the half-moves played, whether an open draw offer has been spoken (0 or 1), and silent checks so far. For example `/api/voice/process_move?heard=7.0.0`.
- If the opponent has moved since, questions are still answered, but moves, keys and commands are not acted on. The caller hears the new prompt. So a late "press 1 to cancel" cannot become a rated resignation.
- A missing or invalid value is treated as current, with no offer heard. Friend games always use `<Gather>`, even with speech streaming on, so the value is there in normal use.
- Nothing is stored.

## 3. What callers hear

`/api/voice` gives friend games **one `<Say>`** per reply, because the browser client reads only the first. Answers, confirmations and errors come from `process_move` as one `<Say>` followed by a redirect to `/api/voice?heard=…`. A phone plays both parts; the browser speaks the answer, then asks for the prompt. Friend games do not use `msg`. The examples below show what a phone caller hears in total.

**The caller's turn:**
> [answer, error or announcement] Player 1111 played Knight f 3. What is your move?

- **First prompt of a caller who has not moved:** "Welcome to ChessNow! Player 1111 challenged you to a game. You are playing Black." or "You are playing White against Player 2222. What is your first move?" It is given only when the request has no `heard`. New callers also hear "To make a move, just say it, like pawn to e 4, or knight f 3."
- **Silence:** the server listens again without speaking, and says "It is still your turn." about every 30 seconds. After about 10 minutes it says goodbye and hangs up.
- **An open move question** (yes or no, which piece, promotion) is asked alone and repeats as it does today. Last move and draw offers wait until it is settled.
- **Help** in friend games leaves out hints and takebacks.

**Waiting:**
> [greeting, answer or "Ok, you played e 4."] Waiting for Player 2222 to move. You can hang up and call back within 3 days. Press 1 to resign, or 2 to offer a draw. Say anything to check again.

Before the game has started: "call back within a day" and "Press 1 to cancel the challenge." Then silent checks every 5 seconds, "Still waiting." about every 30 seconds, and after about 3 minutes "Player 2222 has not moved yet. Your game is saved. Call back within 3 days. Goodbye." Speaking or pressing a key starts the time again.

**Draw offers:**
> Player 1111 offers a draw. To accept, say: accept the draw, or press 2. If you play on, you decline.

- Spoken on the other player's next prompt, then not repeated on that call (`OFFER` in `heard`).
- Only a move by the other player, after hearing it, ends the offer. A move made without hearing it leaves the offer open for their next prompt. The offerer's own moves do not cancel it.
- One offer at a time, so a player cannot nag or accept their own offer: "You already offered a draw." The offerer hears "Draw offered. If they play on, they have declined.", then their normal prompt.
- While an offer *from the other player* is open, these are read before other commands: "accept", "I accept", "accept the draw", "draw", "offer a draw" and key 2 accept. "No", "decline", "decline the draw" and "no draw" get "Okay, play on." "Yes" alone gets "To accept the draw, say: accept the draw, or press 2."
- "Accept" with no offer open: "There is no draw offer."
- If the offer has not been spoken to this caller, accepting speaks it first instead of ending the game. An open move question owns every answer and key.

**The end, for the player whose call ends it:** the existing checkmate, resign and draw wording from their own side, then their own rating change. "I win" is said only in Thara games.

**The end, for the other player**, on their next check or call:
> Your game against Player 2222 is over. They played Queen h 4, checkmate. You lost. Your rating is now 984.

Variants: "They resigned. You won.", "You agreed a draw.", "It ended in a draw.", "Player 2222 did not move for 3 days. You won.", and "You did not move for 3 days. You lost." A challenge that never started: "Your challenge with Player 2222 was cancelled or expired."
- `_finish_game` records how the game ended in the PGN's `Termination` header (`normal`, `resignation`, `agreement` or `time forfeit`), so no column is needed. Without the header (older games): "You won.", "You lost." or "It was a draw."
- Whoever cancels, declines or replaces a game is marked as told. If a player re-challenges the same friend, both are.
- At most one ended game is announced: the newest with a real result, otherwise the newest cancelled one. All are then marked as told.
- With another open game, that game's prompt follows. Otherwise: "Would you like to play a game against me, Thara?" "Starting a new game" is said only when one is created.
- A move or answer that arrives after the game has ended goes straight to this announcement, not to "No active game found".

## 4. Website and texts

- `GET /api/games` returns friend games for both players. For Black the names are swapped in the response, so "You" is Black and White is "Player 1111".
- The recap text goes to the player whose call ended the game, says what happened ("You won by checkmate."), and is not sent to numbers that opted out.
- The invite says "Call … from this phone", because the game is found by caller number.
- **No new texts.** Nobody is texted when it is their turn or when the game ends. That needs consent, so it is a separate decision.
- **Browser calls:** the browser does not follow redirects, so waiting there stays manual: say anything to check again.

## 5. Tests

`server/tests/test_friend_games.py`, with two fake phones. The fake phone gains `stay_silent()`, which follows the redirect after a `<Gather>`.
- one test per row in section 1
- a full game checked from both sides, for a White win and a Black win
- both ratings after mate, resignation, draw and time-out; unchanged after cancel, decline and expiry
- a check that arrives between a mating move and its announcement changes nothing twice
- `heard`: a late key 1, a late move and an unheard draw offer are not acted on; invalid values
- nested locking keeps unsaved work; Thara's move is stored
- a quiet game from before these rules closes unrated
- crossed challenges leave one open game; a challenge and a move at the same moment
- each way out of a started game is refused
- silence on both sides: quiet checks, reminders, hang-up
- key 2 during a promotion question still means rook, with a draw offer open
- Thara games: existing tests unchanged

## 6. Not included

Texts for "your move", takebacks, more than one friend game at a time, choosing colours, rematches, and playing Thara while waiting. The browser still replaces some replies with "I made a move"; that is client work.

## 7. Decisions approved by the owner

1. **A started game left for 3 days is a loss for the player who should move.** If it closed unrated instead, a losing player could avoid the loss by not calling back. The limit is spoken every time, but no text reminds them.
2. **Unrated until both have moved**, so cancelling a challenge costs nothing.
3. **Hang up after 3 minutes** of waiting, or 10 minutes of silence on your own turn. This also limits call cost.
