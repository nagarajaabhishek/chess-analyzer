"""When Thara takes a draw, and how strong she plays."""
import random
import threading

import chess
import chess.engine
import pytest

import app as server
from conftest import CALLER, FakeEngine, digits
from models import Game, User, db

W = digits(CALLER)


def shuffled_game(moves):
    """A legal game of this many moves by each side, without a draw to claim."""
    board, rng = chess.Board(), random.Random(3)
    while len(board.move_stack) < 2 * moves:
        quiet = [m for m in board.legal_moves if not board.is_capture(m) and not m.promotion]
        board.push(rng.choice(quiet or list(board.legal_moves)))
        if board.is_game_over() or board.can_claim_draw():
            board.pop()
    return board


def sans(board):
    replay, out = chess.Board(), []
    for move in board.move_stack:
        out.append(replay.san(move))
        replay.push(move)
    return " ".join(out)


LONG, SHORT = sans(shuffled_game(20)), sans(shuffled_game(19))
REPEATED = "Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8"


def rating():
    db.session.expire_all()
    return db.session.get(User, W).elo


# ── Draws ──

@pytest.mark.parametrize("color,thara_ahead,accepted", [
    ("white", 50, True), ("white", 51, False), ("white", -900, True),
    ("black", 50, True), ("black", 51, False), ("black", -900, True)])
@pytest.mark.parametrize("offer", ["offer a draw", None])
def test_thara_accepts_unless_she_is_better(phone, seed, game, monkeypatch, color, thara_ahead, accepted, offer):
    moves = LONG if color == "white" else LONG + " " + first_legal(LONG)
    gid = seed(moves, color=color)
    monkeypatch.setattr(FakeEngine, "white_cp", -thara_ahead if color == "white" else thara_ahead)
    p = phone()
    heard = p.say(offer) if offer else p.press("2")
    assert ("Draw agreed" if accepted else "No, thank you. I'd like to play on.") in heard
    assert game(gid).result == ("1/2-1/2" if accepted else "*")


def first_legal(moves):
    board = chess.Board()
    for san in moves.split():
        board.push_san(san)
    return board.san(min(board.legal_moves, key=lambda m: m.uci()))


def test_too_early(phone, seed, game):
    gid = seed(SHORT)
    assert "It's a bit early for a draw. Let's play on." in phone().say("draw")
    assert game(gid).result == "*" and FakeEngine.calls == []


def test_a_repeated_position_is_always_a_draw(phone, seed, game, monkeypatch):
    monkeypatch.setattr(FakeEngine, "white_cp", -900)
    gid = seed(REPEATED)
    assert "Draw agreed" in phone().say("draw")
    assert game(gid).result == "1/2-1/2"


def test_a_draw_can_be_claimed_with_the_next_move(phone, seed, game):
    """Thara would answer that move before the caller could claim."""
    gid = seed("Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1", color="black")  # ...Ng8 repeats the start a third time
    assert not server._board_from_pgn(game(gid).pgn).is_repetition(3)
    assert "Draw agreed" in phone().say("draw")


def test_a_repeated_offer_needs_no_new_look(phone, seed, monkeypatch):
    monkeypatch.setattr(FakeEngine, "white_cp", -300)
    seed(LONG)
    p = phone()
    p.say("draw")
    FakeEngine.calls.clear()
    assert "I'd still like to play on." in p.say("draw")
    assert "I'd still like to play on." in p.press("2")
    assert FakeEngine.calls == []


def test_a_move_lets_her_reconsider(phone, seed, game, monkeypatch):
    monkeypatch.setattr(FakeEngine, "white_cp", -300)
    gid = seed(LONG)
    p = phone()
    p.say("draw")
    assert game(gid).draw_offered_by == W
    p.say(first_legal(LONG))
    assert game(gid).draw_offered_by is None
    monkeypatch.setattr(FakeEngine, "white_cp", 0)
    assert "Draw agreed" in p.say("draw")


def test_takeback_lets_her_reconsider(phone, seed, game):
    gid = seed("e4 e5 Nf3 Nc6")
    p = phone()
    p.say("draw")
    p.say("take back")
    assert game(gid).draw_offered_by is None


@pytest.mark.parametrize("broken", ["missing", "crashing"])
def test_without_an_engine_she_plays_on(phone, seed, game, monkeypatch, broken):
    gid = seed(LONG)
    if broken == "missing":
        monkeypatch.setattr(server, "find_stockfish", lambda: None)
    else:
        monkeypatch.setattr(FakeEngine, "analyse", lambda *a, **k: 1 / 0)
    assert "I'd like to play on" in phone().say("draw")
    assert game(gid).result == "*"


def test_instant_draws_earn_nothing(client, seed):
    seed("e4 e5")
    for _ in range(10):
        client.post("/api/voice", data={"From": CALLER, "force_new": "1", "elo": "2000"})
        client.post("/api/voice/process_move", data={"From": CALLER, "SpeechResult": "offer a draw"})
    assert rating() == 1000


def test_the_browser_can_speak_the_answer(client, seed):
    """The web client reads only the first <Say> and does not follow <Redirect>."""
    seed("e4 e5")
    reply = client.post("/api/voice/process_move", data={"From": CALLER, "SpeechResult": "draw"}).data
    assert b"bit early for a draw" in reply


def test_an_open_question_is_asked_again(phone, seed):
    seed("e4 e5")
    p = phone()
    p.say("maybe knight f3")
    heard = p.say("offer a draw")
    assert "bit early" in heard and "I heard Knight f 3" in heard


@pytest.mark.parametrize("said,after", [("draw", 1016), ("resign", 984)])
def test_a_double_click_changes_the_rating_once(client, seed, monkeypatch, said, after):
    seed(LONG)
    db.session.query(Game).update({"bot_elo": 3000 if said == "draw" else 1000})
    db.session.commit()
    sent, both = [], threading.Barrier(2)
    monkeypatch.setattr(server, "send_postgame_sms", lambda *a: sent.append(a))
    # Both requests have loaded the open game before either of them ends it.
    monkeypatch.setattr(server, "_answer_board_question", lambda *a: both.wait(5) and None)
    replies = []

    def click():
        replies.append(server.app.test_client().post(
            "/api/voice/process_move", data={"From": CALLER, "SpeechResult": said}).data)

    threads = [threading.Thread(target=click) for _ in range(2)]
    [t.start() for t in threads]
    [t.join(10) for t in threads]
    assert len(replies) == 2 and rating() == after and len(sent) == 1
    assert sum(b"This game is over." in r for r in replies) == 1


def test_a_move_made_while_she_thinks_cancels_the_draw(phone, seed, game, monkeypatch):
    gid = seed(LONG)

    def slow(board, color):
        with server.app.app_context():
            other = db.session.get(Game, gid)
            now = server._board_from_pgn(other.pgn)
            now.push_san(first_legal(LONG))
            server._save_pgn(other, now)
            db.session.commit()
        return True

    monkeypatch.setattr(server, "_thara_takes_draw", slow)
    assert "Draw agreed" not in phone().say("draw")
    assert game(gid).result == "*"


# ── Strength ──

def test_levels_use_the_right_kind_of_play():
    board = chess.Board()
    for rating_, limited in ((600, False), (1319, False), (1320, True), (2000, True), (9999, True)):
        FakeEngine.calls.clear()
        server._thara_move(FakeEngine(), board, rating_)
        configured = [c for c in FakeEngine.calls if isinstance(c, dict)]
        assert configured == ([{"UCI_LimitStrength": True, "UCI_Elo": min(rating_, 3190)}] if limited else [])


@pytest.mark.parametrize("rating_", [600, 1000, 1400, 3000])
@pytest.mark.parametrize("fen", ["8/8/8/4k3/8/8/8/KQ6 w - - 0 1", "8/8/8/4K3/8/8/8/kr6 b - - 0 1"])
def test_full_strength_against_a_bare_king(fen, rating_):
    FakeEngine.calls.clear()
    server._thara_move(FakeEngine(), chess.Board(fen), rating_)
    assert [c.depth for c in FakeEngine.calls] == [12]


def test_her_own_bare_king_is_not_a_reason_to_play_better():
    FakeEngine.calls.clear()
    server._thara_move(FakeEngine(), chess.Board("8/8/8/4k3/8/8/8/KQ6 b - - 0 1"), 800)
    assert [c.depth for c in FakeEngine.calls] == [4]


def test_mistakes_grow_as_the_rating_falls(monkeypatch):
    spreads = []
    monkeypatch.setattr(server.random, "gauss", lambda mean, spread: spreads.append(spread) or 0)
    for rating_ in (1319, 1200, 1000, 800, 600):
        server._weak_move(FakeEngine(), chess.Board(), rating_)
    assert sorted(set(spreads)) == pytest.approx([135.2, 159, 199, 239, 279])


def test_weak_moves_are_legal_and_best_without_error(monkeypatch):
    fens = [chess.STARTING_FEN, "8/P6k/8/8/8/8/8/K6n w - - 0 1", "7k/8/8/8/8/8/6q1/K7 w - - 0 1",
            "k7/8/8/8/8/8/5PPP/1r4K1 w - - 0 1"]
    for fen in fens:
        board = chess.Board(fen)
        if board.legal_moves:
            assert server._weak_move(FakeEngine(), board, 800) == min(board.legal_moves, key=lambda m: m.uci())
    monkeypatch.setattr(server.random, "gauss", random.Random(1).gauss)
    seen = {server._weak_move(FakeEngine(), chess.Board(), 800) for _ in range(60)}
    assert len(seen) > 5 and seen <= set(chess.Board().legal_moves)


def test_huge_scores_are_separated(monkeypatch):
    """With mate and a won queen both beyond the limit, the better one is played."""
    lines = [{"score": chess.engine.PovScore(s, chess.WHITE), "pv": [chess.Move.from_uci(m)]}
             for s, m in ((chess.engine.Cp(1500), "a2a3"), (chess.engine.Mate(1), "b2b3"), (chess.engine.Cp(1200), "c2c3"))]
    monkeypatch.setattr(FakeEngine, "analyse", lambda *a, **k: lines)
    assert server._weak_move(FakeEngine(), chess.Board(), 800).uci() == "b2b3"


@pytest.mark.parametrize("asked,used", [("99999", 3190), ("100", 600), ("800", 800)])
def test_announced_rating_is_the_one_she_plays_at(client, asked, used):
    heard = client.post("/api/voice", data={"From": CALLER, "elo": asked}).data.decode()
    game = db.session.query(Game).one()
    assert game.bot_elo == used and f"Thara ({used})" in heard


def test_an_older_engine_still_moves(monkeypatch):
    def refuse(self, options):
        raise chess.engine.EngineError("out of range")
    monkeypatch.setattr(FakeEngine, "configure", refuse)
    assert server._thara_move(FakeEngine(), chess.Board(), 1320) in chess.Board().legal_moves
