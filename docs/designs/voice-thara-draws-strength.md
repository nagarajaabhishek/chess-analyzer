# Thara: honest draws and real beginner levels

**Date:** 2026-12-23 · **Status:** approved 2026-12-23, implemented
**Scope:** `server/app.py` and `server/tests/`, on top of `claude/voice-friend-games`. No client change, database column or environment variable.

## 1. Problem

| # | Today | Evidence |
| --- | --- | --- |
| 1 | Thara accepts every draw at once | Ten instant offers against "Expert (2000)" raised a rating from 1016 to 1189 |
| 2 | "Beginner (800)" and "Casual (1200)" both play at 1320, Stockfish's lowest `UCI_Elo` | `max(1320, …)` in `voice_call` |
| 3 | Any number is accepted as Thara's rating, so one result can be worth the maximum | `elo=99999` is stored and used for the rating change |

## 2. Draws

When the caller offers a draw in a Thara game (words or key 2), the first rule that fits decides:

1. The caller can claim a draw by threefold repetition or the fifty-move rule, now or with their next move (`board.can_claim_draw()`): **draw**. "Next move" matters because Thara replies before the caller can speak.
2. Thara already declined, and the caller has not moved since: "I'd still like to play on." No new engine check.
3. Either side has made fewer than 20 moves: "It's a bit early for a draw. Let's play on."
4. Stockfish at full strength (0.2 seconds) judges Thara to be at most half a pawn better, scored from her side with mates counted: **draw**. This includes positions where she is worse.
5. Otherwise, or if the engine is missing or fails: "No, thank you. I'd like to play on."

**Declining** replies `<Say>…</Say><Redirect>/api/voice</Redirect>`, so the browser speaks it too, and the normal prompt or open move question follows. The decline is remembered in the existing `draw_offered_by` field. New code clears it on the caller's next move or a takeback, in Thara games only, because friend games use the field for real offers.

**Finishing once.** The engine runs without the live-games lock. The lock is then taken and the game read again: the draw or the decline is saved only if the game is still open and no move was made meanwhile. Otherwise the caller goes back to the normal prompt. `_finish_game` also re-reads the game under the lock, so two overlapping requests, such as a double click on Resign or Draw, change the rating once.

## 3. Strength

- **1320 and above:** unchanged (Stockfish's own `UCI_Elo`).
- **Below 1320:** `_weak_move(engine, board, rating)` scores every legal move at depth 4, limits each score to ±10 pawns, adds a random error, and plays the move that then looks best. The error is normally distributed with a spread of `135 + 0.2 × (1320 − rating)` hundredths of a pawn. She makes believable mistakes of every size, more often at lower ratings, and can miss a mate. Equal scores are separated by the score before the ±10 limit.
- **Against a bare king, at every level:** full strength, depth 12, no error. Otherwise she cannot win simple endings: in trials the weak levels won 2 of 24 queen endings and no rook endings, and today's 1320 drew 10 of 12. With this rule she won 16 of 16.
- **Limits:** Thara's rating is kept between 600 and 3190 when a game is created, so the rating announced is the one she plays at and the one used for rating changes. Saved Thara games close after 6 hours, so they need no conversion.

Measured with the bundled Stockfish 19 (87 to 131 games per pair, 95% margins about ±70 to ±80 points):

| Pair | Intended gap | Measured gap |
| --- | --- | --- |
| 1200 against 1320 | 120 | 168 |
| 1000 against 1200 | 200 | 220 |
| 800 against 1000 | 200 | 162 |

So "800" plays roughly 550 points below today's weakest level, instead of level with it. These are ratings between engines. How they compare with human ratings is not measured, and the server's packaged Stockfish may be another version. Games were stopped at 200 half-moves and decided on material, so long endings are not covered. Depth is fixed, so a slow server does not change the strength.

## 4. Tests

- each draw rule, with a scripted evaluation just inside and outside the limit; key 2 and words; engine missing
- a second offer before moving makes no engine call; moving or taking back allows a new one
- ten instant offers leave the rating unchanged
- two overlapping draws, and two resignations, change the rating once; a move made during the check cancels the draw
- the decline is a `<Say>` in the first reply
- king and queen, and king and rook, against a bare king are played at full strength
- a decline with a move question open asks the question again
- weak moves are always legal, including promotions and single-move positions; with no error the best move is chosen; more error at lower ratings
- 1320 and above still use `UCI_Elo`; ratings outside 600 to 3190 are limited
- friend games are unaffected

## 5. Not included

This stops instant draw farming, not every way to protect a rating: takebacks are unlimited, and starting a new call drops a losing Thara game unrated. Also left out: Thara's spoken comment sometimes replaces her move, and Thara offering draws or resigning herself.

## 6. Decisions approved by the owner

1. **No draws before move 20**, unless the player can claim one by the rules.
2. **Thara accepts when she is no more than half a pawn better.**
3. **600 is Thara's lowest level.** Players rated below that still face 600.
