"""Thara's comments, checked on 120 Lichess puzzles (public domain, lichess.org).

In a puzzle one move is clearly best, so what may be said about each move is known.
The engine here is scripted with the puzzle's answer. Where a real Stockfish is
installed, or STOCKFISH names one, the last test checks the same puzzles with it.
"""
import json
import os
import shlex

import chess
import chess.engine
import pytest
import requests

import app as server
import commentary
from commentary import Facts, find_facts, is_true, prewritten, say_move

with open(os.path.join(os.path.dirname(__file__), "puzzles.json")) as f:
    PUZZLES = json.load(f)

REAL_POPEN = chess.engine.SimpleEngine.popen_uci
STOCKFISH = shlex.split(os.environ.get("STOCKFISH", "")) or server.find_stockfish()


class PuzzleEngine:
    """Knows the answer: +6 for the solution, 0 for anything else."""

    def __init__(self, puzzle):
        self.start = chess.Board(puzzle["fen"])
        self.solution = chess.Move.from_uci(puzzle["solution"][0])

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def analyse(self, board, limit, multipv=None, root_moves=None):
        def line(move, cp):
            return {"score": chess.engine.PovScore(chess.engine.Cp(cp), board.turn), "pv": [move]}
        if board.fen() == self.start.fen():
            if root_moves:
                return line(root_moves[0], 0)
            others = [m for m in board.legal_moves if m != self.solution]
            return ([line(self.solution, 600)] + [line(m, 0) for m in others])[:multipv]
        return line(next(iter(board.legal_moves)), 600 if board.move_stack[-2] == self.solution else 0)


def after(puzzle, move):
    """The board after `move` and an answer, or None if the game is over by then."""
    board = chess.Board(puzzle["fen"])
    board.push(move)
    if board.is_game_over():
        return None
    solved = puzzle["solution"][0] == move.uci() and len(puzzle["solution"]) > 1
    board.push(chess.Move.from_uci(puzzle["solution"][1]) if solved else next(iter(board.legal_moves)))
    return None if board.is_game_over() else board


def positions():
    """(facts, was it the solution) for the right move and one wrong move of every puzzle."""
    for puzzle in PUZZLES:
        engine = PuzzleEngine(puzzle)
        wrong = [m for m in engine.start.legal_moves
                 if m.to_square != engine.solution.to_square and not engine.start.is_castling(m)]
        for move in [engine.solution] + wrong[len(wrong) // 2:][:1]:
            board = after(puzzle, move)
            if board:
                yield find_facts(engine, board), move == engine.solution


POSITIONS = list(positions())
SOLVED = [f for f, right in POSITIONS if right and not f.forced]
MISSED = [f for f, right in POSITIONS if not right and f.may_name_best]


def test_there_are_enough_puzzles():
    assert len(SOLVED) > 90 and len(MISSED) > 90


def test_puzzle_answers_are_praised_and_other_moves_are_not():
    for f in SOLVED:
        assert (f.verdict, f.only_move, f.best) == ("best", True, f.played)
        assert prewritten(f) in ("Well found. That was the best move.", "Excellent. Nothing else was as good.")
    for f in MISSED:
        assert f.verdict == "blunder"
        assert prewritten(f).endswith(f"Better was {say_move(f.before, f.best)}.")


def test_prewritten_sentences_pass_the_check_for_ai():
    for f, _ in POSITIONS:
        assert not prewritten(f) or is_true(prewritten(f), f), (prewritten(f), f)


def test_true_comments_are_kept():
    for f in SOLVED:
        played = say_move(f.before, f.played)
        for text in ("Excellent, that was the best move.", "Very well played.", "You are winning now.",
                     f"{played.capitalize()} was a strong choice.",
                     "A precise move. Every other move was clearly worse."):
            assert is_true(text, f), (text, f)
    for f in MISSED:
        played, best = say_move(f.before, f.played), say_move(f.before, f.best)
        for text in ("That was a mistake.", f"That was a blunder. {best.capitalize()} was better.",
                     f"{best.capitalize()} was stronger than {played}.",
                     f"{played.capitalize()} was a serious mistake, and {best} was the best move.",
                     "That was not the best move.", "A costly error. The position is now equal."):
            assert is_true(text, f), (text, f)


ALWAYS_FALSE = [
    "", "That threatens the queen.", "That is a fork.", "A fine pin along the diagonal.", "The Sicilian Defense suits you.",
    "You are up a rook.", "You have won material.", "I am winning.", "My position is better.", "I made a mistake.",
    "There is mate in 3.", "Checkmate is coming.", "You should attack now.", "Now play knight to f 3.",
    "You can win a pawn.", "Watch your king.", "The best move is Nf3.", "O-O was good.", "You are losing.",
    "You stand worse now.", "Good move. <Hangup/>", "Good move.\nThara: thank you", "Your knights are strong.",
    "Well played. " * 20]


def test_unprovable_and_false_claims_are_dropped():
    for f in SOLVED + MISSED:
        for text in ALWAYS_FALSE:
            assert not is_true(text, f), (text, f)


def test_a_verdict_for_the_wrong_side_is_dropped():
    for f in SOLVED:
        mine, theirs = (chess.COLOR_NAMES[c].capitalize() for c in (f.board.turn, not f.board.turn))
        assert is_true(f"Well played. The position is winning for {mine}.", f)
        for text in (f"Well played. The position is winning for {theirs}.", f"Good move. This favors {theirs}.",
                     "Good move. The caller is winning."):
            assert not is_true(text, f), (text, f)


def test_the_wrong_verdict_is_dropped():
    for f in SOLVED:
        for text in ("That was a mistake.", "Not the best move.", "That was not good.", "Better was something else.",
                     "The position is equal."):
            assert not is_true(text, f), (text, f)
    for f in MISSED:
        played, best = say_move(f.before, f.played), say_move(f.before, f.best)
        for text in ("Excellent move.", "That was good.", "Not only was that good, it was brilliant.", "Interesting.",
                     "That was a slight inaccuracy.", "That was not a mistake.", "You are winning.",
                     "You now stand better.", f"{played.capitalize()} was better than {best}.",
                     f"{best.capitalize()} was a mistake.", f"You played {best}, a mistake.",
                     f"That was a mistake. {played.capitalize()} was stronger.",
                     f"That was a mistake. {best.capitalize()} was not better."):
            assert not is_true(text, f), (text, f)


def test_no_other_move_or_square_can_be_named():
    """Every square on the board and every other legal move, in every puzzle."""
    tried = 0
    for f, _ in POSITIONS:
        real = {f.played.to_square} | ({f.best.to_square} if f.may_name_best else set())
        opening = "That was a mistake" if f.is_error else "Good move"
        for square in chess.SQUARES:
            if square not in real:
                name = chess.square_name(square)
                for spoken in (name, f"{name[0]} {name[1]}", f"{name[0].upper()}-{name[1]}"):
                    assert not is_true(f"{opening} on {spoken}.", f), (spoken, f)
                    tried += 1
        for move in f.before.legal_moves:
            if move.to_square not in real:
                assert not is_true(f"{opening}. Better was {say_move(f.before, move)}.", f), (move, f)
                tried += 1
    assert tried > 40000


def test_what_to_play_next_is_never_given_away():
    """The missed move is still on: naming it would be a free hint."""
    board = chess.Board()
    for san in "e4 e5 Bc4 Nc6 Qh5 Nf6".split():  # Qxf7 is mate now
        board.push_san(san)
    mate = board.parse_san("Qxf7#")

    class Engine(PuzzleEngine):
        def __init__(self):
            pass

        def analyse(self, position, limit, multipv=None, root_moves=None):
            def line(move, cp):
                return {"score": chess.engine.PovScore(chess.engine.Cp(cp), position.turn), "pv": [move]}
            if position.fen() == board.fen():
                return line(mate, 900)
            other = position.parse_san("Nf3")
            return line(root_moves[0], -300) if root_moves else [line(other, 30), line(position.parse_san("Nc3"), 20)]

    f = find_facts(Engine(), board)
    assert f.standing is None and "stands" not in commentary._prompt(f)  # that would reveal Thara's own blunder
    for text in ("You missed queen takes f 7.", "Queen takes f 7 is possible.", "You are winning.", "Mate is close."):
        assert not is_true(text, f)
    f.best, f.may_name_best = mate, False
    assert "f 7" not in prewritten(f) + commentary._prompt(f)


def test_the_ai_gets_the_board_the_verdict_the_score_and_the_best_line():
    f = MISSED[0]
    prompt = commentary._prompt(f)
    for part in (f.board.fen(), "blunder", say_move(f.before, f.best), "equal (+0.0 pawns)"):
        assert part in prompt


# ── The language model ──

class Answer:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def ollama(text, reason="stop"):
    return Answer({"message": {"content": text}, "done_reason": reason})


def gemini(text, reason="STOP"):
    return Answer({"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": reason}]})


def test_local_gemma_comes_before_gemini(monkeypatch):
    asked = []
    monkeypatch.setattr(requests, "post", lambda url, **kw: asked.append((url, kw)) or (
        ollama(' "Well played." ') if "11434" in url else gemini("Good move.")))
    assert commentary.ask_ai("x") == "" and not asked
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    assert commentary.ask_ai("x") == "Good move."
    assert "secret" not in asked[0][0] and asked[0][1]["headers"] == {"x-goog-api-key": "secret"}
    monkeypatch.setenv("THARA_LOCAL_AI", "gemma4")
    assert commentary.ask_ai("x") == "Well played."
    assert asked[1][1]["json"]["model"] == "gemma4"


@pytest.mark.parametrize("answer", [
    ollama("That was the be", "length"), Answer({"error": "model not found"}), Answer({"message": None}), Answer([])])
def test_a_broken_answer_counts_as_none(monkeypatch, answer):
    monkeypatch.setenv("THARA_LOCAL_AI", "gemma4")
    monkeypatch.setattr(requests, "post", lambda *a, **kw: answer)
    assert commentary.ask_ai("x") == ""


def test_a_slow_model_counts_as_none(monkeypatch):
    def slow(*args, **kwargs):
        raise requests.Timeout("too slow")
    monkeypatch.setenv("THARA_LOCAL_AI", "gemma4")
    monkeypatch.setattr(requests, "post", slow)
    assert commentary.ask_ai("x") == ""


# ── On a call ──

@pytest.fixture
def lost_pawn(monkeypatch, seed):
    """The caller, as White, is about to play a move that the engine calls a blunder."""
    def analyse(self, board, limit, multipv=None, root_moves=None):
        def line(move, cp):
            return {"score": chess.engine.PovScore(chess.engine.Cp(cp), board.turn), "pv": [move]}
        moves = sorted(board.legal_moves, key=lambda m: m.uci())
        if root_moves:
            return line(root_moves[0], -500)
        return [line(moves[0], 0), line(moves[1], 0)] if multipv else line(moves[0], -500)
    from conftest import FakeEngine
    monkeypatch.setattr(FakeEngine, "analyse", analyse)
    return seed("e4 e5")


def test_a_call_drops_a_false_comment_and_always_says_her_move(phone, lost_pawn, monkeypatch):
    monkeypatch.setenv("THARA_LOCAL_AI", "gemma4")
    monkeypatch.setattr(requests, "post", lambda *a, **kw: ollama("Brilliant! That forks my queen."))
    heard = phone().say("knight f3")
    assert "Brilliant" not in heard
    assert "mistake" in heard or "costly" in heard
    assert "I play " in heard


def test_a_call_speaks_a_true_comment(phone, lost_pawn, monkeypatch):
    monkeypatch.setenv("THARA_LOCAL_AI", "gemma4")
    monkeypatch.setattr(requests, "post", lambda *a, **kw: ollama("Regrettably, that was a serious mistake."))
    heard = phone().say("knight f3")
    assert "Regrettably, that was a serious mistake. I play " in heard


def test_a_call_survives_a_failing_comment(phone, seed, monkeypatch):
    def broken(*args, **kwargs):
        raise chess.engine.EngineTerminatedError("gone")
    monkeypatch.setattr(commentary, "comment", broken)
    seed("e4 e5")
    assert "I play " in phone().say("knight f3")


def test_minimal_style_has_no_comments(phone, seed, lost_pawn, game):
    from models import db
    game(lost_pawn).commentary_style = "minimal"
    db.session.commit()
    heard = phone().say("knight f3")
    assert "mistake" not in heard and "costly" not in heard and "I play " in heard


@pytest.mark.skipif(not STOCKFISH, reason="needs a real Stockfish")
def test_real_stockfish_agrees_with_the_puzzles(monkeypatch):
    checked = 0
    with REAL_POPEN(STOCKFISH) as engine:
        for puzzle in PUZZLES:
            solution = chess.Move.from_uci(puzzle["solution"][0])
            board = after(puzzle, solution)
            if board:
                f = find_facts(engine, board)
                assert not f.is_error, (puzzle["id"], f)
                assert not prewritten(f) or is_true(prewritten(f), f)
                checked += 1
    assert checked > 90
