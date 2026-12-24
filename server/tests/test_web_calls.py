"""Calls from the website: who may call, and what the page needs from the replies."""
import time

import chess
import pytest

import app as server
from conftest import CALLER, FRIEND, digits
from models import CallLog, Game, db

CONVERSATION = ["/api/voice", "/api/voice/calibrate", "/api/voice/process_move",
                "/api/voice/process_promotion", "/api/voice/confirm_move", "/api/voice/menu", "/api/voice/practice",
                "/api/voice/practice/answer"]


@pytest.fixture
def web(client, sign_in, monkeypatch):
    """A signed-in page on a server that checks Twilio's signature, as in production."""
    _, headers = sign_in(CALLER)
    monkeypatch.setattr(server, "TWILIO_AUTH_TOKEN", "test-token")

    def post(url, **form):
        return client.post(url, data=form, headers=headers)
    return post


def test_every_conversation_route_is_covered():
    voice = {r.rule for r in server.app.url_map.iter_rules() if r.rule.startswith("/api/voice")}
    json_or_twilio = {"/api/voice/call_status", "/api/voice/challenge", "/api/voice/pending_challenges",
                      "/api/voice/decline_challenge", "/api/voice/stream"}
    assert voice - json_or_twilio == set(CONVERSATION)


@pytest.mark.parametrize("url", CONVERSATION)
def test_who_may_call(web, client, url):
    assert web(url, SpeechResult="yes").status_code == 200
    assert client.post(url, data={"From": CALLER}).status_code == 403
    for bad in ("Bearer ", "Bearer nonsense"):
        assert client.post(url, data={"From": CALLER}, headers={"Authorization": bad}).status_code == 401
    assert client.post(url, data={"From": CALLER}, headers={"Authorization": "Basic x"}).status_code == 403


def test_an_expired_sign_in_is_refused(web, monkeypatch):
    later = time.time() + 31 * 24 * 3600
    monkeypatch.setattr(server.time, "time", lambda: later)
    assert web("/api/voice").status_code == 401


def test_call_status_stays_with_twilio(web):
    assert web("/api/voice/call_status", CallSid="CA1").status_code == 403


def test_a_page_cannot_act_as_someone_else(web, seed, game):
    seed("d4 d5")
    theirs = seed("e4 e5", number=FRIEND)
    web("/api/voice/process_move", From=FRIEND, SpeechResult="I resign")
    assert game(theirs).result == "*"


def test_a_page_cannot_write_to_a_phone_call_log(web, seed):
    seed("e4 e5")
    db.session.add(CallLog(id="1", call_sid="CA1", phone_number=digits(FRIEND), moves_played=0))
    db.session.commit()
    web("/api/voice/process_move", CallSid="CA1", SpeechResult="knight f3")
    db.session.expire_all()
    log = db.session.get(CallLog, "1")
    assert log.moves_played == 0 and log.game_id is None


def test_calling_back_continues_the_game(web, seed, game):
    gid = seed("e4 e5")
    heard = web("/api/voice", resume="1", force_new="1", elo="800").data.decode()
    assert "This is your game against" in heard and "My last move was" in heard
    assert game(gid).result == "*" and db.session.query(Game).count() == 1


def test_a_move_cannot_be_played_for_thara(web, seed, game):
    """The reply that makes Thara move was lost; the caller speaks again."""
    gid = seed("")
    assert b"<Redirect>" in web("/api/voice/process_move", SpeechResult="e4").data
    for text in ("e5", "take back", "offer a draw"):
        assert web("/api/voice/process_move", SpeechResult=text).data.count(b"<Redirect>/api/voice</Redirect>") == 1
    assert len(server._board_from_pgn(game(gid).pgn).move_stack) == 1
    web("/api/voice", resume="1")
    assert server._board_from_pgn(game(gid).pgn).turn == chess.WHITE


def test_no_live_audio_for_web_calls(web, seed, monkeypatch):
    seed("e4 e5")
    monkeypatch.setenv("TWILIO_USE_LOCAL_WHISPER", "true")
    reply = web("/api/voice").data
    assert b"<Gather" in reply and b"<Stream" not in reply


def test_help_before_the_first_move_is_answered(phone, seed):
    seed("")
    heard = phone().say("help")
    assert "You can say a move like" in heard and "Welcome" not in heard


def test_check_is_said_once(phone, seed, monkeypatch):
    seed("e4 e5 d4 a6 a3")
    monkeypatch.setattr(server, "_thara_move", lambda *a: chess.Move.from_uci("f8b4"))
    assert phone().call().count("check") == 1
