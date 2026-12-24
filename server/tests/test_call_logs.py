"""Call logs: web calls are logged apart from phone calls, turns without what was said."""
from datetime import datetime, timedelta, timezone

import pytest

import app as server
from conftest import CALLER, FRIEND
from models import CallLog, CallTurn, db


def turns():
    db.session.expire_all()
    return [(t.step, t.result) for t in db.session.query(CallTurn).order_by(CallTurn.created_at)]


def test_a_web_call_is_one_row(client, sign_in, seed):
    _, headers = sign_in(CALLER)
    seed("e4 e5")
    first = client.post("/api/voice", headers=headers)
    call = first.headers["X-Call-Id"]
    client.post("/api/voice/process_move", headers=headers, data={"CallId": call, "SpeechResult": "knight f3"})
    row = db.session.query(CallLog).one()
    assert (row.call_sid, row.call_type, row.moves_played, row.first_call) == (call, "web", 1, False)
    assert turns() == [("voice", "other"), ("process_move", "played")]


def test_a_call_number_works_only_for_its_player(client, sign_in):
    mine, theirs = sign_in(CALLER)[1], sign_in(FRIEND)[1]
    call = client.post("/api/voice", headers=mine).headers["X-Call-Id"]
    db.session.add(CallLog(id="1", call_sid="CA1", phone_number="15550002222", call_type="inbound"))
    db.session.commit()
    for stolen in (call, "CA1", "made-up"):
        assert client.post("/api/voice", headers=theirs, data={"CallId": stolen}).headers["X-Call-Id"] != stolen


@pytest.mark.parametrize("said,result", [
    ("knight f3", "played"), ("maybe knight f3", "confirm"), ("banana", "misheard"), ("", "silence"),
    ("I resign", "command"), ("help", "other")])
def test_what_a_turn_records(phone, seed, said, result):
    seed("e4 e5")
    phone().say(said)
    assert turns()[0] == ("process_move", result)


def test_turns_do_not_hold_words_or_numbers(phone, seed):
    seed("e4 e5")
    phone().say("knight f3")
    for t in db.session.query(CallTurn):
        assert set(vars(t)) - {"_sa_instance_state"} == {
            "id", "call_sid", "created_at", "step", "result", "confidence", "server_ms"}
        assert t.step in ("voice", "process_move") and t.result in ("played", "other")


def test_an_answer_to_a_question_is_one_turn(phone, seed):
    seed("e4 e5")
    p = phone()
    p.say("maybe knight f3")
    p.say("yes")
    assert turns().count(("confirm_move", "played")) == 1 and ("process_move", "played") not in turns()


def test_waiting_for_a_friend_does_not_fill_the_log(phone, seed):
    seed("e4", opponent=FRIEND)
    phone().stay_silent(6)
    assert len(turns()) <= 1


def test_a_failing_log_does_not_break_the_call(phone, seed, monkeypatch):
    seed("e4 e5")
    monkeypatch.setattr(server, "CallTurn", lambda **k: 1 / 0)
    assert "you played" in phone().say("knight f3")


def test_old_turns_are_deleted(phone, seed):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for days in (89, 91):
        db.session.add(CallTurn(id=str(days), call_sid="CA0", step="voice", result="other", server_ms=1,
                                created_at=now - timedelta(days=days)))
    db.session.commit()
    phone().call()
    db.session.expire_all()
    assert db.session.get(CallTurn, "89") and not db.session.get(CallTurn, "91")


def test_web_calls_do_not_count_as_phone_calls(client, phone, sign_in, monkeypatch):
    monkeypatch.setattr(server, "ADMIN_TOKEN", "admin")
    _, headers = sign_in(CALLER)
    client.post("/api/voice", headers=headers)
    phone().call()
    db.session.execute(db.update(CallLog).where(CallLog.call_type != "web").values(call_type=None))  # an old row
    db.session.commit()
    body = client.get("/api/admin/metrics", headers={"Authorization": "Bearer admin"}).get_json()
    assert body["total_calls"] == body["last_30_days"]["total_calls"] == 1
    assert body["last_30_days"]["web_calls"] == 1 and body["last_30_days"]["turns"]
    assert db.session.query(CallLog).filter_by(call_type=None).one().first_call
