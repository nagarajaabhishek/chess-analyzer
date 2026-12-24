"""Mock sign-in ("123456" works for any phone number) must be an explicit choice."""
import os
import sys
import tempfile

import pytest

# `import app` reads the environment and opens the database, so point it at a
# temporary one first. Skipped when a conftest.py has already done this.
if "app" not in sys.modules:
    for _name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER",
                  "GEMINI_API_KEY", "ADMIN_TOKEN", "BASE_URL"):
        os.environ[_name] = ""
    os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as server
from models import AuthSession, db

PHONE = "15550001111"
TWILIO = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    """No Twilio, no environment flags, no network, no leftover codes."""
    def blocked(*args, **kwargs):
        raise AssertionError("test tried to use the network")

    monkeypatch.setattr("requests.sessions.Session.request", blocked)
    for name in TWILIO:
        monkeypatch.setattr(server, name, "")
    for name in ("ALLOW_MOCK_AUTH", "ENV", "FLASK_ENV"):
        monkeypatch.delenv(name, raising=False)
    for store in (server.pending_otps, server.otp_rate_limits):
        store.clear()
    with server.app.app_context():
        db.session.execute(db.delete(AuthSession))
        db.session.commit()


def sign_ins():
    """The token hashes of everyone who is signed in."""
    with server.app.app_context():
        return set(db.session.execute(db.select(AuthSession.token_hash)).scalars())


def request_code():
    return server.app.test_client().post("/api/auth", json={"phone": PHONE})


def verify(code):
    return server.app.test_client().post("/api/auth/verify", json={"phone": PHONE, "code": code})


def assert_closed():
    response = request_code()
    assert response.status_code == 500
    assert PHONE in server.pending_otps  # so verify() reaches the code comparison
    assert verify("123456").status_code == 400
    assert not sign_ins()


def test_closed_by_default_without_twilio():
    assert_closed()


@pytest.mark.parametrize("missing", TWILIO)
def test_closed_when_one_twilio_setting_is_missing(monkeypatch, missing):
    for name in TWILIO:
        monkeypatch.setattr(server, name, "" if name == missing else "test-value")
    assert_closed()


@pytest.mark.parametrize("value", ["", "false", "0", "yes"])
def test_only_true_enables_it(monkeypatch, value):
    monkeypatch.setenv("ALLOW_MOCK_AUTH", value)
    assert_closed()


@pytest.mark.parametrize("flag", ["ENV", "FLASK_ENV"])
def test_production_wins_over_the_flag(monkeypatch, flag):
    monkeypatch.setenv("ALLOW_MOCK_AUTH", "true")
    monkeypatch.setenv(flag, "production")
    assert_closed()


def test_flag_is_ignored_when_twilio_is_configured(monkeypatch):
    for name in TWILIO:
        monkeypatch.setattr(server, name, "test-value")
    monkeypatch.setenv("ALLOW_MOCK_AUTH", "true")
    assert request_code().get_json()["mock"] is False  # the blocked SMS send is caught
    assert verify("123456").status_code == 400
    assert not sign_ins()


def test_works_locally_when_enabled(monkeypatch):
    monkeypatch.setenv("ALLOW_MOCK_AUTH", "true")
    assert request_code().get_json()["mock"] is True
    response = verify("123456")
    assert response.status_code == 200
    assert server._token_hash(response.get_json()["token"]) in sign_ins()


def test_the_real_code_still_works(monkeypatch):
    monkeypatch.setenv("ALLOW_MOCK_AUTH", "true")
    request_code()
    assert verify(server.pending_otps[PHONE]["code"]).status_code == 200
