"""Shared fixtures: a fake Twilio phone, a scripted engine and a hard network block.

Nothing here can place a call, send an SMS or reach a database other than a
temporary SQLite file. No Stockfish binary is needed.
"""
import os
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET

# Must happen before `import app`: it reads the environment and opens the
# database at import time. load_dotenv() does not override variables that are set.
_TMP = tempfile.mkdtemp(prefix="chessnow-tests-")
for _name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER",
              "GEMINI_API_KEY", "THARA_LOCAL_AI", "THARA_AGENT_GEMINI", "ADMIN_TOKEN", "BASE_URL",
              "FLASK_ENV", "ENV", "TWILIO_USE_LOCAL_WHISPER",
              "FEEDBACK_EMAIL", "RESEND_API_KEY"):
    os.environ[_name] = ""
os.environ["ALLOW_MOCK_AUTH"] = "true"
os.environ["ALLOW_UNSIGNED_TWILIO"] = "true"  # the fake phone does not sign its requests
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TMP, "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess
import chess.engine
import pytest

import app as server
import puzzles
from models import AuthSession, CallLog, CallTurn, EventLog, Game, Practice, PuzzleResult, User, db

server.CACHE_FILE = os.path.join(_TMP, "analysis_cache.json")

CALLER = "+15550001111"
FRIEND = "+15550002222"


# Real Lichess puzzles: two moves with a check at the start, and a mate in one
PUZZLES = [
    puzzles.Puzzle("hZuFe", 1500, "8/1R3pk1/4P3/2P2K1p/6p1/8/7P/5r2 w - - 0 1", ("f5g5", "g4g3", "h2g3"), ("endgame",)),
    puzzles.Puzzle("mate1", 900, "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", ("a1a8",), ("mateIn1",)),
]


def digits(phone):
    return "".join(filter(str.isdigit, phone))


class FakeEngine:
    """Plays the first legal move in UCI order, so replies are repeatable."""

    white_cp = 0  # its opinion of every position, for draw offers
    calls = []    # what it was asked to do

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def configure(self, options):
        self.calls.append(options)

    def play(self, board, limit):
        self.calls.append(limit)
        return chess.engine.PlayResult(min(board.legal_moves, key=lambda m: m.uci()), None)

    def analyse(self, board, limit, multipv=None):
        self.calls.append(limit)
        if multipv is None:
            return {"score": chess.engine.PovScore(chess.engine.Cp(self.white_cp), chess.WHITE)}
        moves = sorted(board.legal_moves, key=lambda m: m.uci())
        return [{"score": chess.engine.PovScore(chess.engine.Cp(-i), board.turn), "pv": [m]}
                for i, m in enumerate(moves[:multipv])]


class Phone:
    """Behaves like Twilio: speaks <Say>, follows <Redirect>, waits at <Gather>."""

    def __init__(self, client, number):
        self.client = client
        self.number = number
        self.sid = "CA" + uuid.uuid4().hex
        self.action = "/api/voice/process_move"
        self.after_silence = []
        self.hung_up = False

    def _request(self, url, **fields):
        response = self.client.post(url, data={"From": self.number, "CallSid": self.sid, **fields})
        assert response.status_code == 200, response.data
        return self._follow(list(ET.fromstring(response.data)))

    def _follow(self, verbs):
        """Work through TwiML until the call waits for input or ends."""
        heard = []
        for _ in range(8):
            for i, verb in enumerate(verbs):
                if verb.tag == "Say":
                    heard.append(verb.text.strip())
                elif verb.tag == "Gather":
                    heard += [say.text.strip() for say in verb.findall("Say")]
                    self.action = verb.get("action")
                    self.after_silence = verbs[i + 1:]
                    return " ".join(heard)
                elif verb.tag == "Hangup":
                    self.hung_up = True
                    return " ".join(heard)
                elif verb.tag == "Redirect":
                    response = self.client.post(verb.text, data={"From": self.number, "CallSid": self.sid})
                    assert response.status_code == 200, response.data
                    verbs = list(ET.fromstring(response.data))
                    break
            else:
                return " ".join(heard)
        raise AssertionError("TwiML redirect loop: " + " | ".join(heard))

    def call(self, choose="game"):
        """Call, and pick this at the first question if there is one. None leaves it open."""
        heard = self._request("/api/voice")
        if choose and self.action.startswith("/api/voice/menu"):
            heard += " " + self.say(choose)
        return heard

    def say(self, text):
        return self._request(self.action, SpeechResult=text)

    def press(self, key):
        return self._request(self.action, Digits=key)

    def stay_silent(self, times=1):
        """Let <Gather> time out this many times; returns everything heard."""
        return " ".join(filter(None, (self._follow(self.after_silence) for _ in range(times) if not self.hung_up)))


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """Fresh tables, fresh in-memory auth state, no network, scripted engine."""
    def blocked(*args, **kwargs):
        raise AssertionError(f"test tried to use the network: {args[:1]}")

    monkeypatch.setattr("requests.sessions.Session.request", blocked)
    monkeypatch.setattr(server, "find_stockfish", lambda: "fake-stockfish")
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda *a, **k: FakeEngine())
    monkeypatch.setattr(FakeEngine, "calls", [])
    monkeypatch.setattr(server, "_library", {p.id: p for p in PUZZLES})
    monkeypatch.setattr(server.random, "gauss", lambda mean, spread: mean)  # no mistakes unless a test wants them
    for store in (server.pending_otps, server.otp_rate_limits, server.agent._asked):
        store.clear()
    with server.app.app_context():
        for model in (AuthSession, CallLog, CallTurn, EventLog, Game, Practice, PuzzleResult, User):
            db.session.execute(db.delete(model))
        db.session.commit()
        yield
        db.session.remove()


@pytest.fixture
def client():
    return server.app.test_client()


@pytest.fixture
def phone(client):
    return lambda number=CALLER: Phone(client, number)


@pytest.fixture
def seed():
    """Create an in-progress game from SAN moves; returns its id."""
    def _seed(moves="", color="white", number=CALLER, opponent=None, **fields):
        me = digits(number)
        them = digits(opponent) if opponent else None
        for p in filter(None, (me, them)):
            if not db.session.get(User, p):
                db.session.add(User(phone_number=p))
        white, black = (me, them) if color == "white" else (them, me)
        game = Game(id=str(uuid.uuid4()), user_phone=me, white_phone=white, black_phone=black,
                    source="voice_pvp" if them else "voice_bot",
                    bot_elo=None if them else 1400, pgn="", result="*",
                    player_color=None if them else color, **fields)
        db.session.add(game)
        board = chess.Board()
        for san in moves.split():
            board.push_san(san)
        if board.move_stack:
            server._save_pgn(game, board)
        db.session.commit()
        return game.id
    return _seed


@pytest.fixture
def game():
    def _game(game_id):
        db.session.expire_all()
        return db.session.get(Game, game_id)
    return _game


@pytest.fixture
def played(game):
    """UCI moves stored for a game."""
    return lambda game_id: [m.uci() for m in server._board_from_pgn(game(game_id).pgn).move_stack]


@pytest.fixture
def sign_in(client):
    """Web sign-in in mock mode; returns (phone the server reports, auth headers)."""
    def _sign_in(number):
        assert client.post("/api/auth", json={"phone": number}).status_code == 200
        body = client.post("/api/auth/verify", json={"phone": number, "code": "123456"}).get_json()
        return body["phone"], {"Authorization": "Bearer " + body["token"]}
    return _sign_in
