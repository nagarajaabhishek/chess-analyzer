"""Whole-call behaviour that already works and must keep working."""
import pytest
from twilio.request_validator import RequestValidator

import app as server
from conftest import CALLER, FRIEND, digits
from models import CallLog, Game, User, db


def test_first_call_asks_strength_then_starts_as_white(phone):
    p = phone()
    assert "are you new to chess" in p.call()
    assert "You are playing White" in p.say("casual")
    assert db.session.get(User, digits(CALLER)).elo == 1200


def test_move_is_answered_and_saved(phone, seed, played):
    gid = seed()
    heard = phone().say("e4")
    assert "you played e 4" in heard and "I play" in heard
    assert len(played(gid)) == 2


def test_game_resumes_on_the_next_call(phone, seed, played):
    gid = seed("e4 e5")
    assert "This is your game against" in phone().call()
    phone().say("knight f3")
    assert played(gid)[:3] == ["e2e4", "e7e5", "g1f3"]


def test_checkmate_ends_game_and_changes_rating(phone, seed, game):
    gid = seed("e4 e5 Qh5 Nc6 Bc4 Nf6")
    assert "Congratulations! You win" in phone().say("h5 to f7")
    assert game(gid).result == "1-0"
    assert db.session.get(User, digits(CALLER)).elo > 1000


def test_play_again_and_goodbye(phone, seed):
    seed("e4 e5")
    p = phone()
    p.press("1")
    assert "What is your first move" in p.say("yes")
    p.say("resign")
    p.say("no thanks")
    assert p.hung_up


def test_pvp_turns_alternate(phone, seed, played):
    gid = seed(number=CALLER, opponent=FRIEND)
    white, black = phone(CALLER), phone(FRIEND)
    assert "Waiting for Player 1111 to move" in black.call()
    white.say("e4")
    black.call()
    black.say("e5")
    assert played(gid) == ["e2e4", "e7e5"]


def test_silence_is_counted_and_reprompts(phone, seed):
    seed()
    p = phone()
    p.call()
    assert "didn't hear anything" in p.say("")
    assert db.session.query(CallLog).one().speech_retries == 1


def test_unsigned_requests_are_rejected_when_a_token_is_set(client, monkeypatch):
    monkeypatch.setattr(server, "TWILIO_AUTH_TOKEN", "test-token")
    assert client.post("/api/voice", data={"From": CALLER}).status_code == 403


def test_signed_requests_are_accepted(client, seed, monkeypatch):
    monkeypatch.setattr(server, "TWILIO_AUTH_TOKEN", "test-token")
    seed("e4 e5")
    path, form = "/api/voice?msg=Ok%2C%20you%20played%20e%204.", {"From": CALLER}
    signature = RequestValidator("test-token").compute_signature("https://localhost" + path, form)
    reply = client.post(path, data=form, headers={"X-Twilio-Signature": signature})
    assert reply.status_code == 200
