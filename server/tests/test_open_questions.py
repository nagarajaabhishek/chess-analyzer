"""A question stays open until it is answered, and owns every key until then."""
import chess
import pytest

import app as server
from conftest import CALLER, FRIEND

KNIGHTS = "d4 d5 Nf3 Nf6 e3 e6"
PROMOTION = "a4 b5 axb5 a6 bxa6 Bb7 axb7 Nc6"
ASK = [("", "maybe knight to f3", "I heard Knight f 3"), (KNIGHTS, "knight to d2", "Which knight?"),
       (PROMOTION, "b8", "Which piece would you like")]


@pytest.mark.parametrize("moves,said,question", ASK)
def test_silence_unclear_answers_and_wrong_keys_repeat_the_question(phone, seed, game, played, moves, said, question):
    gid = seed(moves)
    p = phone()
    assert question in p.say(said)
    assert question in p.call()
    assert question in p.say("banana")
    assert question in p.press("9")
    assert question in phone().call()  # hung up and called back
    assert played(gid) == played(gid)[:len(moves.split())]
    assert game(gid).result == "*"


@pytest.mark.parametrize("moves,said,question", ASK)
def test_board_question_is_answered_then_asked_again(phone, seed, moves, said, question):
    seed(moves)
    p = phone()
    p.say(said)
    heard = p.say("what's on e one")
    assert "e1: white king" in heard and question in heard


@pytest.mark.parametrize("moves,said,question", ASK)
def test_a_new_move_replaces_the_question(phone, seed, played, moves, said, question):
    gid = seed(moves)
    p = phone()
    p.say(said)
    p.say("h2 to h4")
    assert played(gid)[len(moves.split())] == "h2h4"
    assert question not in p.call()


@pytest.mark.parametrize("moves,said,question", ASK)
def test_plain_resign_still_works(phone, seed, game, moves, said, question):
    gid = seed(moves)
    p = phone()
    p.say(said)
    assert "You resigned" in p.say("I resign")
    assert game(gid).result == "0-1"


def test_which_answer_with_a_full_move_is_that_move(phone, seed, played):
    gid = seed(KNIGHTS)
    p = phone()
    p.say("knight to d2")
    p.say("knight f3 to e5")
    assert played(gid)[6] == "f3e5"


def test_which_answer_that_rules_one_out_asks_again(phone, seed, played):
    gid = seed(KNIGHTS)
    p = phone()
    p.say("knight to d2")
    assert "Which knight?" in p.say("not b1, f3")
    assert len(played(gid)) == 6


def test_two_pawns_that_can_both_promote(phone, seed, monkeypatch):
    """First which pawn, then which piece; each square is offered once."""
    board = chess.Board("2b1k3/1P1P4/8/8/8/8/8/4K3 w - - 0 1")
    board.remove_piece_at(chess.E8)
    board.set_piece_at(chess.H5, chess.Piece(chess.KING, chess.BLACK))
    saved = []
    monkeypatch.setattr(server, "_board_from_pgn", lambda pgn: board.copy())
    monkeypatch.setattr(server, "_save_pgn", lambda game, b: saved.append(b.peek().uci()))
    seed()
    p = phone()
    heard = p.say("pawn takes c8")
    assert heard.startswith("Which pawn?") and heard.count("b 7") == heard.count("d 7") == 1
    assert "Which piece would you like" in p.say("b7")
    p.say("knight")
    assert saved[0] == "b7c8n"


def test_late_key_after_the_answer_does_not_resign(phone, seed, game, client):
    gid = seed()
    p = phone()
    p.say("maybe knight to f3")
    p.press("1")
    reply = client.post("/api/voice/confirm_move", data={"From": CALLER, "Digits": "1"})
    assert b"find your pending move" in reply.data
    assert game(gid).result == "*"


def test_friend_never_hears_or_answers_your_question(phone, seed, played):
    gid = seed("e4 e5", number=CALLER, opponent=FRIEND)
    white, black = phone(CALLER), phone(FRIEND)
    white.say("maybe knight to f3")
    assert "Waiting for Player 1111" in black.call()
    assert "I heard Knight f 3" in white.call()
    white.say("yes")
    assert played(gid)[2] == "g1f3"


@pytest.mark.parametrize("said,again", [("no, don't play again", False), ("again", True), ("yes", True)])
def test_play_again(phone, seed, said, again):
    seed("e4 e5")
    p = phone()
    p.say("resign")
    heard = p.say(said)
    assert ("What is your first move" in heard) == again
    assert p.hung_up != again


def test_unclear_play_again_is_asked_once_more(phone, seed):
    seed("e4 e5")
    p = phone()
    p.say("resign")
    assert "didn't catch that" in p.say("what")
    assert not p.hung_up
    p.say("what")
    assert p.hung_up
