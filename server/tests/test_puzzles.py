"""Puzzles by phone: the library file, the first question and a puzzle from start to end."""
import os
import sqlite3
import subprocess
import sys
from datetime import timedelta

import chess
import pytest

import app as server
import puzzles
from conftest import CALLER, FRIEND, PUZZLES, digits
from models import Game, Practice, PuzzleResult, User, db

ME = digits(CALLER)
TWO_MOVES, MATE = PUZZLES


@pytest.fixture
def only(monkeypatch):
    """A library with just this puzzle."""
    return lambda puzzle: monkeypatch.setattr(server, "_library", {puzzle.id: puzzle})


@pytest.fixture
def solving(phone, only):
    """A phone on which this puzzle has just been read out."""
    def _solving(puzzle, number=CALLER):
        only(puzzle)
        p = phone(number)
        p.heard = p.call("puzzle")
        return p
    return _solving


def row():
    db.session.expire_all()
    return db.session.get(Practice, ME)


def level():
    db.session.expire_all()
    return db.session.get(User, ME).puzzle_level


# ── The library ──

@pytest.mark.skipif(not os.path.exists(puzzles.LIBRARY), reason="the library has not been built")
def test_every_puzzle_in_the_library_is_sound():
    library = puzzles.load()
    assert len(library) > 1000
    for p in library.values():
        board = chess.Board(p.fen)
        assert board.is_valid() and len(board.piece_map()) <= 10, p.id
        assert len(p.moves) in (1, 3), p.id
        for uci in p.moves:
            move = chess.Move.from_uci(uci)
            assert move in board.legal_moves and move.promotion in (None, chess.QUEEN), p.id
            board.push(move)


@pytest.mark.parametrize("content", [None, "", "id,rating\nx,1\n", "id,rating,fen,moves,themes\nx,abc,f,m,t\n"])
def test_a_missing_or_broken_library_means_no_puzzles(tmp_path, content):
    path = tmp_path / "puzzles.csv"
    if content is not None:
        path.write_text(content)
    assert puzzles.load(str(path)) == {}


def test_choosing_goes_by_level_and_avoids_seen_ones():
    library = {str(r): puzzles.Puzzle(str(r), r, "", (), ()) for r in range(500, 2500, 10)}
    near = {puzzles.choose(library, 1000, set()).rating for _ in range(200)}
    assert len(near) > 1 and all(abs(r - 1000) <= 50 for r in near)
    seen = {str(r) for r in range(900, 1110, 10)}
    assert all(puzzles.choose(library, 1000, seen).id not in seen for _ in range(100))
    assert puzzles.choose(library, 1000, set(library))  # all seen: repeats rather than fails


# ── The first question ──

@pytest.mark.parametrize("how,answer", [("say", "a puzzle please"), ("say", "puzzle"), ("press", "2")])
def test_asking_for_a_puzzle(phone, how, answer):
    p = phone()
    assert "Would you like a game, a puzzle or a lesson" in p.call(None)
    assert "Here is a puzzle" in getattr(p, how)(answer)
    assert db.session.query(Game).count() == 0


@pytest.mark.parametrize("how,answer", [("say", "a game"), ("say", "play a game"), ("press", "1")])
def test_asking_for_a_game_does_not_loop_back(phone, how, answer):
    p = phone()
    p.call(None)
    assert "new to chess" in getattr(p, how)(answer)
    assert "What is your first move" in p.say("casual")


def test_silence_twice_starts_a_game(phone):
    p = phone()
    p.call(None)
    assert "a game, a puzzle or a lesson" in p.stay_silent()
    assert "new to chess" in p.stay_silent()


def test_an_open_game_skips_the_question(phone, seed):
    seed("e4 e5")
    assert "What is your move" in phone().call(None)


def test_without_puzzles_a_game_or_a_lesson_is_offered(phone, monkeypatch):
    monkeypatch.setattr(server, "_library", {})
    p = phone()
    assert "Would you like a game or a lesson? Press 1 or 2." in p.call(None)
    assert "Lesson 1" in p.press("2")


@pytest.mark.parametrize("said,expected", [
    ("a puzzle", "Here is a puzzle"), ("no a puzzle", "Here is a puzzle"), ("play a puzzle", "Here is a puzzle"),
    ("another game", "first move"), ("yes", "first move"), ("again", "first move"), ("another one", "first move"),
    ("no more games", "Goodbye"), ("no", "Goodbye"), ("I don't want a puzzle", "Goodbye"), ("stop", "Goodbye"),
])
def test_after_a_game(phone, seed, said, expected):
    seed("e4 e5")
    db.session.get(User, ME).elo = 1000
    p = phone()
    p.call()
    assert "or try a puzzle?" in p.say("I resign")
    assert expected in p.say(said)


def test_puzzle_is_refused_during_a_game(phone, seed, game):
    game_id = seed("e4 e5")
    p = phone()
    p.call()
    assert "finish this game first" in p.say("I want a puzzle")
    assert game(game_id).result == "*" and row() is None


# ── A puzzle ──

def test_the_whole_example_from_the_design(solving):
    p = solving(TWO_MOVES)
    assert "White has: King on f5" in p.heard and "You are White, and you are in check" in p.heard
    assert "That isn't legal here" in p.say("king takes g5")
    assert "Black plays" in p.say("king g5")
    assert "Puzzle solved. Another one?" in p.say("pawn takes g3")
    assert db.session.get(PuzzleResult, (ME, TWO_MOVES.id)).result == "solved"
    assert db.session.get(User, ME).elo == 1000  # the game rating is untouched


def test_a_wrong_move_can_be_tried_again(solving):
    p = solving(MATE)
    heard = p.say("king f1")
    assert "Try again" in heard and "hint" not in heard
    assert "Say hint" in p.say("king h1")
    assert "Puzzle solved" in p.say("rook a8")


def test_any_checkmate_is_right(solving):
    two_ways = puzzles.Puzzle("two", 900, "6k1/5ppp/8/8/8/8/5PPP/RR4K1 w - - 0 1", ("a1a8",), ())
    assert "Puzzle solved" in solving(two_ways).say("rook b8")


def test_promotion_is_asked_and_only_the_queen_is_right(solving):
    pawn = puzzles.Puzzle("queen", 900, "8/P7/8/8/8/6k1/8/6K1 w - - 0 1", ("a7a8q",), ())
    p = solving(pawn)
    assert "Which piece would you like" in p.say("a8")
    assert "Try again" in p.say("knight")
    p.say("a8")
    assert "Puzzle solved" in p.press("1")


def test_which_knight(solving):
    knights = puzzles.Puzzle("which", 900, "6k1/8/8/8/8/2N3N1/7P/6K1 w - - 0 1", ("c3e4",), ())
    p = solving(knights)
    assert "Which knight" in p.say("knight e4")
    assert "Puzzle solved" in p.say("the one on c3")


def test_an_open_question_owns_the_keys(solving):
    p = solving(MATE)
    assert "I heard" in p.say("umbrella rook a8")
    assert "let's try again" in p.press("2") and row().hints == 0  # 2 means no here, not hint
    p.say("umbrella rook a8")
    assert "Puzzle solved" in p.press("1")


def test_hints_then_the_answer(solving):
    p = solving(MATE)
    start = level()
    assert "rook on a1" in p.press("2")
    assert "to a8" in p.say("another hint")
    assert "Puzzle solved" in p.say("rook a8")
    assert db.session.get(PuzzleResult, (ME, MATE.id)).result == "helped" and level() == start


@pytest.mark.parametrize("how,answer", [("press", "3"), ("say", "show me the answer"), ("say", "I give up")])
def test_showing_the_answer(solving, how, answer):
    p = solving(TWO_MOVES)
    start = level()
    heard = getattr(p, how)(answer)
    assert "The answer is King g 5" in heard and "Then" in heard and "Another one?" in heard
    assert level() == start - 50


def test_level_rises_when_solved(solving):
    p = solving(MATE)
    start = level()
    p.say("rook a8")
    assert start == 800 and level() == 850


@pytest.mark.parametrize("said,expected", [("repeat", "White has:"), ("what's on a1", "white rook"),
                                           ("help", "You can also say"), ("banana", "didn't catch that")])
def test_other_things_to_say(solving, said, expected):
    p = solving(MATE)
    assert expected in p.say(said)
    assert "Puzzle solved" in p.say("rook a8")


@pytest.mark.parametrize("how,answer", [("press", "4"), ("say", "stop"), ("say", "I want to play a game")])
def test_stopping_returns_to_the_first_question(solving, how, answer):
    heard = getattr(solving(MATE), how)(answer)
    assert "a game, a puzzle or a lesson" in heard and "Welcome" not in heard and row() is None


def test_next_puzzle(phone):
    p = phone()
    p.call("puzzle")
    first = row().item
    assert "Here is a puzzle" in p.say("next puzzle")
    assert row().item != first


@pytest.mark.parametrize("said,expected", [("yes", "Here is a puzzle"), ("another one", "Here is a puzzle"),
                                           ("no", "a game, a puzzle or a lesson"), ("a game", "new to chess")])
def test_after_a_puzzle(solving, said, expected):
    p = solving(MATE)
    p.say("rook a8")
    assert expected in p.say(said)


# ── Trouble on the line ──

def test_a_repeated_answer_counts_once(solving):
    p = solving(TWO_MOVES)
    old = p.action
    p.say("king g5")
    p.action = old
    assert "What is your move" in p.say("king g5")
    assert (row().ply, row().wrong) == (2, 0)
    p.action = old
    p.press("2")
    assert row().hints == 0


def test_a_repeated_last_answer_does_not_raise_the_level_twice(solving):
    p = solving(MATE)
    old = p.action
    p.say("rook a8")
    p.action = old
    assert "Another one?" in p.say("rook a8")
    assert level() == 850


def test_quiet_spells_end_the_call_and_the_puzzle_is_kept(solving, phone):
    p = solving(MATE)
    assert "Still thinking" in p.stay_silent() and "Still thinking" in p.stay_silent()
    assert "Goodbye" in p.stay_silent() and p.hung_up
    again = phone()
    assert "go on with your puzzle" in again.call(None)
    assert "White has: King on g1" in again.say("yes")
    assert "Puzzle solved" in again.say("rook a8")


def test_not_going_on_with_the_old_puzzle(solving, phone):
    solving(MATE)
    p = phone()
    p.call(None)
    assert "a game, a puzzle or a lesson" in p.say("no") and row() is None


def test_an_old_puzzle_is_not_offered_again(solving, phone):
    solving(MATE)
    row().updated_at -= timedelta(hours=2)
    db.session.commit()
    assert "a game, a puzzle or a lesson" in phone().call(None)


def test_an_error_leads_back_to_the_puzzle(solving, monkeypatch):
    p = solving(MATE)
    real, broken = server._puzzle_answer, [True]

    def fails_once(*args):
        if broken.pop() if broken else False:
            raise RuntimeError("boom")
        return real(*args)
    monkeypatch.setattr(server, "_puzzle_answer", fails_once)
    heard = p.say("rook a8")
    assert "something went wrong" in heard and "White has: King on g1" in heard
    assert "Puzzle solved" in p.say("rook a8")


def test_a_hidden_caller_leaves_nothing_behind(solving, client):
    p = solving(MATE, "anonymous")
    p.say("rook a8")
    assert db.session.query(PuzzleResult).count() == 1
    client.post("/api/voice/call_status", data={"From": "anonymous", "CallSid": p.sid, "CallStatus": "completed"})
    db.session.expire_all()
    assert db.session.query(PuzzleResult).count() == db.session.query(Practice).count() == 0


# ── Friends and the website ──

def test_a_puzzle_while_waiting_for_a_friend(phone, seed):
    seed("e4", color="white", opponent=FRIEND)
    me, friend = phone(), phone(FRIEND)
    assert "Say puzzle" in me.call()
    assert "Here is a puzzle" in me.say("puzzle")
    friend.call()
    friend.say("e5")
    heard = me.stay_silent()
    assert "has moved" in heard and "played e 5" in heard.lower()


def test_no_puzzle_on_your_own_turn_against_a_friend(phone, seed):
    seed("e4 e5", color="white", opponent=FRIEND)
    p = phone()
    p.call()
    assert "It's your turn" in p.say("puzzle") and row() is None


def test_a_web_call_that_lost_the_connection_goes_on(client, sign_in, only):
    only(MATE)
    _, headers = sign_in(CALLER)
    call = client.post("/api/voice", headers=headers).headers["X-Call-Id"]
    client.post("/api/voice/menu", headers=headers, data={"SpeechResult": "puzzle", "CallId": call})
    reply = client.post("/api/voice", headers=headers, data={"resume": "1", "CallId": call})
    assert b"/api/voice/practice" in reply.data


def test_an_older_database_gets_the_new_column(tmp_path):
    """Without it every call would fail online, because tables that exist are not changed."""
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE users (phone_number VARCHAR(30) PRIMARY KEY, created_at DATETIME, elo INTEGER, sms_opt_out BOOLEAN)")
        conn.execute("INSERT INTO users VALUES ('15550001111', '2026-01-01 00:00:00', 1234, 0)")
    subprocess.run([sys.executable, "-c", "import app"], cwd=os.path.dirname(server.__file__), check=True, capture_output=True,
                   env={**os.environ, "DATABASE_URL": f"sqlite:///{path}"})
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT elo, puzzle_level, lessons_done FROM users").fetchall() == [(1234, None, None)]


# ── Calls with the real library ──

PIECE_WORDS = {chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}


def spoken(board, move):
    """The way a caller says it: "knight takes f 3", "d takes e 5", "a 8 queen"."""
    if board.is_castling(move):
        return "castle kingside" if chess.square_file(move.to_square) > 4 else "castle queenside"
    square = " ".join(chess.square_name(move.to_square))
    start = " ".join(chess.square_name(move.from_square))
    piece = board.piece_type_at(move.from_square)
    if piece == chess.PAWN:
        words = f"{start} {square}" if board.is_capture(move) else square
        return words + (" queen" if move.promotion else "")
    same = [m for m in board.legal_moves if m.to_square == move.to_square and board.piece_type_at(m.from_square) == piece]
    if len(same) > 1:
        return f"{PIECE_WORDS[piece]} {start} to {square}"
    return f"{PIECE_WORDS[piece]} {'takes ' if board.is_capture(move) else ''}{square}"


@pytest.mark.skipif(not os.path.exists(puzzles.LIBRARY), reason="the library has not been built")
def test_real_puzzles_can_be_solved_by_voice(phone, only):
    """A spread over every rating: each is read out and solved with ordinary words."""
    library = sorted(puzzles.load().values(), key=lambda p: (p.rating, p.id))
    problems = []
    for i, puzzle in enumerate(library[::len(library) // 150]):
        only(puzzle)
        p = phone(f"+1555{i:07d}")
        heard = [p.call("puzzle")]
        for ply in range(0, len(puzzle.moves), 2):
            board = puzzles.position(puzzle, ply)
            words = spoken(board, chess.Move.from_uci(puzzle.moves[ply]))
            heard += [f"> {words}", p.say(words)]
        db.session.expire_all()
        results = db.session.query(PuzzleResult).filter_by(puzzle_id=puzzle.id, result="solved").count()
        if not results:
            problems.append((puzzle.id, puzzle.fen, heard))
    assert not problems, f"{len(problems)} failed, first ones: {problems[:4]}"


@pytest.mark.parametrize("said,expected", [("no", "Goodbye"), ("no thanks", "Goodbye"), ("Play.", "new to chess"),
                                           ("let's play", "new to chess")])
def test_plain_answers_to_the_first_question(phone, said, expected):
    p = phone()
    p.call(None)
    assert expected in p.say(said)
