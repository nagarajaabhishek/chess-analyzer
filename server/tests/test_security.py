"""Unsigned Twilio requests are refused, and secrets and error details stay on the server."""
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

import pytest
import requests
from twilio.request_validator import RequestValidator

# `import app` reads the environment and opens the database, so point it at a
# temporary one first. Skipped when a conftest.py has already done this.
if "app" not in sys.modules:
    for _name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER",
                  "GEMINI_API_KEY", "ADMIN_TOKEN", "BASE_URL"):
        os.environ[_name] = ""
    os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as server
import commentary
from models import AuthSession, db

SECRET = "secret-detail-4242"
PHONE = "15550001111"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    """No Twilio token, no environment flags, no network."""
    def blocked(*args, **kwargs):
        raise AssertionError("test tried to use the network")

    monkeypatch.setattr("requests.sessions.Session.request", blocked)
    monkeypatch.setattr(server, "TWILIO_AUTH_TOKEN", "")
    monkeypatch.setitem(server.app.config, "TESTING", False)
    for name in ("ALLOW_UNSIGNED_TWILIO", "ENV", "FLASK_ENV", "BASE_URL"):
        monkeypatch.delenv(name, raising=False)


# ── Twilio signatures ──

def call_status(signature=None):
    # No CallSid, so an accepted request changes nothing and returns 204.
    headers = {"X-Twilio-Signature": signature} if signature else {}
    return server.app.test_client().post("/api/voice/call_status", headers=headers).status_code


def test_unsigned_refused_by_default():
    assert call_status() == 403


@pytest.mark.parametrize("path", [
    "/api/voice", "/api/voice/calibrate", "/api/voice/process_move", "/api/voice/process_promotion",
    "/api/voice/confirm_move", "/api/voice/menu", "/api/voice/practice", "/api/voice/practice/answer", "/api/voice/call_status",
])
def test_every_voice_webhook_is_refused(path):
    assert server.app.test_client().post(path).status_code == 403


@pytest.mark.parametrize("value", ["", "false", "0", "yes"])
def test_only_true_allows_unsigned(monkeypatch, value):
    monkeypatch.setenv("ALLOW_UNSIGNED_TWILIO", value)
    assert call_status() == 403


def test_unsigned_allowed_when_enabled(monkeypatch):
    monkeypatch.setenv("ALLOW_UNSIGNED_TWILIO", "true")
    assert call_status() == 204


@pytest.mark.parametrize("flag", ["ENV", "FLASK_ENV"])
def test_production_wins_over_the_flag(monkeypatch, flag):
    monkeypatch.setenv("ALLOW_UNSIGNED_TWILIO", "true")
    monkeypatch.setenv(flag, "production")
    assert call_status() == 403


def test_token_means_signatures_are_checked(monkeypatch):
    monkeypatch.setattr(server, "TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("ALLOW_UNSIGNED_TWILIO", "true")
    good = RequestValidator("test-token").compute_signature(
        "https://localhost/api/voice/call_status", {})
    assert call_status() == 403
    assert call_status("wrong") == 403
    assert call_status(good) == 204


def test_flask_testing_still_skips_the_check(monkeypatch):
    monkeypatch.setitem(server.app.config, "TESTING", True)
    assert call_status() == 204


# ── Gemini key ──

def test_gemini_key_is_sent_in_a_header(monkeypatch):
    sent = {}

    def post(url, **kwargs):
        sent.update(kwargs, url=url)
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"candidates": [{"content": {"parts": [{"text": "Good move."}]}, "finishReason": "STOP"}]}'
        return response

    monkeypatch.delenv("THARA_LOCAL_AI", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    monkeypatch.setattr(commentary.requests, "post", post)
    assert commentary.ask_ai("Say something.") == "Good move."
    assert sent["headers"] == {"x-goog-api-key": SECRET}
    assert SECRET not in sent["url"]


def test_gemini_failure_does_not_log_the_key(monkeypatch, capsys):
    def post(url, headers, **kwargs):
        # What requests raises, quoting the value, when a key was pasted with a line break.
        raise requests.exceptions.InvalidHeader(f"Invalid header value: {headers['x-goog-api-key']!r}")

    monkeypatch.delenv("THARA_LOCAL_AI", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    monkeypatch.setattr(commentary.requests, "post", post)
    assert commentary.ask_ai("Say something.") == ""
    output = capsys.readouterr()
    assert "InvalidHeader" in output.out
    assert SECRET not in output.out + output.err


# ── Error responses ──

def boom(*args, **kwargs):
    raise RuntimeError(SECRET)


# Each route, and the function it calls that is made to fail.
@pytest.mark.parametrize("method, path, breaks", [
    ("GET", "/api/stats/public", "db.session.execute"),
    ("GET", "/api/games/live", "db.session.execute"),
    ("GET", "/api/games/someone", "requests.get"),
    ("POST", "/api/live_eval", "find_stockfish"),
    ("POST", "/api/auth", "_prune_expired_sessions_and_otps"),
    ("POST", "/api/auth/verify", "_prune_expired_sessions_and_otps"),
    ("GET", f"/api/games?phone={PHONE}", "db.session.execute"),
    ("POST", "/api/voice/challenge", "_live_games"),
    ("GET", f"/api/voice/pending_challenges?phone={PHONE}", "db.session.execute"),
    ("POST", "/api/voice/decline_challenge", "_live_games"),
    ("POST", "/api/metrics/event", "db.session.commit"),
])
def test_errors_are_logged_but_not_returned(monkeypatch, caplog, method, path, breaks):
    with server.app.app_context():
        db.session.merge(AuthSession(token_hash=server._token_hash("test-session"), phone_number=PHONE,
                                     expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=1)))
        db.session.commit()
    target = server
    *parents, name = breaks.split(".")
    for parent in parents:
        target = getattr(target, parent)
    monkeypatch.setattr(target, name, boom)
    body = {"phone": PHONE, "opponent_phone": "15550002222", "game_id": "g", "event": "dial_click",
            "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"}
    response = server.app.test_client().open(
        path, method=method, json=body if method == "POST" else None,
        headers={"Authorization": "Bearer test-session"})
    assert response.status_code == 500
    assert response.get_json() == {"error": "Something went wrong. Please try again."}
    assert SECRET in caplog.text


def test_analysis_errors_are_logged_but_not_returned(monkeypatch, caplog):
    monkeypatch.setattr(server, "find_stockfish", lambda: "fake-stockfish")
    monkeypatch.setattr(server.chess.engine.SimpleEngine, "popen_uci", boom)
    monkeypatch.setitem(server.tasks, "t", {"status": "running", "progress": 0, "total": 0,
                                            "result": None, "error": None})
    server.run_analysis("t", "1. e4 e5 *", "", 0.1)
    response = server.app.test_client().get("/api/status/t")
    assert response.get_json()["error"] == "Analysis failed. Please try again."
    assert SECRET not in response.get_data(as_text=True)
    assert SECRET in caplog.text
