"""Callers who hide their number: one unrated game per call, shared with nobody."""
import pytest

import app as server
from models import CallLog, Game, User, db

HIDDEN = ["anonymous", "Anonymous", "", "+266696687", "+7378742833", "2562533", "+86282452253"]


@pytest.mark.parametrize("number", HIDDEN)
def test_each_call_has_its_own_game(phone, number):
    one, two = phone(number), phone(number)
    assert "Your number is hidden" in one.call()
    one.say("casual")
    one.say("e4")
    two.call()
    two.say("new")
    two.say("play")  # rather than a lesson first
    games = db.session.query(Game).all()
    assert len(games) == 2 and len({g.user_phone for g in games}) == 2
    assert "you played e 5" not in two.say("e4")
    assert max(len(g.user_phone) for g in games) <= 30


def test_not_rated_not_texted_and_can_play_again(phone, monkeypatch):
    for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER"):
        monkeypatch.setattr(server, name, "x")
    monkeypatch.setattr(server, "_twilio_request_is_valid", lambda: True)
    sent = []
    monkeypatch.setattr(server.requests, "post", lambda *a, **k: sent.append(a))
    p = phone("anonymous")
    p.call()
    p.say("casual")
    heard = p.say("I resign")
    assert "You resigned" in heard and "rating changed" not in heard and not sent
    assert db.session.query(User).one().elo == 1200
    assert "What is your first move" in p.say("yes")


def test_the_game_ends_with_the_call(phone, client):
    p = phone("anonymous")
    p.call()
    p.say("casual")
    form = {"From": "anonymous", "CallSid": db.session.query(CallLog).one().call_sid,
            "CallStatus": "completed", "CallDuration": "30"}
    assert client.post("/api/voice/call_status", data=form).status_code == 204
    db.session.expire_all()
    assert db.session.query(Game).one().result == "aborted"
    log = db.session.query(CallLog).one()
    assert (log.phone_number, log.first_call, log.duration_seconds) == (None, False, 30)


def test_a_known_number_keeps_its_game_after_the_call(phone, client):
    p = phone()
    p.call()
    p.say("casual")
    client.post("/api/voice/call_status", data={"From": "+15550001111", "CallSid": "CA9", "CallStatus": "completed"})
    db.session.expire_all()
    assert db.session.query(Game).one().result == "*"


def test_ordinary_foreign_numbers_are_not_hidden(phone):
    phone("+442079460000").call()
    assert db.session.query(User).one().phone_number == "442079460000"
