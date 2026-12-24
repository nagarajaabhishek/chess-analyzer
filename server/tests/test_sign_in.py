"""Website sign-ins: kept in the database, revocable, useless if the table leaks."""
import time

import app as server
from conftest import CALLER, digits
from models import AuthSession, db


def games(client, headers):
    return client.get(f"/api/games?phone={digits(CALLER)}", headers=headers).status_code


def test_a_sign_in_survives_a_restart(client, sign_in):
    _, headers = sign_in(CALLER)
    server.pending_otps.clear()  # all that memory still holds
    db.session.remove()
    assert games(client, headers) == 200


def test_the_token_itself_is_not_stored(client, sign_in):
    _, headers = sign_in(CALLER)
    row = db.session.query(AuthSession).one()
    assert headers["Authorization"].split()[1] not in str(vars(row))
    assert games(client, {"Authorization": f"Bearer {row.token_hash}"}) == 401


def test_sign_out_ends_only_this_sign_in(client, sign_in):
    _, phone = sign_in(CALLER)
    server.otp_rate_limits.clear()
    _, laptop = sign_in(CALLER)
    assert client.post("/api/auth/signout", headers=phone).status_code == 200
    assert (games(client, phone), games(client, laptop)) == (401, 200)
    assert client.post("/api/auth/signout", headers=phone).status_code == 401


def test_sign_out_with_the_token_in_the_body(client, sign_in):
    _, headers = sign_in(CALLER)
    client.post("/api/auth/signout", json={"token": headers["Authorization"].split()[1]})
    assert games(client, headers) == 401


def test_sign_ins_expire_and_are_cleared(client, sign_in, monkeypatch):
    _, headers = sign_in(CALLER)
    now = time.time()
    monkeypatch.setattr(server.time, "time", lambda: now + 30 * 86400 - 60)
    assert games(client, headers) == 200
    monkeypatch.setattr(server.time, "time", lambda: now + 30 * 86400 + 60)
    assert games(client, headers) == 401
    server._prune_expired_sessions_and_otps()
    assert db.session.query(AuthSession).count() == 0


def test_odd_tokens_are_refused(client):
    for token in (["x"], 5, {"a": 1}, ""):
        assert client.post("/api/auth/signout", json={"token": token}).status_code == 401
