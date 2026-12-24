"""What a real phone line does: dropped calls, overlapping requests, failures and noise."""
import threading

import chess
import pytest

import app as server
from conftest import CALLER, FakeEngine


def together(*requests):
    """Send these requests at the same moment; returns the replies."""
    replies = []

    def send(url, form):
        replies.append(server.app.test_client().post(url, data={"From": CALLER, **form}).data.decode())
    threads = [threading.Thread(target=send, args=r) for r in requests]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    return replies


@pytest.fixture
def meet(monkeypatch):
    """Make two requests wait for each other right after `name` has run."""
    def _meet(owner, name):
        both, real = threading.Barrier(2), getattr(owner, name)

        def slow(*args):
            result = real(*args)
            try:
                both.wait(1)
            except threading.BrokenBarrierError:
                pass
            return result
        monkeypatch.setattr(owner, name, slow)
    return _meet


def test_calling_back_says_where_the_game_stands(phone, seed):
    seed("e4 e5")
    p = phone()
    heard = p.call()
    assert "This is your game against" in heard and "My last move was e 5" in heard
    assert "This is your game" not in p.stay_silent()


def test_two_moves_at_once_play_one(seed, played, meet):
    gid = seed("e4 e5")
    meet(server.speech_moves, "interpret")
    replies = together(*[("/api/voice/process_move", {"SpeechResult": m}) for m in ("knight f3", "d4")])
    moves = played(gid)
    assert len(moves) == 3
    assert sum("you%20played" in r for r in replies) == 1 and sum("resume=1" in r for r in replies) == 1


def test_thara_moves_once_and_announces_only_that(seed, played, meet, monkeypatch):
    gid, answers = seed("e4"), iter(["g8f6", "b8c6"])
    monkeypatch.setattr(server, "_thara_move", lambda *a: chess.Move.from_uci(next(answers)))
    meet(server, "_think")
    replies = together(("/api/voice", {}), ("/api/voice", {}))
    assert len(played(gid)) == 2
    assert sum("I play" in r for r in replies) == 1


def test_takeback_during_another_move_is_not_applied_to_it(seed, played, meet):
    gid = seed("e4 e5")
    meet(server.speech_moves, "command")
    together(*[("/api/voice/process_move", {"SpeechResult": m}) for m in ("take back", "knight f3")])
    assert played(gid) in ([], ["e2e4", "e7e5", "g1f3"])


def test_a_server_error_is_spoken_and_the_call_goes_on(phone, seed, monkeypatch):
    seed("e4 e5")
    p, real, fail = phone(), server.speech_moves.interpret, [1]
    p.call()
    monkeypatch.setattr(server.speech_moves, "interpret", lambda *a: fail.pop() / 0 if fail else real(*a))
    heard = p.say("knight f3")
    assert "something went wrong on my side" in heard and "This is your game against" in heard
    assert "you played Knight f 3" in p.say("knight f3")


def test_a_lasting_error_ends_the_call(phone, seed, monkeypatch):
    seed("e4 e5")
    monkeypatch.setattr(server, "find_active_live_game", lambda *a: 1 / 0)
    p = phone()
    assert "call back a little later" in p.call() and p.hung_up


def test_without_an_engine_the_game_is_kept(phone, seed, played, game, monkeypatch):
    gid = seed("e4 e5")
    with monkeypatch.context() as m:
        m.setattr(FakeEngine, "play", lambda *a: 1 / 0)
        p = phone()
        heard = p.say("knight f3")
        assert "can't work out my move" in heard and "your turn" not in heard and p.hung_up
    assert game(gid).result == "*" and len(played(gid)) == 3
    assert "I play" in phone().call()


def test_one_engine_hiccup_goes_unnoticed(phone, seed, monkeypatch):
    seed("e4 e5")
    real, fail = FakeEngine.play, [1]
    monkeypatch.setattr(FakeEngine, "play", lambda *a: fail.pop() / 0 if fail else real(*a))
    assert "I play" in phone().say("knight f3")


def test_talk_in_the_room_is_not_read_back(phone, seed):
    seed("e4 e5")
    heard = phone().say("so then she said dinner is at seven and the kids were late")
    assert "I didn't hear a move" in heard and "dinner" not in heard


@pytest.mark.parametrize("words", ["he had to resign from his job", "draw the curtains", "take it back to the shop"])
def test_talk_does_not_end_the_game(phone, seed, game, played, words):
    gid = seed("e4 e5")
    phone().say(words)
    assert game(gid).result == "*" and len(played(gid)) == 2
