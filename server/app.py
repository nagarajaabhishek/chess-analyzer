import os
import io
import secrets
import json
import math
import uuid
import re
import subprocess
import threading
import requests
import hmac
import hashlib
import time
from functools import wraps
from collections import OrderedDict, namedtuple
from contextlib import contextmanager
from xml.sax.saxutils import escape as _xml_escape
import chess
import chess.pgn
import chess.engine
import random
import urllib.parse
from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_sock import Sock
from datetime import datetime, timedelta, timezone
from sqlalchemy import or_, and_, select, func
from dotenv import load_dotenv
import base64
from pydub import AudioSegment
import audioop
import wave
from twilio.request_validator import RequestValidator

load_dotenv()


app = Flask(__name__, static_url_path="", static_folder="../client/static")
sock = Sock(app)
tasks = {}  # In-memory task store

# ── Database Configuration ──
from models import db, AuthSession, User, Game, CallLog, CallTurn, EventLog, Feedback, Practice, PuzzleResult
import agent
import commentary
import lessons
import puzzles
import speech_moves
from phone_numbers import NANP_ONLY_MSG, canonical, canonical_nanp, is_hidden

raw_db_url = os.environ.get("DATABASE_URL", "").strip()
if raw_db_url:
    if raw_db_url.startswith("postgres://"):
        raw_db_url = raw_db_url.replace("postgres://", "postgresql://", 1)
    app.config["SQLALCHEMY_DATABASE_URI"] = raw_db_url
    print("🌐  Connected to Online PostgreSQL Database.")
else:
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///database.db"
    print("💾  Connected to Local SQLite Database.")

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
# Hosted databases drop idle connections; without this the first call after a quiet spell fails.
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
db.init_app(app)

with app.app_context():
    db.create_all()

    # Additive migration for database.db files created before the live-voice-game
    # columns existed on Game — never drops or rewrites existing data.
    _inspector = db.inspect(db.engine)
    if "games" in _inspector.get_table_names():
        _existing_cols = {c["name"] for c in _inspector.get_columns("games")}
        _migrations = {
            "source":      "ALTER TABLE games ADD COLUMN source VARCHAR(20) DEFAULT 'analyzed'",
            "white_phone": "ALTER TABLE games ADD COLUMN white_phone VARCHAR(30)",
            "black_phone": "ALTER TABLE games ADD COLUMN black_phone VARCHAR(30)",
            "bot_elo":     "ALTER TABLE games ADD COLUMN bot_elo INTEGER",
            "commentary_style": "ALTER TABLE games ADD COLUMN commentary_style VARCHAR(30) DEFAULT 'formal'",
            "draw_offered_by": "ALTER TABLE games ADD COLUMN draw_offered_by VARCHAR(30)",
            "pending_promotion_uci": "ALTER TABLE games ADD COLUMN pending_promotion_uci VARCHAR(5)",
            "pending_ambiguous_moves": "ALTER TABLE games ADD COLUMN pending_ambiguous_moves TEXT",
            "pending_confirmation_uci": "ALTER TABLE games ADD COLUMN pending_confirmation_uci VARCHAR(5)",
            "player_color": "ALTER TABLE games ADD COLUMN player_color VARCHAR(5)",
            "last_activity_at": "ALTER TABLE games ADD COLUMN last_activity_at DATETIME",
            "white_acknowledged": "ALTER TABLE games ADD COLUMN white_acknowledged BOOLEAN DEFAULT FALSE",
            "black_acknowledged": "ALTER TABLE games ADD COLUMN black_acknowledged BOOLEAN DEFAULT FALSE",
            "hints_used": "ALTER TABLE games ADD COLUMN hints_used INTEGER DEFAULT 0",
        }
        for _col, _stmt in _migrations.items():
            if _col not in _existing_cols:
                db.session.execute(db.text(_stmt))
        # Backfill so pre-existing in-progress games don't look infinitely idle on first boot.
        db.session.execute(db.text(
            "UPDATE games SET last_activity_at = created_at WHERE last_activity_at IS NULL"
        ))
        db.session.commit()

    if "users" in _inspector.get_table_names():
        _existing_cols = {c["name"] for c in _inspector.get_columns("users")}
        if "elo" not in _existing_cols:
            db.session.execute(db.text("ALTER TABLE users ADD COLUMN elo INTEGER DEFAULT 1000"))
        if "sms_opt_out" not in _existing_cols:
            db.session.execute(db.text("ALTER TABLE users ADD COLUMN sms_opt_out BOOLEAN DEFAULT FALSE"))
        if "puzzle_level" not in _existing_cols:
            db.session.execute(db.text("ALTER TABLE users ADD COLUMN puzzle_level INTEGER"))
        if "lessons_done" not in _existing_cols:
            db.session.execute(db.text("ALTER TABLE users ADD COLUMN lessons_done INTEGER"))
        db.session.commit()

    if "call_logs" in _inspector.get_table_names():
        _existing_cols = {c["name"] for c in _inspector.get_columns("call_logs")}
        _calllog_migrations = {
            "call_type":       "ALTER TABLE call_logs ADD COLUMN call_type VARCHAR(30)",
            "first_call":      "ALTER TABLE call_logs ADD COLUMN first_call BOOLEAN DEFAULT FALSE",
            "moves_played":    "ALTER TABLE call_logs ADD COLUMN moves_played INTEGER DEFAULT 0",
            "speech_retries":  "ALTER TABLE call_logs ADD COLUMN speech_retries INTEGER DEFAULT 0",
            "confirm_prompts": "ALTER TABLE call_logs ADD COLUMN confirm_prompts INTEGER DEFAULT 0",
            "first_move_at":   "ALTER TABLE call_logs ADD COLUMN first_move_at TIMESTAMP",
        }
        for _col, _stmt in _calllog_migrations.items():
            if _col not in _existing_cols:
                db.session.execute(db.text(_stmt))
        db.session.commit()

@app.before_request
def handle_options_preflight():
    if request.method == "OPTIONS":
        return app.make_default_options_response()


@app.after_request
def add_cors_headers(response):
    origin = request.headers.get("Origin")
    if origin:
        allowed_origins = [
            "https://chessnow.app",
            "https://www.chessnow.app",
            "http://localhost:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:5174"
        ]
        if origin in allowed_origins or origin.endswith(".chessnow.app"):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization"
            response.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS,PUT,DELETE"
            response.headers["Access-Control-Allow-Credentials"] = "true"
    return response


def _server_error():
    """Log the exception being handled and return a 500 that reveals nothing about it."""
    app.logger.exception("%s %r failed", request.method, request.path)
    return jsonify({"error": "Something went wrong. Please try again."}), 500


# ── Twilio credentials (loaded from .env) ──
# All Twilio REST calls and webhook-signature verification authenticate with the
# account-level Account SID + Auth Token pair. (An API Key SID/Secret pair would also
# work for REST calls, but not for RequestValidator, so we standardize on the Auth Token.)
TWILIO_ACCOUNT_SID  = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN   = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_PHONE_NUMBER = os.environ.get("TWILIO_PHONE_NUMBER", "")

# Bearer token for the read-only retention-metrics endpoint (/api/admin/metrics).
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
CHESS_VOCABULARY_HINTS = (
    "pawn, knight, bishop, rook, queen, king, castle, takes, check, checkmate, "
    "alpha, bravo, charlie, delta, echo, foxtrot, golf, hotel, "
    "a1, a2, a3, a4, a5, a6, a7, a8, b1, b2, b3, b4, b5, b6, b7, b8, "
    "c1, c2, c3, c4, c5, c6, c7, c8, d1, d2, d3, d4, d5, d6, d7, d8, "
    "e1, e2, e3, e4, e5, e6, e7, e8, f1, f2, f3, f4, f5, f6, f7, f8, "
    "g1, g2, g3, g4, g5, g6, g7, g8, h1, h2, h3, h4, h5, h6, h7, h8, "
    "resign, draw, takeback, undo, repeat, position, last move, whose turn, status, help"
)

# Public base URL for game review links (override via BASE_URL env var)
BASE_URL = os.environ.get("BASE_URL", "https://chessnow.app")
# Inbound local-number voice rate used for cost-per-game estimates (USD/min).
TWILIO_VOICE_COST_PER_MIN = float(os.environ.get("TWILIO_VOICE_COST_PER_MIN", "0.0085"))


def _unsigned_twilio_allowed():
    """Whether voice webhooks accept requests without a Twilio signature.

    That lets anyone who can reach the server fake calls and moves, so it needs an
    explicit ALLOW_UNSIGNED_TWILIO=true and never applies on a production server or
    when TWILIO_AUTH_TOKEN is set, because real signatures can then be checked.
    """
    if TWILIO_AUTH_TOKEN:
        return False
    if "production" in (os.environ.get("ENV"), os.environ.get("FLASK_ENV")):
        return False
    return os.environ.get("ALLOW_UNSIGNED_TWILIO", "").strip().lower() == "true"


if _unsigned_twilio_allowed():
    print("⚠️  ALLOW_UNSIGNED_TWILIO is on — anyone who can reach this server can fake "
          "calls and moves. Use it for local development only.")
elif not TWILIO_AUTH_TOKEN:
    print("⚠️  TWILIO_AUTH_TOKEN not set — all Twilio voice requests will be refused. Set it "
          "(Twilio console), or for local development set ALLOW_UNSIGNED_TWILIO=true in server/.env.")

CACHE_FILE = "analysis_cache.json"
analysis_cache = {}
cache_lock = threading.Lock()

def load_cache():
    global analysis_cache
    if os.path.exists(CACHE_FILE):
        try:
            with cache_lock:
                with open(CACHE_FILE, "r") as f:
                    analysis_cache = json.load(f)
            print(f"♟  Loaded {len(analysis_cache)} cached game reviews.")
        except Exception as e:
            print(f"⚠️ Failed to load analysis cache: {e}")

def save_cache():
    try:
        temp_file = CACHE_FILE + ".tmp"
        with cache_lock:
            with open(temp_file, "w") as f:
                json.dump(analysis_cache, f)
            os.replace(temp_file, CACHE_FILE)
    except Exception as e:
        print(f"⚠️ Failed to save analysis cache: {e}")

load_cache()  # Load cached game reviews from disk at module level


# ──────────────────────────────────────────────
# Stockfish helpers
# ──────────────────────────────────────────────

def find_stockfish():
    """Locate the Stockfish binary on common paths."""
    paths = [
        "/opt/homebrew/bin/stockfish",   # Apple Silicon Mac
        "/usr/local/bin/stockfish",       # Intel Mac (Homebrew)
        "/usr/bin/stockfish",             # Linux
        "/usr/games/stockfish",           # Linux (games)
    ]
    for path in paths:
        if os.path.exists(path):
            return path
    try:
        result = subprocess.run(["which", "stockfish"], capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return None


def get_cp(score, mate_score=10000):
    """Convert a chess.engine Score to centipawns (relative to side to move)."""
    if score.is_mate():
        m = score.mate()
        return (mate_score - abs(m) * 10) * (1 if m > 0 else -1)
    cp = score.score()
    return cp if cp is not None else 0


def win_prob(cp_white):
    """Map centipawns (white perspective) → win probability 0-100."""
    cp_white = max(-1500, min(1500, cp_white))
    return round(50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp_white)) - 1), 1)


def _move_accuracy_from_win_percents(before_wp, after_wp):
    """Lichess-style per-move accuracy from mover win% before → after."""
    if after_wp >= before_wp:
        return 100.0
    win_diff = before_wp - after_wp
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * win_diff) - 3.166924740191411
    return max(0.0, min(100.0, raw))


def classify(cpl, is_best, before_wp=None, after_wp=None):
    """Classify a move. Prefer win%-delta when provided (matches client ReviewMath)."""
    if before_wp is not None and after_wp is not None:
        drop = before_wp - after_wp
        if is_best or drop <= 0.5:
            return "best"
        if drop <= 2:
            return "excellent"
        if drop <= 5:
            return "good"
        if drop <= 10:
            return "inaccuracy"
        if drop <= 20:
            return "mistake"
        return "blunder"
    if is_best or cpl <= 5:
        return "best"
    if cpl <= 20:
        return "excellent"
    if cpl <= 50:
        return "good"
    if cpl <= 100:
        return "inaccuracy"
    if cpl <= 200:
        return "mistake"
    return "blunder"


def accuracy(cpls):
    """Legacy CPL accuracy (fallback). Prefer accuracy_from_move_accs when available."""
    if not cpls:
        return 100.0
    avg = sum(cpls) / len(cpls)
    acc = 100.0 * math.exp(-avg / 400.0)
    return round(max(0.0, min(100.0, acc)), 1)


def accuracy_from_move_accs(accs):
    if not accs:
        return 100.0
    return round(max(0.0, min(100.0, sum(accs) / len(accs))), 1)


def eval_str(score_pov_white):
    """Human-readable eval string from White's PovScore."""
    if score_pov_white.is_mate():
        m = score_pov_white.mate()
        return f"M{m}" if m > 0 else f"-M{abs(m)}"
    cp = score_pov_white.score()
    return f"{cp / 100:+.1f}" if cp is not None else "0.0"


# ──────────────────────────────────────────────
# Background analysis worker
# ──────────────────────────────────────────────

def run_analysis(task_id, pgn_text, username, time_per_move, cache_key=None, phone=None, game_id=None):
    task = tasks[task_id]
    try:
        sf_path = find_stockfish()
        if not sf_path:
            task.update(status="error", error="Stockfish not found. Install: brew install stockfish")
            return

        game = chess.pgn.read_game(io.StringIO(pgn_text))
        if not game:
            task.update(status="error", error="Invalid PGN format.")
            return

        h = game.headers
        white_player = h.get("White", "White")
        black_player = h.get("Black", "Black")
        opening = h.get("Opening", h.get("ECO", "Unknown Opening"))

        total = sum(1 for _ in game.mainline_moves())
        task["total"] = total

        moves_data = []
        white_cpls, black_cpls = [], []
        board = game.board()
        node = game
        idx = 0

        with chess.engine.SimpleEngine.popen_uci(sf_path) as engine:
            engine.configure({"Threads": 2, "Hash": 128})
            limit = chess.engine.Limit(time=time_per_move)

            # Analyse starting position
            info = engine.analyse(board, limit, multipv=1)
            white_accs, black_accs = [], []

            while node.variations:
                next_node = node.variation(0)
                move = next_node.move
                white_to_move = board.turn == chess.WHITE

                # Parse remaining clock time from comments
                comment = next_node.comment
                clk_match = re.search(r'\[%clk\s+([0-9:]+(?:\.[0-9]+)?)\]', comment)
                clk = clk_match.group(1) if clk_match else None

                # ── BEFORE the move ──────────────────────────
                # Stockfish occasionally returns no principal variation (e.g. near mate);
                # falling back to the played move must NOT be treated as a verified match —
                # otherwise a real blunder can get silently classified as "Best".
                pv_moves = info[0].get("pv")
                has_pv = bool(pv_moves)
                best_move = pv_moves[0] if has_pv else move
                best_san = board.san(best_move)
                score_before_rel = get_cp(info[0]["score"].relative)
                score_before_white = get_cp(info[0]["score"].white())
                before_wp = win_prob(score_before_white) if white_to_move else 100.0 - win_prob(score_before_white)

                # ── Make the move ────────────────────────────
                san = board.san(move)
                board.push(move)

                # ── AFTER the move ───────────────────────────
                info = engine.analyse(board, limit, multipv=1)
                score_after_rel = get_cp(info[0]["score"].relative)
                score_white_pov = info[0]["score"].white()
                eval_white_cp = get_cp(score_white_pov)
                after_wp = win_prob(eval_white_cp) if white_to_move else 100.0 - win_prob(eval_white_cp)

                # CPL (from the mover's perspective)
                eval_after_mover = -score_after_rel   # negate: opponent now to move
                cpl = max(0, score_before_rel - eval_after_mover)
                cpl = min(cpl, 1000)

                is_best = has_pv and move == best_move
                cls = classify(cpl, is_best, before_wp=before_wp, after_wp=after_wp)
                wp = win_prob(eval_white_cp)
                move_acc = _move_accuracy_from_win_percents(before_wp, after_wp)

                if white_to_move:
                    white_cpls.append(min(cpl, 300))
                    white_accs.append(move_acc)
                else:
                    black_cpls.append(min(cpl, 300))
                    black_accs.append(move_acc)

                idx += 1
                task["progress"] = int(idx / total * 100)

                moves_data.append({
                    "idx":           idx,
                    "move_num":      (idx + 1) // 2,
                    "san":           san,
                    "uci":           move.uci(),
                    "color":         "white" if white_to_move else "black",
                    "fen":           board.fen(),
                    "eval_cp":       eval_white_cp,
                    "eval_str":      eval_str(score_white_pov),
                    "cpl":           round(cpl),
                    "cls":           cls,
                    "win_prob":      wp,
                    "move_accuracy": round(move_acc, 1),
                    "is_best":       is_best,
                    "best_uci":      best_move.uci() if (has_pv and not is_best) else None,
                    "best_san":      best_san if (has_pv and not is_best) else None,
                    "clk":           clk,
                    "variations":    [],
                })
                node = next_node

        def counts(color):
            c = {k: 0 for k in [
                "brilliant", "great", "best", "excellent", "good",
                "inaccuracy", "mistake", "miss", "blunder",
            ]}
            for m in moves_data:
                if m["color"] == color and m["cls"] in c:
                    c[m["cls"]] += 1
            return c

        task["result"] = {
            "white_player":   white_player,
            "black_player":   black_player,
            "opening":        opening,
            "white_accuracy": accuracy_from_move_accs(white_accs),
            "black_accuracy": accuracy_from_move_accs(black_accs),
            "white_counts":   counts("white"),
            "black_counts":   counts("black"),
            "moves":          moves_data,
            "start_fen":      game.board().fen(),
            "result":         game.headers.get("Result", "*"),
        }
        
        # Save to local JSON cache database
        if cache_key:
            with cache_lock:
                analysis_cache[cache_key] = task["result"]
            save_cache()

        # Save to SQLite Database if phone is provided and it's a new game (no game_id)
        if phone and not game_id:
            with app.app_context():
                try:
                    user_clean = "".join(filter(str.isdigit, phone))
                    user = db.session.get(User, user_clean)
                    if user:
                        db_game = Game(
                            id=str(uuid.uuid4()),
                            user_phone=user_clean,
                            white_player=white_player,
                            black_player=black_player,
                            pgn=pgn_text,
                            white_accuracy=accuracy_from_move_accs(white_accs),
                            black_accuracy=accuracy_from_move_accs(black_accs),
                            opening=opening,
                            result=game.headers.get("Result", "*")
                        )
                        db.session.add(db_game)
                        db.session.commit()
                except Exception as db_exc:
                    print(f"Error saving analyzed game to DB: {db_exc}")

        task["status"] = "done"
        task["progress"] = 100

    except Exception:
        app.logger.exception("Game analysis failed")
        task.update(status="error", error="Analysis failed. Please try again.")


# ──────────────────────────────────────────────
# Routes
# ──────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/signup")
def signup():
    # No separate signup flow exists — the phone-auth overlay on the homepage already
    # creates the account on submit, so this just points the post-game SMS link somewhere real.
    return send_from_directory(app.static_folder, "index.html")


@app.route("/robots.txt")
def robots_txt():
    return send_from_directory(app.static_folder, "robots.txt")


@app.route("/sitemap.xml")
def sitemap_xml():
    return send_from_directory(app.static_folder, "sitemap.xml")


@app.route("/faq")
@app.route("/accessibility")
@app.route("/guides/blindfold-chess")
@app.route("/guides/voice-commands")
def content_pages():
    path_map = {
        "/faq": "faq.html",
        "/accessibility": "accessibility.html",
        "/guides/blindfold-chess": "blindfold-chess.html",
        "/guides/voice-commands": "voice-commands.html"
    }
    filename = path_map.get(request.path)
    if filename:
        return send_from_directory(os.path.join(app.static_folder, "pages"), filename)
    return jsonify({"error": "Page not found"}), 404


@app.route("/api/game/<game_id>")
def get_game_by_id(game_id):
    """Fetch a single game by id — backs the shareable '?game=' review link sent post-game."""
    g = db.session.get(Game, game_id)
    if not g:
        return jsonify({"error": "Game not found"}), 404
    return jsonify({
        "id": g.id,
        "white_player": g.white_player,
        "black_player": g.black_player,
        "pgn": g.pgn,
        "result": g.result,
        "opening": g.opening,
        "white_accuracy": g.white_accuracy,
        "black_accuracy": g.black_accuracy,
        "created_at": g.created_at.isoformat(),
    })


@app.route("/api/check")
def check():
    path = find_stockfish()
    return jsonify({"ok": path is not None, "path": path})


@app.route("/api/config")
def get_config():
    return jsonify({
        "phone_number": TWILIO_PHONE_NUMBER
    })


LIVE_FEED_LIMIT = 12


def _public_player_name(name):
    """Anonymize human players in the public feed. Bot names ("Thara (1240)")
    stay; anything else — "You", "Player 1234" (trailing phone digits) — must
    never leak to unauthenticated viewers."""
    if name and name.startswith("Thara"):
        return name
    return "Anonymous"


@app.route("/api/stats/public")
def get_public_stats():
    """Aggregate-only social proof for the homepage — no per-user or per-game data."""
    try:
        voice_games = db.session.execute(
            db.select(func.count(Game.id)).filter(Game.source.in_(["voice_bot", "voice_pvp"]))
        ).scalar() or 0
        calls = db.session.execute(db.select(func.count(CallLog.id)).where(PHONE_CALLS)).scalar() or 0
        return jsonify({"voice_games_total": voice_games, "calls_total": calls})
    except Exception:
        return _server_error()


@app.route("/api/games/live")
def get_live_games():
    try:
        stmt = (
            db.select(Game)
            .where(Game.result == '*')
            .order_by(Game.last_activity_at.desc())
            .limit(LIVE_FEED_LIMIT)
        )
        games = db.session.execute(stmt).scalars().all()
        live_games = []
        for g in games:
            live_games.append({
                "id": g.id,
                "white_player": _public_player_name(g.white_player),
                "black_player": _public_player_name(g.black_player),
                "source": g.source,
                "created_at": g.created_at.isoformat() if g.created_at else None,
                "last_activity_at": g.last_activity_at.isoformat() if g.last_activity_at else None,
            })
        return jsonify({"games": live_games})
    except Exception:
        return _server_error()




@app.route("/api/games/<username>")
def get_games(username):
    try:
        count = min(max(int(request.args.get("count", 20)), 5), 100)
        hdrs = {"User-Agent": "LocalChessAnalyzer/1.0 (personal use)"}

        resp = requests.get(
            f"https://api.chess.com/pub/player/{username.lower()}/games/archives",
            headers=hdrs, timeout=10
        )
        if resp.status_code == 404:
            return jsonify({"error": f'User "{username}" not found on Chess.com'}), 404
        resp.raise_for_status()

        archives = resp.json().get("archives", [])
        if not archives:
            return jsonify({"error": "No games found for this user"}), 404

        # Fetch enough months to cover requested count
        months_needed = min(max(math.ceil(count / 12), 2), len(archives))
        all_games = []
        for url in archives[-months_needed:]:
            r = requests.get(url, headers=hdrs, timeout=10)
            if r.ok:
                all_games.extend(r.json().get("games", []))

        result_map = {
            "win": "Win", "checkmated": "Loss", "resigned": "Loss",
            "timeout": "Loss", "abandoned": "Loss",
            "agreed": "Draw", "repetition": "Draw", "stalemate": "Draw",
            "insufficient": "Draw", "timevsinsufficient": "Draw", "50move": "Draw",
        }

        formatted = []
        for g in reversed(all_games[-count:]):
            white = g.get("white", {})
            black = g.get("black", {})
            is_white = white.get("username", "").lower() == username.lower()
            player = white if is_white else black
            opponent = black if is_white else white
            result = result_map.get(player.get("result", ""), "?")

            end_ts = g.get("end_time", 0)
            date = datetime.fromtimestamp(end_ts).strftime("%b %d") if end_ts else ""

            pgn_text = g.get("pgn", "")
            opening = "Unknown Opening"
            for line in pgn_text.splitlines():
                if "[ECOUrl" in line and '"' in line:
                    opening = line.split('"')[1].split("/")[-1].replace("-", " ").title()[:55]
                    break
                if "[Opening" in line and '"' in line:
                    opening = line.split('"')[1][:55]
                    break

            formatted.append({
                "white":          white.get("username", ""),
                "black":          black.get("username", ""),
                "white_rating":   white.get("rating", "?"),
                "black_rating":   black.get("rating", "?"),
                "opponent":       opponent.get("username", "?"),
                "opponent_rating": opponent.get("rating", "?"),
                "player_color":   "White" if is_white else "Black",
                "result":         result,
                "date":           date,
                "opening":        opening,
                "time_class":     g.get("time_class", "rapid"),
                "time_control":   g.get("time_control", ""),
                "pgn":            pgn_text,
                "url":            g.get("url", ""),
            })

        return jsonify({"games": formatted, "username": username, "count": len(formatted)})

    except Exception:
        return _server_error()


@app.route("/api/analyze", methods=["POST"])
def analyze():
    data = request.json or {}
    pgn_text = data.get("pgn", "")
    username = data.get("username", "")
    mode = data.get("mode", "normal")   # "quick" | "normal" | "deep"
    url = data.get("url", "")
    phone = data.get("phone", "")
    token = data.get("token", "")
    game_id = data.get("game_id", None)

    if not pgn_text:
        return jsonify({"error": "No PGN provided"}), 400

    # Clean phone — only attribute/save this analysis to an account if the caller
    # actually proved ownership of it via a valid session token. Otherwise treat
    # the request as anonymous rather than letting anyone write into someone else's history.
    phone_clean = canonical(phone) or None
    if phone_clean and get_phone_for_token(token) != phone_clean:
        phone_clean = None

    # Check local JSON cache first
    cache_key = f"{url}_{mode}" if url else None
    cached_result = None
    if cache_key:
        with cache_lock:
            if cache_key in analysis_cache:
                cached_result = analysis_cache[cache_key]

    if cached_result:
        task_id = str(uuid.uuid4())
        # Return a task that is already marked as done
        tasks[task_id] = {
            "status": "done",
            "progress": 100,
            "total": 0,
            "result": cached_result,
            "error": None
        }

        # Save to DB if phone exists and it is a new game (not loaded from history)
        if phone_clean and not game_id:
            with app.app_context():
                try:
                    user = db.session.get(User, phone_clean)
                    if user:
                        db_game = Game(
                            id=str(uuid.uuid4()),
                            user_phone=phone_clean,
                            white_player=cached_result.get("white_player", "White"),
                            black_player=cached_result.get("black_player", "Black"),
                            pgn=pgn_text,
                            white_accuracy=cached_result.get("white_accuracy", 0.0),
                            black_accuracy=cached_result.get("black_accuracy", 0.0),
                            opening=cached_result.get("opening", "Unknown Opening"),
                            result=cached_result.get("result", "*")
                        )
                        db.session.add(db_game)
                        db.session.commit()
                except Exception as db_exc:
                    print(f"Error saving cached game to DB: {db_exc}")

        return jsonify({"task_id": task_id})

    time_map = {"quick": 0.05, "normal": 0.15, "deep": 0.4}
    tpm = time_map.get(mode, 0.15)

    task_id = str(uuid.uuid4())
    tasks[task_id] = {"status": "running", "progress": 0, "total": 0, "result": None, "error": None}

    threading.Thread(
        target=run_analysis,
        args=(task_id, pgn_text, username, tpm, cache_key, phone_clean, game_id),
        daemon=True
    ).start()
    return jsonify({"task_id": task_id})


@app.route("/api/status/<task_id>")
def status(task_id):
    task = tasks.get(task_id)
    if not task:
        return jsonify({"error": "Task not found"}), 404

    resp = {"status": task["status"], "progress": task["progress"], "total": task["total"]}
    if task["status"] == "done":
        resp["result"] = task["result"]
    elif task["status"] == "error":
        resp["error"] = task["error"]
    # Deliberately not popped from `tasks` here — a second concurrent poller (another tab,
    # or a client retry after a network blip) would otherwise get a spurious 404 instead of
    # the already-computed result. This is a local single-user tool, so the in-memory dict
    # growing until the next restart is an acceptable tradeoff for that correctness fix.

    return jsonify(resp)


@app.route("/api/live_eval", methods=["POST"])
def live_eval():
    try:
        data = request.json or {}
        fen = data.get("fen")
        if not fen:
            return jsonify({"error": "No FEN provided"}), 400

        # Auto-locate stockfish path
        sf_path = find_stockfish()
        if not sf_path:
            return jsonify({"error": "Stockfish not found"}), 404

        board = chess.Board(fen)
        
        # Start a quick local engine instance
        with chess.engine.SimpleEngine.popen_uci(sf_path) as local_engine:
            result = local_engine.analyse(
                board,
                chess.engine.Limit(depth=12, time=0.15),
                multipv=3
            )
            
        lines = []
        for info in result:
            pv = info.get("pv", [])
            if not pv:
                continue
            best_move = pv[0]
            san = board.san(best_move)
            score = info.get("score")
            
            # POV score relative to side to move
            score_pov = score.relative
            if score_pov.is_mate():
                score_str = f"#M{abs(score_pov.mate())}"
                cp = 10000 if score_pov.mate() > 0 else -10000
            else:
                cp = score_pov.score()
                score_val = (cp / 100.0) if cp is not None else 0.0
                score_str = f"+{score_val:.2f}" if score_val > 0 else f"{score_val:.2f}"

            lines.append({
                "uci": best_move.uci(),
                "san": san,
                "score": score_str,
                "cp": cp or 0
            })
            
        return jsonify({"lines": lines})

    except Exception:
        return _server_error()


# ── Account Authentication & Database Operations ──

SIGN_IN_DAYS = 30
pending_otps = {}    # phone_clean -> {"code": otp_code, "created_at": timestamp, "attempts": int}
otp_rate_limits = {} # phone_clean -> last_request_timestamp

def _prune_expired_sessions_and_otps():
    """Forget expired codes and sign-ins."""
    now = time.time()
    # Prune expired OTPs (older than 5 mins)
    expired_otps = [phone for phone, data in list(pending_otps.items()) if now - data["created_at"] > 300]
    for phone in expired_otps:
        pending_otps.pop(phone, None)
        
    db.session.execute(db.delete(AuthSession).where(AuthSession.expires_at <= _utc_now()))
    db.session.commit()


def _utc_now():
    return datetime.fromtimestamp(time.time(), timezone.utc).replace(tzinfo=None)


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def get_phone_for_token(token):
    """The phone number of a sign-in that is valid and not expired, else None."""
    if not token or not isinstance(token, str):
        return None
    sign_in = db.session.get(AuthSession, _token_hash(token))
    return sign_in.phone_number if sign_in and sign_in.expires_at > _utc_now() else None


def token_required(view_func):
    """Authenticate requests via Bearer token in the Authorization header or token query/JSON param."""
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        token = None
        if auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
        else:
            token = request.args.get("token") or (request.json.get("token") if (request.is_json and request.json) else None)
        
        phone_clean = get_phone_for_token(token)
        if not phone_clean:
            return jsonify({"error": "Unauthorized session token"}), 401
            
        request.phone_clean, request.session_token = phone_clean, token
        return view_func(*args, **kwargs)
    return wrapper


def _mock_auth_allowed():
    """Whether local mock sign-in is on: the code goes to the console and "123456" is accepted.

    That lets anyone sign in as any phone number, so it needs an explicit
    ALLOW_MOCK_AUTH=true and never applies on a production server or when Twilio
    can send real codes. A missing Twilio setting alone must not turn it on.
    """
    if all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER]):
        return False
    if "production" in (os.environ.get("ENV"), os.environ.get("FLASK_ENV")):
        return False
    return os.environ.get("ALLOW_MOCK_AUTH", "").strip().lower() == "true"


@app.route("/api/auth", methods=["POST"])
def auth_phone():
    try:
        _prune_expired_sessions_and_otps()
        data = request.json or {}
        phone = data.get("phone", "")
        if not phone:
            return jsonify({"error": "Phone number is required"}), 400

        phone_clean = canonical_nanp(phone)
        if not phone_clean:
            return jsonify({"error": NANP_ONLY_MSG}), 400

        # Rate limiting: limit request frequency to once every 60 seconds
        now = time.time()
        last_req = otp_rate_limits.get(phone_clean, 0)
        if now - last_req < 60:
            return jsonify({"error": "Please wait 60 seconds before requesting another code."}), 429

        # Generate a random 6-digit OTP code using cryptographically secure secrets module
        otp_code = str(secrets.SystemRandom().randint(100000, 999999))
        pending_otps[phone_clean] = {
            "code": otp_code,
            "created_at": now,
            "attempts": 0
        }
        otp_rate_limits[phone_clean] = now

        # Check if Twilio settings are configured
        is_mock = not all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER])
        allow_mock = _mock_auth_allowed()

        if is_mock:
            if allow_mock:
                print(f"\n[MOCK OTP] 🔑 Verification code for {phone_clean} is: {otp_code}\n")
            else:
                print("\n[BLOCKED] 🚨 Twilio is not fully configured, so no code can be sent. "
                      "For local development set ALLOW_MOCK_AUTH=true in server/.env.\n")
                return jsonify({"error": "SMS gateway credentials missing."}), 500
        else:
            # Send real SMS verification code via Twilio API
            to_e164 = f"+{phone_clean}"
            body = f"♟ ChessNow verification code: {otp_code}"
            try:
                resp = requests.post(
                    f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Messages.json",
                    auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN),
                    data={"From": TWILIO_PHONE_NUMBER, "To": to_e164, "Body": body},
                    timeout=10,
                )
                if resp.status_code != 201:
                    print(f"⚠️  Twilio OTP SMS send failed: {resp.text[:200]}")
            except Exception as se:
                print(f"⚠️  Twilio OTP SMS exception: {se}")

        return jsonify({"status": "otp_sent", "phone": phone_clean, "mock": is_mock and allow_mock})
    except Exception:
        return _server_error()


@app.route("/api/auth/verify", methods=["POST"])
def auth_verify():
    try:
        _prune_expired_sessions_and_otps()
        data = request.json or {}
        phone = data.get("phone", "")
        code = data.get("code", "").strip()
        if not phone or not code:
            return jsonify({"error": "Both phone and verification code are required"}), 400

        phone_clean = canonical_nanp(phone)
        if not phone_clean:
            return jsonify({"error": NANP_ONLY_MSG}), 400
        otp_data = pending_otps.get(phone_clean)

        if not otp_data:
            return jsonify({"error": "Invalid or expired verification code"}), 400

        # Enforce expiration limit (5 minutes = 300 seconds)
        if time.time() - otp_data["created_at"] > 300:
            pending_otps.pop(phone_clean, None)
            return jsonify({"error": "Invalid or expired verification code"}), 400

        # Enforce rate limit (max 3 verification attempts)
        otp_data["attempts"] += 1

        expected_code = otp_data["code"]
        is_valid = (expected_code == code) or (_mock_auth_allowed() and code == "123456")

        if not is_valid:
            # Let user try again up to the limit
            if otp_data["attempts"] >= 3:
                pending_otps.pop(phone_clean, None)
                return jsonify({"error": "Too many failed attempts. Please request a new code."}), 429
            attempts_left = 3 - otp_data["attempts"]
            return jsonify({
                "error": f"Invalid or expired verification code. {attempts_left} attempts remaining."
            }), 400

        # Success - clean up OTP and register session token
        pending_otps.pop(phone_clean, None)

        token = "token_" + str(uuid.uuid4())
        db.session.add(AuthSession(token_hash=_token_hash(token), phone_number=phone_clean,
                                   expires_at=_utc_now() + timedelta(days=SIGN_IN_DAYS)))

        # Ensure user exists in DB
        user = db.session.get(User, phone_clean)
        if not user:
            user = User(phone_number=phone_clean)
            db.session.add(user)
        db.session.commit()

        return jsonify({"status": "success", "phone": phone_clean, "token": token})
    except Exception:
        return _server_error()


@app.route("/api/auth/signout", methods=["POST"])
@token_required
def auth_sign_out():
    """End this sign-in; other devices stay signed in."""
    db.session.execute(db.delete(AuthSession).where(AuthSession.token_hash == _token_hash(request.session_token)))
    db.session.commit()
    return jsonify({"status": "signed_out"})


@app.route("/api/games", methods=["GET"])
@token_required
def get_user_games():
    try:
        phone = request.args.get("phone", "")
        if not phone:
            return jsonify({"error": "Phone number is required"}), 400

        phone_clean = canonical(phone)
        if phone_clean != request.phone_clean:
            return jsonify({"error": "Access denied to other user's game records"}), 403

        user_games = db.session.execute(
            select(Game).filter(
                or_(Game.user_phone == phone_clean, Game.black_phone == phone_clean),
                Game.source.in_(["voice_bot", "voice_pvp"])
            ).order_by(Game.created_at.desc())
        ).scalars().all()
        
        games_list = []
        for g in user_games:
            # Names are stored as the challenger sees them, so swap them for the friend.
            invited = g.source == "voice_pvp" and g.black_phone == phone_clean
            games_list.append({
                "id": g.id,
                "white_player": _friend_name(g, phone_clean) if invited else g.white_player,
                "black_player": "You" if invited else g.black_player,
                "white_accuracy": g.white_accuracy,
                "black_accuracy": g.black_accuracy,
                "opening": g.opening,
                "result": g.result,
                "pgn": g.pgn,
                "created_at": g.created_at.isoformat()
            })
        return jsonify({"games": games_list})
    except Exception:
        return _server_error()


# ── Live Voice Game Helpers ──

def _calculate_elo_change(player_elo, opponent_elo, score, k_factor=32):
    """Calculate the rating change using the standard Chess Elo formula."""
    expected = 1.0 / (1.0 + 10.0 ** ((opponent_elo - player_elo) / 400.0))
    new_elo = player_elo + k_factor * (score - expected)
    new_elo_rounded = int(round(new_elo))
    diff = new_elo_rounded - player_elo
    return new_elo_rounded, diff


def _apply_ratings(game, result):
    """Set the new ratings of every human in the game; the caller commits.
    Returns {phone: (old rating, new rating)}."""
    white_score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}[result]
    if game.source == "voice_pvp":
        sides = [(game.white_phone, white_score, game.black_phone), (game.black_phone, 1.0 - white_score, game.white_phone)]
    elif _is_guest(game.user_phone):
        return {}
    else:
        phone = game.user_phone
        sides = [(phone, white_score if _caller_color(game, phone) == "white" else 1.0 - white_score, None)]

    def rating(phone):
        user = db.session.get(User, phone) if phone else None
        return (user.elo if user else None) or 1000

    changes = {}
    for phone, score, opponent in sides:
        old = rating(phone)
        against = rating(opponent) if opponent else (game.bot_elo or 1000)
        changes[phone] = (old, _calculate_elo_change(old, against, score)[0])
    for phone, (_, new) in changes.items():
        user = db.session.get(User, phone)
        if user:
            user.elo = new
    return changes


def _milestone_msg(old_elo, new_elo):
    """Celebrate crossing a rating century upward — the cheapest retention feature
    in the codebase: the data always existed, it was just never spoken."""
    if new_elo > old_elo and (new_elo // 100) > (old_elo // 100):
        return f" Congratulations — you've crossed {(new_elo // 100) * 100}!"
    return ""


def _san_to_speech(san):
    """Convert chess standard algebraic notation (SAN) to natural speech text."""
    if not san:
        return ""
    if san in ("O-O", "o-o"):
        return "Castles kingside"
    if san in ("O-O-O", "o-o-o"):
        return "Castles queenside"
    
    piece_map = {
        'N': 'Knight ',
        'B': 'Bishop ',
        'R': 'Rook ',
        'Q': 'Queen ',
        'K': 'King '
    }
    
    res = []
    chars = list(san)
    i = 0
    while i < len(chars):
        c = chars[i]
        if c in piece_map:
            res.append(piece_map[c])
        elif c == 'x':
            res.append(' takes ')
        elif c == '+':
            res.append(', check')
        elif c == '#':
            res.append(', checkmate')
        elif c == '=':
            res.append(' promoting to ')
        elif c.isalpha() and c.islower():
            res.append(f"{c} ")
        else:
            res.append(c)
        i += 1
    
    return "".join(res).strip().replace("  ", " ")


def _pieces_to_speech(board, color):
    """List all pieces of a specific color, ordered K/Q/R/B/N/pawns."""
    piece_names = [
        (chess.KING, "King", "Kings"),
        (chess.QUEEN, "Queen", "Queens"),
        (chess.ROOK, "Rook", "Rooks"),
        (chess.BISHOP, "Bishop", "Bishops"),
        (chess.KNIGHT, "Knight", "Knights"),
        (chess.PAWN, "pawn", "pawns"),
    ]
    parts = []
    for piece_type, singular, plural in piece_names:
        squares = sorted(list(board.pieces(piece_type, color)))
        if not squares:
            continue
        sq_names = [chess.square_name(sq) for sq in squares]
        if len(sq_names) == 1:
            parts.append(f"{singular} on {sq_names[0]}")
        elif len(sq_names) == 2:
            parts.append(f"{plural} on {sq_names[0]} and {sq_names[1]}")
        else:
            parts.append(f"{plural} on {', '.join(sq_names[:-1])}, and {sq_names[-1]}")
    return ", ".join(parts) if parts else "No pieces"


def _square_query_to_speech(board, square):
    """Retrieve color and type of the piece on a given square (e.g. 'e4: white pawn')."""
    try:
        sq_idx = chess.parse_square(square.lower().strip())
    except ValueError:
        return f"{square} is not a valid square"
    piece = board.piece_at(sq_idx)
    if not piece:
        return f"{square} is empty"
    color_str = "white" if piece.color == chess.WHITE else "black"
    piece_names = {
        chess.PAWN: "pawn",
        chess.KNIGHT: "knight",
        chess.BISHOP: "bishop",
        chess.ROOK: "rook",
        chess.QUEEN: "queen",
        chess.KING: "king"
    }
    name = piece_names.get(piece.piece_type, "piece")
    return f"{square}: {color_str} {name}"


def _game_status_to_speech(board, caller_color):
    """Summarize whose turn it is, move number, material count difference, and check status."""
    turn_str = "White to move" if board.turn == chess.WHITE else "Black to move"
    move_num = board.fullmove_number
    move_str = f"move {move_num}"
    
    check_str = ""
    if board.is_check():
        check_str = ", in check"
        
    values = {
        chess.PAWN: 1,
        chess.KNIGHT: 3,
        chess.BISHOP: 3,
        chess.ROOK: 5,
        chess.QUEEN: 9,
    }
    w_mat = sum(len(board.pieces(pt, chess.WHITE)) * val for pt, val in values.items())
    b_mat = sum(len(board.pieces(pt, chess.BLACK)) * val for pt, val in values.items())
    
    if caller_color == "white":
        diff = w_mat - b_mat
    else:
        diff = b_mat - w_mat
        
    if diff > 0:
        mat_str = f"up {diff} in material"
    elif diff < 0:
        mat_str = f"down {abs(diff)} in material"
    else:
        mat_str = "even material"
        
    return f"{turn_str}, {move_str}, {mat_str}{check_str}"


def _last_move_to_speech(board):
    """Return the last played move formatted for speech."""
    if not board.move_stack:
        return "No moves have been played yet."
    temp = board.copy()
    move = temp.pop()
    san = temp.san(move)
    return _san_to_speech(san)


def make_twiml_response(xml_content):
    # Standardize on a smooth, premium female neural voice for Twilio calls
    xml_content = xml_content.replace("<Say>", '<Say voice="Polly.Joanna-Neural">')
    response = app.response_class(
        response=f'<?xml version="1.0" encoding="UTF-8"?><Response>{xml_content}</Response>',
        status=200,
        mimetype='application/xml'
    )
    return response


def _twilio_request_is_valid():
    """Verify the X-Twilio-Signature header against the request Twilio actually sent.

    Without TWILIO_AUTH_TOKEN nothing can be verified, so every request is refused
    unless local development has opted out (see _unsigned_twilio_allowed).
    """
    if app.config.get("TESTING") or _unsigned_twilio_allowed():
        return True
    if not TWILIO_AUTH_TOKEN:
        return False

    validator = RequestValidator(TWILIO_AUTH_TOKEN)
    signature = request.headers.get("X-Twilio-Signature", "")
    if os.environ.get("BASE_URL"):
        url = BASE_URL.rstrip("/") + request.full_path.rstrip("?")
    else:
        proto = request.headers.get("X-Forwarded-Proto", "https")
        url = f"{proto}://{request.host}{request.full_path.rstrip('?')}"
    params = request.form.to_dict() if request.method == "POST" else {}
    return validator.validate(url, params, signature)


def twilio_webhook(view_func):
    """Reject any request to a Twilio-only webhook route that lacks a valid Twilio signature."""
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not _twilio_request_is_valid():
            print(f"⚠️  Rejected request to {request.path} — invalid or missing Twilio signature")
            return make_twiml_response("<Reject/>"), 403
        return view_func(*args, **kwargs)
    return wrapper


def voice_caller(view_func):
    """Let in Twilio, or someone signed in on the website, and settle who is calling.

    Sets request.caller_phone and request.call_sid. Views must use those and never the
    form's From or CallSid: a web page can put any number there.
    """
    @wraps(view_func)
    def logged(*args, **kwargs):
        started, request.turn_result = time.monotonic(), "other"
        try:
            return view_func(*args, **kwargs)
        except Exception:
            app.logger.exception("Voice request %r failed", request.path)
            request.turn_result = "error"
            return _apologise()
        finally:
            _log_turn(started)

    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if hasattr(request, "caller_phone"):  # one voice view calling another
            return view_func(*args, **kwargs)
        header = request.headers.get("Authorization", "")
        request.is_web_call = header.startswith("Bearer ")
        if request.is_web_call:
            phone_clean = get_phone_for_token(header[len("Bearer "):].strip())
            if not phone_clean:
                return jsonify({"error": "Please sign in again."}), 401
            request.caller_phone, request.call_sid = phone_clean, _web_call_id(phone_clean)
            response = app.make_response(logged(*args, **kwargs))
            response.headers["X-Call-Id"] = request.call_sid
            response.headers["Access-Control-Expose-Headers"] = "X-Call-Id"
            return response
        request.call_sid = request.values.get("CallSid", "")
        request.caller_phone = _caller_key(request.values.get("From", ""), request.call_sid)
        return twilio_webhook(logged)(*args, **kwargs)
    return wrapper


def _apologise():
    """The reply when the server fails. An error page would make Twilio drop the call."""
    failures = request.args.get("failed", 0, type=int) + 1
    if failures >= 3:
        return make_twiml_response("<Say>Sorry, something is wrong on my side. "
                                   "Please call back a little later. Goodbye.</Say><Hangup/>")
    back = "/api/voice/practice" if request.path.startswith("/api/voice/practice") else "/api/voice"
    return make_twiml_response("<Say>Sorry, something went wrong on my side. Let me check the board.</Say>"
                               f"<Redirect>{back}?failed={failures}</Redirect>")


def _caller_key(from_number, call_sid):
    """The player a phone call belongs to. A hidden number gets a guest for this call only,
    otherwise all hidden callers would share one player and one game."""
    if is_hidden(from_number):
        return "guest_" + hashlib.sha256(call_sid.encode()).hexdigest()[:20]
    return canonical(from_number)


def _is_guest(phone_clean):
    return phone_clean.startswith("guest_")


def _web_call_id(phone_clean):
    """The web call this request belongs to: the number we gave the page, if it is theirs."""
    sent = request.values.get("CallId", "")
    if sent and db.session.execute(select(CallLog.id).filter_by(
            call_sid=sent, phone_number=phone_clean, call_type="web")).first():
        return sent
    return f"web_{uuid.uuid4()}"


# ── Media-stream connection tokens ──
# The <Stream> URL we hand Twilio in TwiML is fetched directly over a WebSocket, which
# Twilio does not sign the way it signs regular webhooks. Without this, anyone who
# connects to /api/voice/stream can claim an arbitrary callSid in the "start" event and
# have the server act on it (see redirect_twilio_call). A random per-process secret is
# fine here — the token only needs to survive from TwiML generation to the WS connect,
# both of which happen within the same running process during a single phone call.
_STREAM_TOKEN_SECRET = os.urandom(32)
_STREAM_TOKEN_TTL_SECONDS = 600


def _make_stream_token(call_sid):
    expiry = int(time.time()) + _STREAM_TOKEN_TTL_SECONDS
    msg = f"{call_sid}:{expiry}".encode()
    sig = hmac.new(_STREAM_TOKEN_SECRET, msg, hashlib.sha256).hexdigest()
    return f"{expiry}.{sig}"


def _verify_stream_token(call_sid, token):
    if not call_sid or not token or "." not in token:
        return False
    expiry_str, _, sig = token.partition(".")
    try:
        expiry = int(expiry_str)
    except ValueError:
        return False
    if time.time() > expiry:
        return False
    msg = f"{call_sid}:{expiry}".encode()
    expected = hmac.new(_STREAM_TOKEN_SECRET, msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)


def send_challenge_invite_sms(opponent_phone: str, challenger_phone: str):
    """One-time SMS telling the challenged friend how to play (the referral loop).

    TCPA discipline: exactly one message per challenge, includes STOP opt-out,
    suppressed for opted-out numbers, and a Twilio 21610 (recipient blocked us)
    response durably sets sms_opt_out. Runs in a background thread.
    """
    if not all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER]):
        print("⚠️  Challenge invite SMS skipped — Twilio credentials incomplete.")
        return

    opponent = db.session.get(User, opponent_phone)
    if opponent and opponent.sms_opt_out:
        print("ℹ️  Challenge invite SMS suppressed: the player opted out.")
        return

    # Stored keys already include the country code.
    to_e164 = f"+{opponent_phone}"
    challenger_display = f"+{challenger_phone}"

    body = (
        f"♟ ChessNow: your friend at {challenger_display} challenged you to voice chess! "
        f"Call {TWILIO_PHONE_NUMBER} from this phone to play — no app or account needed. "
        f"Reply STOP to opt out."
    )

    def _send():
        try:
            resp = requests.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Messages.json",
                auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN),
                data={"From": TWILIO_PHONE_NUMBER, "To": to_e164, "Body": body},
                timeout=10,
            )
            if resp.status_code == 201:
                print(f"✅  Challenge invite SMS sent to {to_e164}")
            else:
                print(f"⚠️  Twilio invite SMS error {resp.status_code}: {resp.text[:200]}")
                if '"code": 21610' in resp.text or "'code': 21610" in resp.text:
                    with app.app_context():
                        opp = db.session.get(User, opponent_phone)
                        if opp:
                            opp.sms_opt_out = True
                            db.session.commit()
        except Exception as exc:
            print(f"⚠️  Challenge invite SMS exception: {exc}")

    threading.Thread(target=_send, daemon=True).start()


def send_postgame_sms(to_phone: str, game_id: str, result_speech: str, move_count: int):
    """Fire a post-game SMS recap to the caller via Twilio REST API.

    Runs in a background thread so it never blocks the TwiML response.
    Silently skips if Twilio credentials are not configured.
    """
    if _is_guest(to_phone):
        return
    if not all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER]):
        print("⚠️  Post-game SMS skipped — Twilio credentials incomplete.")
        return

    to_e164 = f"+{to_phone}"  # stored keys already include the country code

    # Current rating (already updated by _finish_game).
    rating_line = ""
    try:
        user = db.session.get(User, to_phone)
        if user and user.sms_opt_out:
            print("ℹ️  Post-game SMS suppressed: the player opted out.")
            return
        if user and user.elo:
            rating_line = f" Rating: {user.elo}."
    except Exception:
        pass

    review_url = f"{BASE_URL}/?game={game_id}"
    body = (
        f"♟ ChessNow recap — {result_speech.strip()} "
        f"({move_count} move{'s' if move_count != 1 else ''}).{rating_line} "
        f"See your best moves and blunders: {review_url} "
        f"| Track your Elo history across web & voice: {BASE_URL}/signup"
    )

    def _send():
        try:
            resp = requests.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Messages.json",
                auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN),
                data={"From": TWILIO_PHONE_NUMBER, "To": to_e164, "Body": body},
                timeout=10,
            )
            if resp.status_code == 201:
                print(f"✅  Post-game SMS sent to {to_e164}")
            else:
                print(f"⚠️  Twilio SMS error {resp.status_code}: {resp.text[:200]}")
        except Exception as exc:
            print(f"⚠️  Post-game SMS exception: {exc}")

    threading.Thread(target=_send, daemon=True).start()


# ── Twilio Websocket Streaming & Local STT (Whisper) Helpers ──

_whisper_model = None
_whisper_lock = threading.Lock()

def get_whisper_model():
    """Lazy-load the local faster-whisper model (singleton pattern)."""
    global _whisper_model
    if _whisper_model is None:
        with _whisper_lock:
            if _whisper_model is None:
                from faster_whisper import WhisperModel
                print("⏳ Loading local faster-whisper model (base)...")
                # Using base model since it is small, runs fast on CPU, and is accurate for chess moves.
                _whisper_model = WhisperModel("base", device="cpu", compute_type="float32")
                print("✅ Local faster-whisper model loaded.")
    return _whisper_model


def decode_mulaw_to_wav(mulaw_bytes):
    """Converts 8-bit mulaw 8000Hz mono audio (Twilio format) to 16-bit PCM 16000Hz mono WAV using audioop."""
    # Convert all 8-bit mulaw bytes to 16-bit linear PCM
    linear_pcm = audioop.ulaw2lin(mulaw_bytes, 2)
    # Resample from 8000Hz to 16000Hz
    resampled, _ = audioop.ratecv(linear_pcm, 2, 1, 8000, 16000, None)
    # Write into a WAV file buffer
    wav_io = io.BytesIO()
    with wave.open(wav_io, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(resampled)
    wav_io.seek(0)
    return wav_io


def _thara_comment(board, style):
    """Her comment on the caller's last move, after she has answered it. May be empty."""
    if style == "minimal":
        return ""
    path = find_stockfish()
    if not path:
        return ""
    try:
        with chess.engine.SimpleEngine.popen_uci(path) as engine:
            return commentary.comment(engine, board)
    except Exception as e:  # a comment is never worth losing the call
        print(f"⚠️ Comment failed: {type(e).__name__}: {e}")
        return ""


def _explain_last_move(board):
    """Stockfish's verdict on the caller's last move, for "why?" and "explain my last move"."""
    if len(board.move_stack) < 2:
        return "You haven't made a move yet."
    path = find_stockfish()
    try:
        if not path:
            raise FileNotFoundError("no Stockfish")
        with chess.engine.SimpleEngine.popen_uci(path) as engine:
            facts = commentary.find_facts(engine, board)
    except Exception as e:
        print(f"⚠️ Explanation failed: {type(e).__name__}: {e}")
        return "Sorry, I can't look at that move right now."
    return commentary.prewritten(facts) or "That was a reasonable move."


def get_call_phone(call_sid):
    """Fetch call metadata from Twilio REST API to look up the caller's phone number."""
    if not all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN]):
        return ""
    try:
        resp = requests.get(
            f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Calls/{call_sid}.json",
            auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN),
            timeout=5,
        )
        if resp.status_code == 200:
            return resp.json().get("from", "")
    except Exception as e:
        print(f"⚠️ Error fetching Twilio call info for SID {call_sid}: {e}")
    return ""


def redirect_twilio_call(call_sid, new_url):
    """Updates an active Twilio call with new TwiML instructions by redirecting it to a new URL."""
    if not all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN]):
        return
    try:
        resp = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Calls/{call_sid}.json",
            auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN),
            data={"Url": new_url, "Method": "POST"},
            timeout=5,
        )
        if resp.status_code == 200:
            print(f"✅ Redirected Twilio call {call_sid} to {new_url}")
        else:
            print(f"⚠️ Twilio Call Redirect error {resp.status_code}: {resp.text[:200]}")
    except Exception as exc:
        print(f"⚠️ Twilio Call Redirect exception: {exc}")


@sock.route("/api/voice/stream")
def voice_stream(ws):
    """Bi-directional WebSocket streaming handler for Twilio live audio stream."""
    print("📞 Live Twilio Web Socket audio stream connected.")
    call_sid = None
    from_phone = None
    
    # State tracking for local Voice Activity Detection (VAD)
    is_speaking = False
    silence_time = 0.0
    speech_time = 0.0
    audio_buffer = bytearray()
    
    # VAD tuning constants (measured per 20ms frame)
    SILENCE_THRESHOLD = 300    # RMS amplitude threshold for speech (values close to 0 denote silence)
    SILENCE_DURATION = 1.3     # seconds of silence to trigger transcription
    MIN_SPEECH_DURATION = 0.4  # minimum speech duration to consider it a move input
    
    while True:
        message = ws.receive()
        if message is None:
            break
            
        try:
            data = json.loads(message)
            event = data.get("event")
            
            if event == "start":
                start_data = data.get("start", {})
                call_sid = start_data.get("callSid")
                stream_token = request.args.get("t", "")
                if not call_sid or not _verify_stream_token(call_sid, stream_token):
                    print("⚠️  Rejected voice stream connection — invalid or missing stream token")
                    ws.close()
                    break
                from_phone = get_call_phone(call_sid)
                print(f"📞 Active Call SID: {call_sid} | Caller Phone: {from_phone}")
                    
            elif event == "media":
                media_data = data.get("media", {})
                payload = media_data.get("payload")
                if payload:
                    # Base64 decode raw 8-bit 8000Hz mulaw bytes (160 bytes = 20ms chunk)
                    raw_chunk = base64.b64decode(payload)
                    
                    # Convert mulaw to 16-bit linear PCM and compute RMS amplitude
                    linear_pcm = audioop.ulaw2lin(raw_chunk, 2)
                    rms = audioop.rms(linear_pcm, 2)
                    
                    if rms > SILENCE_THRESHOLD:
                        if not is_speaking:
                            is_speaking = True
                            speech_time = 0.0
                        silence_time = 0.0
                        speech_time += 0.02
                        if len(audio_buffer) < 120000:
                            audio_buffer.extend(raw_chunk)
                    else:
                        if is_speaking:
                            silence_time += 0.02
                            if len(audio_buffer) < 120000:
                                audio_buffer.extend(raw_chunk)
                            
                            # User stopped speaking for long enough -> run local transcription
                            if silence_time >= SILENCE_DURATION:
                                if speech_time >= MIN_SPEECH_DURATION:
                                    print(f"🎙️ Speech duration: {speech_time:.2f}s, silence: {silence_time:.2f}s. Transcribing...")
                                    
                                    wav_io = decode_mulaw_to_wav(bytes(audio_buffer))
                                    model = get_whisper_model()
                                    segments, info = model.transcribe(wav_io, beam_size=5, language="en")
                                    transcript = " ".join([seg.text for seg in segments]).strip()
                                    print(f"📝 Transcribed speech: '{transcript}'")
                                    
                                    if transcript:
                                        # Redirect call to process_move with the Whisper transcription result
                                        redirect_url = f"{BASE_URL}/api/voice/process_move?SpeechResult={urllib.parse.quote(transcript)}&From={urllib.parse.quote(from_phone or '')}"
                                        redirect_twilio_call(call_sid, redirect_url)
                                        ws.close()
                                        break
                                
                                # Reset VAD state
                                is_speaking = False
                                audio_buffer = bytearray()
                                speech_time = 0.0
                                silence_time = 0.0
                                
            elif event == "stop":
                print(f"📞 Stream stopped for call: {call_sid}")
                break
                
        except Exception as e:
            print(f"⚠️ Web Socket stream exception: {e}")
            break
            
    print("📞 Live Twilio Web Socket audio stream closed.")


def _board_from_pgn(pgn_text):
    """Reconstruct a chess.Board by replaying a game's stored PGN."""
    board = chess.Board()
    if pgn_text:
        try:
            parsed = chess.pgn.read_game(io.StringIO(pgn_text))
            if parsed:
                board = parsed.board()
                for m in parsed.mainline_moves():
                    board.push(m)
        except Exception:
            pass
    return board


PVP_CHALLENGE_EXPIRY_HOURS = 24  # a friend game that has not started closes after this, unrated
LIVE_GAME_IDLE_HOURS = 6         # a quiet game against Thara closes after this, unrated
FRIEND_MOVE_DAYS = 3             # in a started friend game, a player who takes longer than this loses
FRIEND_TIME_CONTROL = f"1/{FRIEND_MOVE_DAYS * 86400}"  # PGN header of games played under that rule


def _pgn_headers(pgn_text):
    return chess.pgn.read_headers(io.StringIO(pgn_text or "")) or {}


def _has_started(board):
    """A friend game counts once both players have moved."""
    return len(board.move_stack) >= 2


def _caller_color(game, phone_clean):
    return "black" if phone_clean == game.black_phone else "white"


def _friend_name(game, phone_clean):
    """How the other player in a friend game is announced to this one."""
    other = game.black_phone if _caller_color(game, phone_clean) == "white" else game.white_phone
    return f"Player {other[-4:]}" if other else "your opponent"


def _save_pgn(game, board, result="*", termination=None):
    """Rebuild the PGN from the board's move stack. The caller commits."""
    pgn_game = chess.pgn.Game()
    pgn_game.setup(chess.Board())
    pgn_game.headers["Result"] = result
    if game.source == "voice_pvp":
        time_control = _pgn_headers(game.pgn).get("TimeControl")
        if _has_started(board) and not _has_started(_board_from_pgn(game.pgn)):
            time_control = FRIEND_TIME_CONTROL
        if time_control:
            pgn_game.headers["TimeControl"] = time_control
        if termination:
            pgn_game.headers["Termination"] = termination
    node = pgn_game
    for m in board.move_stack:
        node = node.add_variation(m)
    game.pgn = str(pgn_game)
    game.last_activity_at = datetime.now(timezone.utc).replace(tzinfo=None)


# Every read-then-write of a friend game, and every choice or creation of a live game,
# happens under this one lock, so two callers can never act on the same game at once.
# It is only held for a few short queries: never while an engine runs or the network is
# used. It works because the server is a single process with threads. With several worker
# processes this must become a database lock (e.g. SELECT ... FOR UPDATE on Postgres).
_live_games_lock = threading.RLock()
_live_games_depth = 0  # how often the current holder has entered; guarded by the lock


@contextmanager
def _live_games():
    global _live_games_depth
    with _live_games_lock:
        if _live_games_depth == 0:
            db.session.rollback()  # read every row fresh; a nested entry must keep unsaved work
        _live_games_depth += 1
        try:
            yield
        except Exception:
            db.session.rollback()
            raise
        finally:
            _live_games_depth -= 1


def _tell_only(game, *phones):
    """These players know that the game ended; the others hear it on their next call."""
    game.white_acknowledged = game.white_phone in phones
    game.black_acknowledged = game.black_phone in phones


def _abort_game(game, *told):
    """Close a game without a result or rating change. The caller commits."""
    game.result = "aborted"
    _clear_pending(game)
    _tell_only(game, *told)


def _finish_game(game, board, result, termination, phone_clean=None):
    """End a rated game: moves, result and all ratings in one commit, and only once.

    `phone_clean` is the player who hears it now. Returns their rating change as speech,
    or None if another request had already ended the game.
    """
    with _live_games():
        db.session.refresh(game)
        if game.result != "*":
            return None
        _save_pgn(game, board, result, termination)
        game.result = result
        game.draw_offered_by = None
        _clear_pending(game)
        _tell_only(game, phone_clean)
        changes = _apply_ratings(game, result)
        db.session.commit()
    if phone_clean not in changes:
        return ""
    old, new = changes[phone_clean]
    return f" Your rating changed by {new - old:+d} to {new}.{_milestone_msg(old, new)}"


def _close_if_quiet(game):
    """Close a live game that nobody has moved in for too long. True if it is closed."""
    quiet = datetime.now(timezone.utc).replace(tzinfo=None) - (game.last_activity_at or game.created_at)
    if game.source == "voice_bot":
        if quiet > timedelta(hours=LIVE_GAME_IDLE_HOURS):
            _abort_game(game)
    else:
        board = _board_from_pgn(game.pgn)
        if board.is_game_over():  # saved by an older version that stopped before the result
            _finish_game(game, board, board.result(), "normal")
        elif not _has_started(board):
            if quiet > timedelta(hours=PVP_CHALLENGE_EXPIRY_HOURS):
                _abort_game(game)
        elif quiet > timedelta(days=FRIEND_MOVE_DAYS):
            if _pgn_headers(game.pgn).get("TimeControl") == FRIEND_TIME_CONTROL:
                _finish_game(game, board, "0-1" if board.turn == chess.WHITE else "1-0", "time forfeit")
            else:
                _abort_game(game)  # its players were never told about a limit
    if game.result == "*":
        return False
    db.session.commit()
    return True


def _open_live_games(phone_clean):
    """This player's unfinished voice games, newest first."""
    with _live_games():
        games = db.session.execute(
            select(Game).filter(
                Game.result == "*",
                Game.source.in_(["voice_bot", "voice_pvp"]),
                or_(Game.white_phone == phone_clean, Game.black_phone == phone_clean)
            ).order_by(Game.created_at.desc())
        ).scalars().all()
        return [game for game in games if not _close_if_quiet(game)]


def find_active_live_game(phone_clean):
    """Find the caller's in-progress voice game (bot or phone-vs-phone), regardless of color."""
    games = _open_live_games(phone_clean)
    return games[0] if games else None


def _games_played(phone_clean):
    """Games this caller has had. An unanswered challenge does not count."""
    own = db.session.execute(
        select(func.count(Game.id)).filter(Game.user_phone == phone_clean, Game.source != "voice_pvp")
    ).scalar() or 0
    friend_pgns = db.session.execute(
        select(Game.pgn).filter(
            Game.source == "voice_pvp",
            or_(Game.white_phone == phone_clean, Game.black_phone == phone_clean))
    ).scalars()
    # "1. e4 e5": both players have moved
    return own + sum(1 for pgn in friend_pgns if re.search(r"(?m)^1\. \S+ [a-zA-Z]", pgn or ""))


# ── Twilio Telephony Webhook ──

@app.route("/api/voice/challenge", methods=["POST"])
@token_required
def voice_challenge():
    """Start a live phone-vs-phone game: caller plays White, opponent plays Black."""
    try:
        data = request.json or {}
        phone_clean = canonical(data.get("phone", ""))
        opponent_raw = data.get("opponent_phone", "")
        opponent_clean = canonical_nanp(opponent_raw)
        if phone_clean != request.phone_clean:
            return jsonify({"error": "Unauthorized user phone"}), 403
            
        if not phone_clean or not opponent_raw:
            return jsonify({"error": "Both phone and opponent_phone are required"}), 400
        if not opponent_clean:
            return jsonify({"error": NANP_ONLY_MSG}), 400
        if phone_clean == opponent_clean:
            return jsonify({"error": "Cannot challenge yourself"}), 400

        with _live_games():
            mine = _open_live_games(phone_clean)
            theirs = _open_live_games(opponent_clean)
            started = {g.id for g in mine + theirs
                       if g.source == "voice_pvp" and _has_started(_board_from_pgn(g.pgn))}
            if any(g.id in started for g in mine):
                return jsonify({"error": "Finish your current friend game first."}), 409
            if any(g.id in started or (g.source == "voice_bot" and _board_from_pgn(g.pgn).move_stack) for g in theirs):
                return jsonify({"error": "Your friend is in the middle of a game. Try again later."}), 409

            for p in (phone_clean, opponent_clean):
                if not db.session.get(User, p):
                    db.session.add(User(phone_number=p))

            now = datetime.now(timezone.utc).replace(tzinfo=None)
            invite_recently_sent = False
            for old in {g.id: g for g in mine + theirs}.values():
                same_pair = {old.white_phone, old.black_phone} == {phone_clean, opponent_clean}
                # Re-challenging the same friend within the hour must not re-text them
                if same_pair and old.white_phone == phone_clean and now - old.created_at < timedelta(hours=1):
                    invite_recently_sent = True
                _abort_game(old, *((phone_clean, opponent_clean) if same_pair else (phone_clean,)))

            game = Game(
                id=str(uuid.uuid4()),
                user_phone=phone_clean,
                white_phone=phone_clean,
                black_phone=opponent_clean,
                source="voice_pvp",
                white_player="You",
                black_player=f"Player {opponent_clean[-4:]}",
                pgn="",
                result="*",
                last_activity_at=now
            )
            db.session.add(game)
            db.session.commit()

        # The referral loop: tell the challenged friend how to play (one SMS per challenge)
        if not invite_recently_sent:
            send_challenge_invite_sms(opponent_clean, phone_clean)

        return jsonify({"status": "success", "game_id": game.id})
    except Exception:
        return _server_error()


@app.route("/api/voice/pending_challenges", methods=["GET"])
@token_required
def voice_pending_challenges():
    """List incoming pvp challenges this player has not answered with a move yet."""
    try:
        phone_clean = canonical(request.args.get("phone", ""))
        if phone_clean != request.phone_clean:
            return jsonify({"error": "Unauthorized user phone"}), 403
            
        if not phone_clean:
            return jsonify({"error": "Phone number is required"}), 400

        games = [
            g for g in _open_live_games(phone_clean)
            if g.source == "voice_pvp" and g.black_phone == phone_clean and not _has_started(_board_from_pgn(g.pgn))
        ]

        return jsonify({"challenges": [
            {"game_id": g.id, "from_phone": g.white_phone, "created_at": g.created_at.isoformat()}
            for g in games
        ]})
    except Exception:
        return _server_error()


@app.route("/api/voice/decline_challenge", methods=["POST"])
@token_required
def voice_decline_challenge():
    """Let the invited player turn down a pending pvp challenge before ever calling in."""
    try:
        data = request.json or {}
        game_id = data.get("game_id", "")
        phone_clean = canonical(data.get("phone", ""))
        if phone_clean != request.phone_clean:
            return jsonify({"error": "Unauthorized user phone"}), 403
            
        with _live_games():
            game = db.session.get(Game, game_id)
            if not game or game.source != "voice_pvp" or game.black_phone != phone_clean or game.result != "*":
                return jsonify({"error": "Challenge not found"}), 404
            if _has_started(_board_from_pgn(game.pgn)):
                return jsonify({"error": "This game has already started."}), 409
            _abort_game(game, phone_clean)
            db.session.commit()
        return jsonify({"status": "success"})
    except Exception:
        return _server_error()


def _ask_to_play(speech, question="Would you like to play another game?"):
    """Say how things ended, then ask what is next."""
    if _library:
        question = question.rstrip("?") + ", or try a puzzle?"
    return _menu_prompt(f"{speech} {question}", after="game")


def _end_game_for_caller(game, board, result, termination, phone_clean, speech, summary):
    """Finish the game, text this caller the recap and tell them. `summary` is for the text."""
    rating_change = _finish_game(game, board, result, termination, phone_clean)
    if rating_change is None:  # e.g. a double click: the first request told and texted them
        return _ask_to_play("This game is over.")
    send_postgame_sms(phone_clean, game.id, summary, len(board.move_stack))
    if game.source == "voice_pvp":
        return _ask_to_play(speech + rating_change, "Would you like to play a game against me, Thara?")
    return _ask_to_play(speech + rating_change)


def make_twiml_game_over_response(board, game, phone_clean, prefix=""):
    """The last move ended the game on the board. Finish it and tell this caller."""
    result = board.result()
    if board.is_checkmate():
        won = result == ("1-0" if _caller_color(game, phone_clean) == "white" else "0-1")
        speech = "Checkmate. " + ("Congratulations! You win." if won else "Good game, well played. I win.")
        summary = f"You {'won' if won else 'lost'} by checkmate."
    else:
        speech = ("Stalemate. The game is a draw." if board.is_stalemate() else "The game has ended in a draw.") + " Good game, well played."
        summary = "Your game was a draw."
    return _end_game_for_caller(game, board, result, "normal", phone_clean, f"{prefix} {speech}".strip(), summary)


# ── Thara: how strong she plays and when she takes a draw ──

STOCKFISH_MIN_ELO = 1320  # the weakest level Stockfish offers itself
THARA_MIN_RATING, THARA_MAX_RATING = 600, 3190
THARA_DRAW_MIN_MOVES = 20      # by each side, before she considers a draw
THARA_DRAW_MAX_ADVANTAGE = 50  # centipawns; if she is further ahead she plays on
MATE_CP = 10000


def _thara_move(engine, board, rating):
    """The move Thara plays at this rating."""
    if chess.popcount(board.occupied_co[not board.turn]) == 1:
        # Against a bare king, weakened play cannot even mate with an extra queen.
        return engine.play(board, chess.engine.Limit(depth=12)).move
    if rating < STOCKFISH_MIN_ELO:
        return _weak_move(engine, board, rating)
    try:
        engine.configure({"UCI_LimitStrength": True, "UCI_Elo": min(rating, THARA_MAX_RATING)})
    except chess.engine.EngineError as e:  # an older Stockfish with other limits: still make a move
        print(f"⚠️ Stockfish strength setting failed: {e}")
    return engine.play(board, chess.engine.Limit(time=0.15)).move


def _think(board, rating):
    """Thara's move, or None if the engine cannot be used. Starting it can fail once in a while."""
    path = find_stockfish()
    if not path:
        print("Stockfish backend not found")
        return None
    for _ in range(2):
        try:
            with chess.engine.SimpleEngine.popen_uci(path) as engine:
                return _thara_move(engine, board, rating)
        except Exception as e:
            print(f"Stockfish engine error: {e}")
    return None


def _still_at(game, board):
    """Whether the game is open and still in this position. Needs the live-games lock; use it
    before saving a move to a Thara game, which another request may have changed meanwhile."""
    db.session.refresh(game)
    return game.result == "*" and _board_from_pgn(game.pgn).move_stack == board.move_stack


def _weak_move(engine, board, rating):
    """Misjudge every legal move by a random error and play the one that then looks best.

    The spread was fitted in engine games: it gives 1200, 1000 and 800 about the right
    distance from Stockfish's own 1320. The depth is fixed so that strength does not
    depend on how fast the server is.
    """
    spread = 135 + 0.2 * (STOCKFISH_MIN_ELO - rating)
    lines = engine.analyse(board, chess.engine.Limit(depth=4), multipv=board.legal_moves.count())

    def looks(line):
        score = line["score"].relative.score(mate_score=MATE_CP)
        return max(-1000, min(1000, score)) + random.gauss(0, spread), score

    return max(lines, key=looks)["pv"][0]


def _thara_takes_draw(board, thara_color):
    """Whether Thara is at most slightly better. Without an engine she plays on."""
    path = find_stockfish()
    if not path:
        return False
    try:
        with chess.engine.SimpleEngine.popen_uci(path) as engine:
            info = engine.analyse(board, chess.engine.Limit(time=0.2))
        return info["score"].pov(thara_color).score(mate_score=MATE_CP) <= THARA_DRAW_MAX_ADVANTAGE
    except Exception as e:
        print(f"Draw evaluation error: {e}")
        return False


def _offer_thara_a_draw(game, board, phone_clean):
    """Answer a draw offer. The engine runs first, without the live-games lock."""
    accepted, reply = False, "No, thank you. I'd like to play on."
    if board.can_claim_draw():  # by repetition or the fifty-move rule, also with the next move
        accepted = True
    elif game.draw_offered_by:
        reply = "I'd still like to play on."
    elif len(board.move_stack) < 2 * THARA_DRAW_MIN_MOVES:
        reply = "It's a bit early for a draw. Let's play on."
    else:
        thara_color = chess.BLACK if _caller_color(game, phone_clean) == "white" else chess.WHITE
        accepted = _thara_takes_draw(board, thara_color)

    with _live_games():
        db.session.refresh(game)
        if game.result != "*":
            return _ask_to_play("This game is over.")
        if _board_from_pgn(game.pgn).move_stack != board.move_stack:
            return make_twiml_response("<Redirect>/api/voice</Redirect>")  # a move came in between
        if accepted:
            return _end_game_for_caller(game, board, "1/2-1/2", "agreement", phone_clean,
                                        "Draw agreed. The game is over.", "You agreed a draw.")
        game.draw_offered_by = phone_clean  # remembers that she said no in this position
        db.session.commit()
    return make_twiml_response(f"<Say>{_xml_escape(reply)}</Say><Redirect>/api/voice</Redirect>")


# ── Friend games: what each player hears ──
#
# Friend-game prompts carry `heard=PLY.OFFER.POLLS` in their URLs: the position the caller
# was told about, whether an open draw offer was read to them, and how many silent checks
# have passed. A key press that was meant for an older position is then never acted on.

Heard = namedtuple("Heard", "ply offer polls")
FRIEND_POLL_SECONDS = 5
FRIEND_REMINDER_POLLS = 6     # speak about every 30 seconds
FRIEND_WAIT_POLLS = 36        # hang up after about 3 minutes of waiting for the friend
FRIEND_THINK_POLLS = 120      # ... or about 10 minutes of silence on your own turn


def _heard():
    match = re.fullmatch(r"(\d{1,4})\.([01])\.(\d{1,4})", request.args.get("heard", ""))
    return Heard(*map(int, match.groups())) if match else None


def _offer_from_friend(game, phone_clean):
    return bool(game.draw_offered_by) and game.draw_offered_by != phone_clean


def _heard_query(game, board, phone_clean, offer=False, polls=0):
    """The `?heard=` part of the next URL; empty in games against Thara."""
    if game.source != "voice_pvp":
        return ""
    heard = _heard()
    told = _offer_from_friend(game, phone_clean) and (offer or bool(heard and heard.offer))
    return f"?heard={len(board.move_stack)}.{int(told)}.{polls}"


def _friend_say(game, board, phone_clean, message=""):
    """Say `message`, then go on to the friend game's prompt."""
    say = f"<Say>{_xml_escape(message)}</Say>" if message else ""
    return make_twiml_response(f"{say}<Redirect>/api/voice{_heard_query(game, board, phone_clean)}</Redirect>")


def _friend_prompt(game, phone_clean, news=""):
    """The prompt of a friend game, for whichever player is calling. Needs the live-games lock."""
    board = _board_from_pgn(game.pgn)
    ply = len(board.move_stack)
    color = _caller_color(game, phone_clean)
    friend = _friend_name(game, phone_clean)
    my_turn = (board.turn == chess.WHITE) == (color == "white")
    heard = _heard()

    if my_turn:
        question = _pending_prompt(game, board, phone_clean)
        if question:
            return _friend_say(game, board, phone_clean, news) if news else make_twiml_response(question)

    offer = _offer_from_friend(game, phone_clean)
    new_offer = offer and not (heard and heard.offer)
    offer_line = (f"{friend} offers a draw. To accept, say: accept the draw, or press 2. "
                  "If you play on, you decline.")
    polls = heard.polls if heard and heard.ply == ply and not news else 0
    said = []

    if polls:  # the caller has been silent since the last prompt
        if new_offer:
            said = [offer_line]
        elif polls >= (FRIEND_THINK_POLLS if my_turn else FRIEND_WAIT_POLLS):
            why = "I haven't heard a move." if my_turn else f"{friend} has not moved yet."
            return make_twiml_response(
                f"<Say>{why} Your game is saved. Call back within {_friend_time_left(board)}. Goodbye.</Say><Hangup/>")
        elif polls % FRIEND_REMINDER_POLLS == 0:
            said = ["It is still your turn." if my_turn else "Still waiting."]
    else:
        if news:
            said.append(news)
        first_move = ply < (1 if color == "white" else 2)
        if first_move and heard is None:
            said.append("Welcome to ChessNow!")
            said.append(f"You are playing White against {friend}." if color == "white"
                        else f"{friend} challenged you to a game. You are playing Black.")
            if _games_played(phone_clean) == 0:
                said.append("To make a move, just say it, like pawn to e 4, or knight f 3.")
        if my_turn:
            if ply:
                said.append(f"{friend} played {_last_move_to_speech(board)}.")
            if new_offer:
                said.append(offer_line)
            said.append("What is your move?" if ply else "What is your first move?")
        else:
            said.append(f"Waiting for {friend} to move. You can hang up and call back within {_friend_time_left(board)}.")
            if not _has_started(board):
                said.append("Press 1 to cancel the challenge.")
            elif game.draw_offered_by:
                said.append("Press 1 to resign.")
            else:
                said.append("Press 1 to resign, or 2 to offer a draw.")
            if new_offer:
                said.append(offer_line)
            said.append("Say puzzle to try one while you wait, or say anything else to check again." if _library
                        else "Say anything to check again.")

    speech = f"<Say>{_xml_escape(' '.join(said))}</Say>" if said else ""
    here = _heard_query(game, board, phone_clean, offer=offer)
    again = _heard_query(game, board, phone_clean, offer=offer, polls=polls + 1)
    return make_twiml_response(f"""
    {speech}
    <Gather input="dtmf speech" numDigits="1" action="/api/voice/process_move{here}" timeout="{FRIEND_POLL_SECONDS}" speechTimeout="auto" hints="{CHESS_VOCABULARY_HINTS}"/>
    <Redirect>/api/voice{again}</Redirect>
    """)


def _friend_time_left(board):
    return f"{FRIEND_MOVE_DAYS} days" if _has_started(board) else "a day"


def _ended_friend_game_news(phone_clean):
    """What this player has not heard yet about friend games that ended. Needs the
    live-games lock. Marks all of them as told, but announces only the most useful one."""
    ended = db.session.execute(
        select(Game).filter(
            Game.source == "voice_pvp",
            Game.result != "*",
            or_(
                and_(Game.white_phone == phone_clean, Game.white_acknowledged.is_(False)),
                and_(Game.black_phone == phone_clean, Game.black_acknowledged.is_(False))
            )
        ).order_by(Game.created_at.desc())
    ).scalars().all()
    if not ended:
        return ""
    game = next((g for g in ended if g.result != "aborted"), ended[0])
    for g in ended:
        if g.white_phone == phone_clean:
            g.white_acknowledged = True
        if g.black_phone == phone_clean:
            g.black_acknowledged = True
    db.session.commit()

    board = _board_from_pgn(game.pgn)
    friend = _friend_name(game, phone_clean)
    if game.result == "aborted":
        if not _has_started(board):
            return f"Your challenge with {friend} was cancelled or expired."
        return f"Your game against {friend} closed without a result. Your rating did not change."

    color = _caller_color(game, phone_clean)
    drawn = game.result == "1/2-1/2"
    won = game.result == ("1-0" if color == "white" else "0-1")
    how = _pgn_headers(game.pgn).get("Termination")
    said = [f"Your game against {friend} is over."]
    if how == "normal" and (board.turn == chess.WHITE) == (color == "white"):
        said.append(f"They played {_last_move_to_speech(board)}.")
    elif how == "resignation" and won:
        said.append("They resigned.")
    elif how == "time forfeit":
        said.append(f"{friend if won else 'You'} did not move for {FRIEND_MOVE_DAYS} days.")
    if drawn:
        said.append("You agreed a draw." if how == "agreement" else "It ended in a draw.")
    else:
        said.append("You won." if won else "You lost.")
    said.append(f"Your rating is now {db.session.get(User, phone_clean).elo or 1000}.")
    return " ".join(said)


def _friend_reply(game, phone_clean, digits, speech):
    """Act on what a player said or pressed in a friend game. Needs the live-games lock."""
    board = _board_from_pgn(game.pgn)
    started = _has_started(board)
    my_turn = (board.turn == chess.WHITE) == (_caller_color(game, phone_clean) == "white")
    heard = _heard()

    def say(message=""):
        return _friend_say(game, board, phone_clean, message)

    if speech:
        answer = _answer_board_question(game, board, phone_clean, speech)
        if answer:
            return say(answer)
        if _library and _wanted(speech) == "puzzle":
            return say("It's your turn. Make your move first, then say puzzle.") if my_turn else _new_puzzle(phone_clean)
        if _wanted(speech) == "lesson":
            if my_turn:
                return say("It's your turn. Make your move first, then say lesson.")
            return _new_lesson(phone_clean, lessons.asked_for(speech))
    if heard and heard.ply != len(board.move_stack):
        return say()  # the friend has just moved: tell the caller before doing anything

    command, certain = speech_moves.command(speech) if speech else (None, False)
    if command:
        request.turn_result = "command"
    if not (command and certain):
        answer = _answer_open_question(game, board, phone_clean, digits, speech)
        if answer:
            return answer

    if digits:
        command, certain = {"1": "resign", "2": "draw"}.get(digits), True
        if not command:
            return say("Invalid key. Press 1 to resign, or 2 for a draw." if started
                       else "Invalid key. Press 1 to cancel the challenge.")

    reading = speech_moves.interpret(speech, board) if speech else None
    is_move = bool(reading and reading.moves)

    offer_answer = speech_moves.draw_answer(speech) if speech and not is_move else None
    if _offer_from_friend(game, phone_clean):
        if offer_answer == "accept" or (command == "draw" and certain):
            if not (heard and heard.offer):
                return say()  # they have not heard the offer yet, so read it out first
            return _end_game_for_caller(game, board, "1/2-1/2", "agreement", phone_clean,
                                        "Draw accepted. The game is over.", "You agreed a draw.")
        if offer_answer == "decline":
            return say("Okay, play on.")
        if offer_answer == "yes":
            return say("To accept the draw, say: accept the draw, or press 2.")
    elif offer_answer == "accept":
        return say("You already offered a draw." if game.draw_offered_by else "There is no draw offer.")

    if speech and speech_moves.is_cancel(speech):
        command, certain = "resign", not started
    if command and not certain:
        return say({"resign": "To resign, say: I resign.",
                    "draw": "I heard the word draw. To offer a draw, say: offer a draw.",
                    "takeback": "You can't take back moves in a friend game."}[command])

    if command == "resign":
        if not started:
            _abort_game(game, phone_clean)
            db.session.commit()
            return _ask_to_play("The challenge is cancelled.", "Would you like to play a game against me, Thara?")
        result = "0-1" if _caller_color(game, phone_clean) == "white" else "1-0"
        return _end_game_for_caller(game, board, result, "resignation", phone_clean,
                                    "You resigned. The game is over.", "You resigned.")
    if command == "draw":
        if not started:
            return say("You can offer a draw once you have both moved.")
        if game.draw_offered_by:
            return say("You already offered a draw.")
        game.draw_offered_by = phone_clean
        db.session.commit()
        return say("Draw offered. If they play on, they have declined.")
    if command == "takeback":
        return say("You can't take back moves in a friend game.")

    if not my_turn:
        return say("It is not your turn yet." if is_move else "")
    if is_move:
        return _follow_interpretation(game, board, phone_clean, reading)
    _bump_call_stats(retries=1)
    return say(f"Sorry, {speech} is not a legal move.")


CALL_TURN_DAYS = 90
PHONE_CALLS = CallLog.call_type.is_distinct_from("web")  # older rows have no type


def _log_turn(started):
    """Record how this exchange went. A failure here must never break the call."""
    if not request.call_sid or (_heard() and request.path == "/api/voice"):
        return  # a friend game asking again after a silence, every few seconds
    try:
        confidence = request.values.get("Confidence", type=float)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with app.app_context():  # its own session: the view may have failed half-way
            db.session.execute(db.delete(CallTurn).where(CallTurn.created_at < now - timedelta(days=CALL_TURN_DAYS)))
            db.session.add(CallTurn(
                id=str(uuid.uuid4()), call_sid=request.call_sid, created_at=now,
                step=request.path.rsplit("/", 1)[-1], result=request.turn_result,
                confidence=confidence, server_ms=int((time.monotonic() - started) * 1000)))
            db.session.commit()
    except Exception as e:
        print(f"⚠️  call-turn log failed: {type(e).__name__}")


def _touch_call_log(phone_clean, game_id=None):
    """Upsert the CallLog row for the current Twilio webhook. True if the call is new.

    First webhook of a call creates the row; every later webhook bumps ended_at so
    duration can be estimated even if the status callback never fires. Must be
    called inside an app context. No-op for requests without a CallSid (tests).
    """
    call_sid = request.call_sid
    if not call_sid:
        return False
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    log = db.session.execute(select(CallLog).filter_by(call_sid=call_sid)).scalars().first()
    is_new = not log
    if is_new:
        web, guest = request.is_web_call, _is_guest(phone_clean)
        prior_calls = db.session.execute(
            select(func.count(CallLog.id)).filter(CallLog.phone_number == phone_clean, PHONE_CALLS)
        ).scalar() or 0
        log = CallLog(id=str(uuid.uuid4()), call_sid=call_sid, phone_number=None if guest else phone_clean,
                      started_at=now, call_type="web" if web else "inbound",
                      first_call=not web and not guest and prior_calls == 0)
        db.session.add(log)
    log.ended_at = now
    if game_id and not log.game_id:
        log.game_id = game_id
    db.session.commit()
    return is_new


def _bump_call_stats(moves=0, retries=0, confirms=0):
    """Increment ASR/activation counters on the current call's CallLog.
    Safe no-op for requests without a CallSid (tests)."""
    request.turn_result = "played" if moves else "confirm" if confirms else "misheard"
    call_sid = request.call_sid
    if not call_sid:
        return
    try:
        log = db.session.execute(select(CallLog).filter_by(call_sid=call_sid)).scalars().first()
        if not log:
            return
        if moves:
            log.moves_played = (log.moves_played or 0) + moves
            if not log.first_move_at:
                log.first_move_at = datetime.now(timezone.utc).replace(tzinfo=None)
        if retries:
            log.speech_retries = (log.speech_retries or 0) + retries
        if confirms:
            log.confirm_prompts = (log.confirm_prompts or 0) + confirms
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"⚠️  call-stats bump failed: {e}")


@app.route("/api/voice/call_status", methods=["POST"])
@twilio_webhook
def voice_call_status():
    """Twilio 'call status changes' webhook (configured on the phone number).

    Delivers the authoritative CallDuration when the call completes.
    """
    call_sid = request.values.get("CallSid", "")
    if not call_sid:
        return ("", 204)
    from_phone = request.values.get("From", "")
    caller = _caller_key(from_phone, call_sid)
    phone_clean = None if _is_guest(caller) else caller
    with app.app_context():
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        log = db.session.execute(select(CallLog).filter_by(call_sid=call_sid)).scalars().first()
        if not log:
            log = CallLog(id=str(uuid.uuid4()), call_sid=call_sid, phone_number=phone_clean, started_at=now, call_type="inbound")
            db.session.add(log)
        log.ended_at = now
        log.hangup_reason = request.values.get("CallStatus", "") or None
        duration = request.values.get("CallDuration", "")
        if duration.isdigit():
            log.duration_seconds = int(duration)
        db.session.commit()
        if _is_guest(caller):  # nobody can call back into this game
            with _live_games():
                game = find_active_live_game(caller)
                if game:
                    _abort_game(game)
                _forget_practice(Practice.caller == caller, PuzzleResult.caller == caller)
                db.session.commit()
    return ("", 204)


@app.route("/api/metrics/event", methods=["POST"])
def log_client_event():
    """Anonymous client-side event beacon (web dial-button clicks etc.).
    Whitelisted event names only; no auth by design — treat counts as soft signals."""
    try:
        data = request.get_json(silent=True) or {}
        event = str(data.get("event", ""))[:40]
        if event not in ("dial_click",):
            return jsonify({"error": "unknown event"}), 400
        db.session.add(EventLog(id=str(uuid.uuid4()), event=event))
        db.session.commit()
        return jsonify({"status": "ok"})
    except Exception:
        db.session.rollback()
        return _server_error()


# ── Feedback form ──
# Set both to have feedback emailed through Resend. Without them it is only stored.
# The address stays here, never in the public client code.
FEEDBACK_EMAIL = os.environ.get("FEEDBACK_EMAIL", "").strip()
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
if not (FEEDBACK_EMAIL and RESEND_API_KEY):
    print("⚠️  FEEDBACK_EMAIL or RESEND_API_KEY not set — feedback is stored but not emailed.")

FEEDBACK_PER_IP_HOURLY = 5
FEEDBACK_DAILY_MAX = 200  # across everyone, so a flood can't fill the inbox or database
_feedback_times = {}  # ip -> recent submission times
_feedback_email_lock = threading.Lock()


def _email_pending_feedback():
    """Email stored feedback not sent yet, including any left over from earlier failures."""
    if not (FEEDBACK_EMAIL and RESEND_API_KEY):
        return
    with _feedback_email_lock, app.app_context():
        pending = db.session.execute(
            select(Feedback).filter(Feedback.emailed.is_(False)).order_by(Feedback.created_at).limit(20)
        ).scalars().all()
        for item in pending:
            mail = {
                "from": "ChessNow feedback <onboarding@resend.dev>",
                "to": [FEEDBACK_EMAIL],
                "subject": f"ChessNow feedback ({item.platform})",
                "text": f"{item.message}\n\nReply to: {item.reply_email or 'not given'}\n"
                        f"Sent from: {item.platform}\nTime: {item.created_at:%Y-%m-%d %H:%M} UTC",
            }
            if item.reply_email:
                mail["reply_to"] = item.reply_email
            try:
                resp = requests.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Idempotency-Key": item.id},
                    json=mail,
                    timeout=10,
                )
            except requests.RequestException as exc:
                print(f"⚠️  Feedback email failed: {type(exc).__name__}")
                return
            if not resp.ok:
                print(f"⚠️  Feedback email refused with status {resp.status_code}")
                return
            item.emailed = True
            db.session.commit()


def _looks_like_email(text):
    """One address: a name, one @, and a domain with a dot in it."""
    name, _, domain = text.partition("@")
    parts = domain.split(".")
    return (len(text) <= 200 and "@" not in domain and len(parts) > 1 and all([name, *parts])
            and not re.search(r"[\s,;<>]", text))


@app.route("/api/feedback", methods=["POST"])
def submit_feedback():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Write a message first."}), 400
    message = str(data.get("message") or "").strip()
    reply_email = str(data.get("email") or "").strip()
    platform = data.get("platform") if data.get("platform") in ("web", "ios", "android") else "web"
    if not message:
        return jsonify({"error": "Write a message first."}), 400
    if len(message) > 4000:
        return jsonify({"error": "That message is too long. Keep it under 4,000 characters."}), 400
    if reply_email and not _looks_like_email(reply_email):
        return jsonify({"error": "That email address doesn't look right."}), 400

    now = time.time()
    for ip in [ip for ip, times in _feedback_times.items() if now - times[-1] > 3600]:
        _feedback_times.pop(ip, None)
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "").split(",")[0].strip()
    recent = [t for t in _feedback_times.get(ip, []) if now - t < 3600]
    if len(recent) >= FEEDBACK_PER_IP_HOURLY:
        return jsonify({"error": "You've sent a few already. Please try again in an hour."}), 429

    try:
        day_ago = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
        today = db.session.execute(select(func.count(Feedback.id)).filter(Feedback.created_at >= day_ago)).scalar()
        if today >= FEEDBACK_DAILY_MAX:
            return jsonify({"error": "Feedback is very busy today. Please try again tomorrow."}), 429
        db.session.add(Feedback(id=str(uuid.uuid4()), message=message, reply_email=reply_email or None,
                                platform=platform, emailed=False))
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Storing feedback failed")
        return jsonify({"error": "Something went wrong. Please try again."}), 500

    _feedback_times[ip] = recent + [now]
    threading.Thread(target=_email_pending_feedback, daemon=True).start()
    return jsonify({"status": "ok"})


@app.route("/api/admin/metrics", methods=["GET"])
def admin_metrics():
    """Retention metrics for the viability question: do people call back, and for how long?

    Runs optimized SQLAlchemy queries for performant analytics.
    """
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not ADMIN_TOKEN or token != ADMIN_TOKEN:
        return jsonify({"error": "unauthorized"}), 401

    def _percentile(sorted_vals, pct):
        if not sorted_vals:
            return None
        idx = min(len(sorted_vals) - 1, max(0, round(pct / 100 * (len(sorted_vals) - 1))))
        return sorted_vals[idx]

    with app.app_context():
        now_time = datetime.now(timezone.utc).replace(tzinfo=None)

        def _get_metrics_for_period(start_time=None):
            log_filter = [PHONE_CALLS]
            game_filter = [Game.source.in_(["voice_bot", "voice_pvp"])]
            if start_time:
                log_filter.append(CallLog.started_at >= start_time)
                game_filter.append(Game.created_at >= start_time)

            # 1. Total calls
            total_calls = db.session.execute(
                select(func.count(CallLog.id)).filter(*log_filter)
            ).scalar() or 0

            # 2. Unique callers
            unique_callers = db.session.execute(
                select(func.count(CallLog.phone_number.distinct()))
                .filter(CallLog.phone_number != None, *log_filter)
            ).scalar() or 0

            # 3. Repeat callers count (callers with >=2 calls)
            repeat_subq = select(CallLog.phone_number)\
                .filter(CallLog.phone_number != None, *log_filter)\
                .group_by(CallLog.phone_number)\
                .having(func.count(CallLog.id) >= 2)\
                .subquery()
            repeat_callers = db.session.execute(
                select(func.count()).select_from(repeat_subq)
            ).scalar() or 0
            repeat_caller_rate = round(repeat_callers / unique_callers, 3) if unique_callers else None

            # 4. Median & p90 call duration
            duration_query = select(CallLog.duration_seconds, CallLog.started_at, CallLog.ended_at)\
                .filter(or_(CallLog.duration_seconds != None, and_(CallLog.started_at != None, CallLog.ended_at != None)), *log_filter)
            duration_rows = db.session.execute(duration_query).all()
            durations = []
            for row in duration_rows:
                if row[0] is not None:
                    durations.append(row[0])
                elif row[1] and row[2]:
                    durations.append(int((row[2] - row[1]).total_seconds()))
            durations.sort()
            median_duration = _percentile(durations, 50)
            p90_duration = _percentile(durations, 90)

            # 5. Games per caller
            voice_games_count = db.session.execute(
                select(func.count(Game.id)).filter(*game_filter)
            ).scalar() or 0
            game_players_count = db.session.execute(
                select(func.count(Game.user_phone.distinct())).filter(Game.user_phone != None, *game_filter)
            ).scalar() or 0
            games_per_caller = round(voice_games_count / game_players_count, 2) if game_players_count else None

            # 6. D7 Return Rate (Relative to the window end)
            w1_start = now_time - timedelta(days=7)
            w2_start = now_time - timedelta(days=14)
            if start_time:
                w1_start = max(w1_start, start_time)
                w2_start = max(w2_start, start_time)
                w1_end = now_time
                w2_end = max(now_time - timedelta(days=7), start_time)
            else:
                w1_end = now_time
                w2_end = now_time - timedelta(days=7)

            prior_week_callers = set(db.session.execute(
                select(CallLog.phone_number)
                .filter(CallLog.phone_number != None, PHONE_CALLS, CallLog.started_at >= w2_start, CallLog.started_at < w2_end)
                .distinct()
            ).scalars().all())

            this_week_callers = set(db.session.execute(
                select(CallLog.phone_number)
                .filter(CallLog.phone_number != None, PHONE_CALLS, CallLog.started_at >= w1_start, CallLog.started_at < w1_end)
                .distinct()
            ).scalars().all())
            d7_return_rate = round(len(prior_week_callers & this_week_callers) / len(prior_week_callers), 3) if prior_week_callers else None

            # 7. Hangup reasons
            reasons_query = select(CallLog.hangup_reason, func.count(CallLog.id))\
                .filter(CallLog.hangup_reason != None, *log_filter)\
                .group_by(CallLog.hangup_reason)
            reasons_rows = db.session.execute(reasons_query).all()
            hangup_reasons = {row[0]: row[1] for row in reasons_rows}

            finished_games_count = db.session.execute(
                select(func.count(Game.id)).filter(Game.result != '*', Game.result != None, *game_filter)
            ).scalar() or 0

            # 8. Activation: do first-time callers get to a move, and finish a game?
            first_call_rows = db.session.execute(
                select(CallLog.game_id, CallLog.started_at, CallLog.first_move_at)
                .filter(CallLog.first_call == True, *log_filter)
            ).all()
            first_calls = len(first_call_rows)
            fc_game_ids = [r[0] for r in first_call_rows if r[0]]
            fc_completed = 0
            if fc_game_ids:
                fc_completed = db.session.execute(
                    select(func.count(Game.id)).filter(
                        Game.id.in_(fc_game_ids), Game.result != '*', Game.result != 'aborted')
                ).scalar() or 0
            first_call_completed_game_rate = round(fc_completed / first_calls, 3) if first_calls else None

            ttfm = sorted(
                int((r[2] - r[1]).total_seconds())
                for r in first_call_rows if r[1] and r[2]
            )
            median_seconds_to_first_move = _percentile(ttfm, 50)

            # 9. ASR health: retries and confirmation loops per successful move
            total_moves, total_retries, total_confirms = db.session.execute(
                select(func.coalesce(func.sum(CallLog.moves_played), 0),
                       func.coalesce(func.sum(CallLog.speech_retries), 0),
                       func.coalesce(func.sum(CallLog.confirm_prompts), 0))
                .filter(*log_filter)
            ).one()
            retries_per_move = round(total_retries / total_moves, 3) if total_moves else None
            confirm_loop_rate = round(total_confirms / total_moves, 3) if total_moves else None

            # 10. Web dial clicks (acquisition beacon)
            event_filter = []
            if start_time:
                event_filter.append(EventLog.created_at >= start_time)
            dial_clicks = db.session.execute(
                select(func.count(EventLog.id)).filter(EventLog.event == "dial_click", *event_filter)
            ).scalar() or 0

            # 11. Telephony cost per completed voice game (estimate from call durations)
            total_minutes = (sum(durations) / 60.0) if durations else 0.0
            est_cost = total_minutes * TWILIO_VOICE_COST_PER_MIN
            cost_per_completed_game = round(est_cost / finished_games_count, 4) if finished_games_count else None

            return {
                "total_calls": total_calls,
                "unique_callers": unique_callers,
                "repeat_caller_rate": repeat_caller_rate,
                "median_call_duration_seconds": median_duration,
                "p90_call_duration_seconds": p90_duration,
                "d7_return_rate": d7_return_rate,
                "voice_games_total": voice_games_count,
                "voice_games_finished": finished_games_count,
                "games_per_caller": games_per_caller,
                "hangup_reasons": hangup_reasons,
                "first_calls": first_calls,
                "first_call_completed_game_rate": first_call_completed_game_rate,
                "median_seconds_to_first_move": median_seconds_to_first_move,
                "moves_played": int(total_moves),
                "speech_retries_per_move": retries_per_move,
                "confirm_loop_rate": confirm_loop_rate,
                "web_dial_clicks": dial_clicks,
                "est_voice_cost_usd": round(est_cost, 2),
                "cost_per_completed_game_usd": cost_per_completed_game,
            }

        all_time_metrics = _get_metrics_for_period(None)
        last_30_days_metrics = _get_metrics_for_period(now_time - timedelta(days=30))
        month_ago = now_time - timedelta(days=30)
        last_30_days_metrics["web_calls"] = db.session.execute(select(func.count(CallLog.id)).filter(
            CallLog.call_type == "web", CallLog.started_at >= month_ago)).scalar()
        last_30_days_metrics["turns"] = [
            {"step": step, "result": result, "count": count, "avg_ms": round(ms)}
            for step, result, count, ms in db.session.execute(
                select(CallTurn.step, CallTurn.result, func.count(), func.avg(CallTurn.server_ms))
                .filter(CallTurn.created_at >= month_ago)
                .group_by(CallTurn.step, CallTurn.result).order_by(CallTurn.step, CallTurn.result))]

        return jsonify({
            **all_time_metrics,
            "last_30_days": last_30_days_metrics
        })


@app.route("/api/voice", methods=["GET", "POST"])
@voice_caller
def voice_call():
    phone_clean = request.caller_phone

    with app.app_context():
        # Say where the game stands to someone who calls back or may have missed a reply
        resuming = _touch_call_log(phone_clean) or any(k in request.values for k in ("resume", "failed"))

        user = db.session.get(User, phone_clean)
        is_new_user = False
        if not user:
            user = User(phone_number=phone_clean)
            db.session.add(user)
            db.session.commit()
            is_new_user = True

        with _live_games():
            game = find_active_live_game(phone_clean)
            news = _ended_friend_game_news(phone_clean)
            if game and game.source == "voice_pvp":
                _touch_call_log(phone_clean, game_id=game.id)
                return _friend_prompt(game, phone_clean, news)
            if news and game:
                return make_twiml_response(f"<Say>{_xml_escape(news)}</Say><Redirect>/api/voice</Redirect>")
            if news:
                return _ask_to_play(news, "Would you like to play a game against me, Thara?")

            if not game:
                if _games_played(phone_clean) == 0:
                    is_new_user = True

                calibrated = request.values.get("calibrated", "")
                if not calibrated and not request.values.get("start"):
                    return _first_question(phone_clean, is_new_user)

                elo_raw = request.args.get("elo", request.form.get("elo", ""))

                # First call ever: one calibration question so a 1700 player doesn't
                # get a patronizing first game and a beginner doesn't get crushed.
                # Skipped when the web lobby already supplies an explicit elo.
                if is_new_user and not calibrated and not elo_raw.isdigit():
                    twiml = f"""
                    <Say>So I can match your strength: are you new to chess, a casual player, or a rated player? Press 1 for new, 2 for casual, or 3 for rated.</Say>
                    <Gather input="dtmf speech" numDigits="1" action="/api/voice/calibrate" timeout="6" speechTimeout="auto" hints="new, beginner, casual, rated, experienced">
                        <Say>Say new, casual, or rated. Or press 1, 2, or 3.</Say>
                    </Gather>
                    <Redirect>/api/voice?calibrated=skip</Redirect>
                    """
                    return make_twiml_response(twiml)
                if elo_raw.isdigit():
                    bot_elo = int(elo_raw)
                else:
                    player_rating = user.elo or 1000
                    bot_elo = player_rating + random.randint(-20, 20)
                bot_elo = max(THARA_MIN_RATING, min(THARA_MAX_RATING, bot_elo))

                bot_name = f"Thara ({bot_elo})"
                personality = request.values.get("personality", request.args.get("personality", "formal"))

                # First-timers act (White) instead of reacting — one less thing to
                # process while they're still learning the voice interface.
                user_color = "white" if is_new_user else random.choice(["white", "black"])
                if user_color == "white":
                    white_phone = phone_clean
                    black_phone = None
                    white_player = "You"
                    black_player = bot_name
                else:
                    white_phone = None
                    black_phone = phone_clean
                    white_player = bot_name
                    black_player = "You"

                game = Game(
                    id=str(uuid.uuid4()),
                    user_phone=phone_clean,
                    white_phone=white_phone,
                    black_phone=black_phone,
                    source="voice_bot",
                    bot_elo=bot_elo,
                    commentary_style=personality,
                    white_player=white_player,
                    black_player=black_player,
                    pgn="",
                    result="*",
                    player_color=user_color,
                    last_activity_at=datetime.now(timezone.utc).replace(tzinfo=None)
                )
                db.session.add(game)
                db.session.commit()

        _touch_call_log(phone_clean, game_id=game.id)

        user_color = game.player_color or "white"
        board = _board_from_pgn(game.pgn)
        
        is_start_of_game = (len(board.move_stack) == 0)
        confirm_msg = request.args.get("msg", "")

        if board.move_stack and board.is_game_over():
            return make_twiml_game_over_response(board, game, phone_clean)

        bot_color = chess.WHITE if user_color == "black" else chess.BLACK
        
        question = _pending_prompt(game, board, phone_clean)
        if question:
            intro = f"<Say>{_xml_escape(confirm_msg)}</Say>" if confirm_msg else ""
            return make_twiml_response(intro + question)

        bot_played_san = None
        bot_commentary = ""
        if game.source == "voice_bot" and board.turn == bot_color:
            ai_move = _think(board, game.bot_elo or 1500)
            if not ai_move:
                return make_twiml_response("<Say>Sorry, I can't work out my move right now. Your game is saved. "
                                           "Please call back a little later. Goodbye.</Say><Hangup/>")
            with _live_games():
                if not _still_at(game, board):  # another request was faster
                    return make_twiml_response("<Redirect>/api/voice?resume=1</Redirect>")
                bot_played_san = board.san(ai_move)
                board.push(ai_move)
                _save_pgn(game, board)
                db.session.commit()

            if board.is_game_over():
                return make_twiml_game_over_response(board, game, phone_clean,
                                                     prefix=f"I play {_san_to_speech(bot_played_san)}.")
            bot_commentary = _thara_comment(board, game.commentary_style)

        if is_start_of_game and confirm_msg and not bot_played_san:
            msg = f"{confirm_msg} What is your first move?"
        elif is_start_of_game:
            if _games_played(phone_clean) <= 1:
                greeting = ("Let's play! To make a move, just say it — like, pawn to e 4, or, knight f 3. "
                            "Say help anytime, or press 1 to resign, 2 to offer a draw, 3 to take back a move.")
            else:
                greeting = "Let's play!"

            opponent_name = game.black_player if user_color == "white" else game.white_player
            if user_color == "white":
                msg = f"{greeting} You are playing White against {opponent_name}. What is your first move?"
            else:
                if bot_played_san:
                    bot_move_speech = _san_to_speech(bot_played_san)
                    msg = f"{greeting} You are playing Black against {opponent_name}. I play {bot_move_speech}. What is your first move?"
                else:
                    msg = f"{greeting} You are playing Black against {opponent_name}. What is your first move?"
        else:
            if bot_played_san:
                # The comment comes first, so that her move is the last thing the caller hears.
                msg = f"{bot_commentary} I play {_san_to_speech(bot_played_san)}.".strip()
            elif resuming:
                msg = f"This is your game against {game.black_player if user_color == 'white' else game.white_player}."
                if board.move_stack:
                    msg += f" My last move was {_last_move_to_speech(board)}."
            else:
                msg = ""

            if confirm_msg:
                if msg:
                    msg = f"{confirm_msg} {msg} What is your move?"
                else:
                    msg = f"{confirm_msg} What is your move?"
            else:
                if msg:
                    msg = f"{msg} What is your move?"
                else:
                    msg = "It is your turn. What is your move?"

        use_streaming = os.environ.get("TWILIO_USE_LOCAL_WHISPER", "false").lower() == "true"
        if use_streaming and not request.is_web_call:
            call_sid = request.call_sid
            stream_token = _make_stream_token(call_sid)
            stream_url = (
                BASE_URL.replace("https://", "wss://").replace("http://", "ws://")
                + "/api/voice/stream?t=" + urllib.parse.quote(stream_token)
            )
            twiml = f"""
            <Say>{_xml_escape(msg)}</Say>
            <Connect>
                <Stream url="{stream_url}" />
            </Connect>
            """
        else:
            twiml = f"""
            <Say>{_xml_escape(msg)}</Say>
            <Gather input="dtmf speech" numDigits="1" action="/api/voice/process_move" timeout="5" speechTimeout="auto" hints="{CHESS_VOCABULARY_HINTS}">
                <Say>Speak your move.</Say>
            </Gather>
            <Redirect>/api/voice</Redirect>
            """
        return make_twiml_response(twiml)


def _say_and_continue(message):
    """Return to the main prompt, which speaks `message` first."""
    return make_twiml_response(f"<Redirect>/api/voice?msg={urllib.parse.quote(message)}</Redirect>")


def _clear_pending(game):
    game.pending_confirmation_uci = None
    game.pending_promotion_uci = None
    game.pending_ambiguous_moves = None


def _pending_moves(game, board, phone_clean):
    """(kind, legal moves) of the question this caller still has to answer.

    kind is "confirm", "promotion", "which", "hint" (no moves) or None. In a friend game the question
    belongs to whoever is to move, so the other player never sees it.
    """
    if game.source == "voice_pvp":
        turn_phone = game.white_phone if board.turn == chess.WHITE else game.black_phone
        if turn_phone != phone_clean:
            return None, []
    if game.pending_confirmation_uci == "hint":
        return "hint", []
    if game.pending_confirmation_uci:
        kind, ucis = "confirm", [game.pending_confirmation_uci]
    elif game.pending_promotion_uci:
        kind, ucis = "promotion", [game.pending_promotion_uci[:4] + p for p in "qrbn"]
    elif game.pending_ambiguous_moves:
        kind = "which"
        try:
            ucis = json.loads(game.pending_ambiguous_moves)
        except ValueError:
            ucis = []
    else:
        return None, []
    legal = {m.uci(): m for m in board.legal_moves}
    moves = [legal[u] for u in ucis if u in legal]
    return (kind, moves) if moves else (None, [])


def _pending_origins(moves):
    """Starting squares in menu order, one per piece."""
    return list(OrderedDict.fromkeys(chess.square_name(m.from_square) for m in moves))


def _pending_prompt(game, board, phone_clean, first=None):
    """TwiML for the open question, or None. `first` replaces its wording this once."""
    kind, moves = _pending_moves(game, board, phone_clean)
    heard = _heard_query(game, board, phone_clean)
    if not kind:
        return None
    question, reminder = _question_words(kind, board, moves)
    action = {"confirm": "confirm_move", "hint": "confirm_move", "promotion": "process_promotion", "which": "process_move"}[kind]
    return f"""
    <Say>{_xml_escape(first or question)}</Say>
    <Gather input="dtmf speech" numDigits="1" action="/api/voice/{action}{heard}" timeout="5" speechTimeout="auto" hints="{QUESTION_HINTS[kind]}">
        <Say>{_xml_escape(reminder)}</Say>
    </Gather>
    <Redirect>/api/voice{heard}</Redirect>
    """


QUESTION_HINTS = {"confirm": "yes, no, play, cancel, try again", "hint": "yes, no",
                  "promotion": "queen, rook, bishop, knight",
                  "which": CHESS_VOCABULARY_HINTS}


def _question_words(kind, board, moves):
    """(question, reminder) that settle which of these legal moves was meant, or whether a hint is wanted."""
    if kind == "hint":
        return "Would you like a hint?", "Press 1 or say yes for a hint, or say no."
    if kind == "confirm":
        return (f"I heard {_san_to_speech(board.san(moves[0]))}. Press 1 or say yes to play it, or say no to try again.",
                "Press 1 or say yes to play it, or say no to try again.")
    if kind == "promotion":
        return ("Your pawn reached the eighth rank. Which piece would you like? Say queen, rook, bishop, or knight.",
                "Say queen, rook, bishop, or knight. Or press 1 for queen, 2 for rook, 3 for bishop, 4 for knight.")
    origins = _pending_origins(moves)
    names = [chess.piece_name(board.piece_type_at(chess.parse_square(sq))) for sq in origins]
    spoken = [f"{sq[0]} {sq[1]}" for sq in origins]
    if len(set(names)) == 1:
        question = f"Which {names[0]}? The one on " + " or the one on ".join(spoken) + "?"
    else:
        question = "Which piece? " + " or ".join(f"the {n} on {sq}" for n, sq in zip(names, spoken)) + "?"
    return question, f"Say the starting square, like {' or '.join(origins[:2])}."


def _play_move(game, board, move, phone_clean):
    """Play a legal move for the caller, save it and say so."""
    with _live_games():
        if game.source == "voice_bot" and not _still_at(game, board):
            return make_twiml_response("<Redirect>/api/voice?resume=1</Redirect>")
        played = _san_to_speech(board.san(move))
        board.push(move)
        _clear_pending(game)
        heard = _heard()
        if game.source == "voice_bot":
            game.draw_offered_by = None  # a new position: Thara may think about a draw again
        elif heard and heard.offer and _offer_from_friend(game, phone_clean):
            game.draw_offered_by = None  # playing on declines the offer, but only one they have heard

        if board.is_game_over():
            reply = make_twiml_game_over_response(board, game, phone_clean, prefix=f"Ok, you played {played}.")
            _bump_call_stats(moves=1)
            return reply

        _save_pgn(game, board)
        db.session.commit()
        _bump_call_stats(moves=1)
        if game.source == "voice_pvp":
            return _friend_say(game, board, phone_clean, f"Ok, you played {played}.")
        return _say_and_continue(f"Ok, you played {played}.")


def _follow_interpretation(game, board, phone_clean, reading):
    """Play the move, or open the question that settles which move was meant."""
    if reading.kind == "play":
        return _play_move(game, board, reading.moves[0], phone_clean)
    _clear_pending(game)
    if reading.kind == "confirm":
        game.pending_confirmation_uci = reading.moves[0].uci()
    elif reading.kind == "promotion":
        game.pending_promotion_uci = reading.moves[0].uci()[:4]
    else:
        game.pending_ambiguous_moves = json.dumps([m.uci() for m in reading.moves])
    db.session.commit()
    if reading.kind == "confirm":
        _bump_call_stats(confirms=1)
    return make_twiml_response(_pending_prompt(game, board, phone_clean))


def _did_you_mean(board, move):
    return (f"Did you mean {commentary.say_move(board, move)}? "
            "Press 1 or say yes to play it, or say no to try again.")


def _wants_hint(digits, speech):
    """True, False or None (unclear) for the answer to "Would you like a hint?"."""
    if digits:
        return {"1": True, "2": False}.get(digits)
    # "play" means yes to a move, but not here
    return speech_moves.yes_no(re.sub(r"\bplay\b", "", speech.lower()), extra_yes=("ok", "okay", "please"))


def _settle_question(kind, pending, board, digits, speech):
    """(reading if they changed their mind, the moves they chose, refused) for the answer to an open question."""
    chosen, refused = [], False
    if digits:
        if kind == "confirm":
            chosen, refused = (pending if digits == "1" else []), digits == "2"
        elif kind == "promotion":
            piece = {"1": "q", "2": "r", "3": "b", "4": "n"}.get(digits)
            chosen = [m for m in pending if m.uci()[4] == piece]
        else:
            origins = _pending_origins(pending)
            if digits.isdigit() and 1 <= int(digits) <= len(origins):
                chosen = [m for m in pending if chess.square_name(m.from_square) == origins[int(digits) - 1]]
    else:
        reading = speech_moves.interpret(speech, board)
        repeats = bool(reading.moves) and all(m in pending for m in reading.moves)
        if reading.moves and not repeats:
            return reading, [], False
        if kind == "confirm":
            answer = speech_moves.yes_no(speech)
            refused = answer is False
            if answer or (answer is None and reading.kind == "play"):
                chosen = pending
        elif kind == "promotion":
            piece = speech_moves.promotion_piece(speech)
            chosen = [m for m in pending if piece and m.uci()[4] == piece]
        elif not speech_moves.is_negative(speech):
            named = speech_moves.squares(speech)
            if len(named) == 1:
                chosen = [m for m in pending if chess.square_name(m.from_square) == named[0]]
            elif not named:
                files = [t.value for t in speech_moves.tokenize(speech) if t.kind == "file"]
                chosen = [m for m in pending if len(files) == 1 and chess.square_name(m.from_square)[0] == files[0]]
                if len(_pending_origins(chosen)) > 1:
                    chosen = []
    return None, chosen, refused


def _answer_open_question(game, board, phone_clean, digits, speech):
    """Use a key press or answer to settle the open question; None if there is none.

    The question owns every key until it is settled, so a late "1 for yes" can
    never fall through to "1 for resign".
    """
    kind, pending = _pending_moves(game, board, phone_clean)
    if not kind:
        return None
    ask_again = _pending_prompt(game, board, phone_clean)

    if kind == "hint":
        reading = speech_moves.interpret(speech, board)
        if reading.moves:
            return _follow_interpretation(game, board, phone_clean, reading)
        wanted = _wants_hint(digits, speech)
        if wanted is not None:
            _clear_pending(game)
            db.session.commit()
            request.turn_result = "command"
            return _say_and_continue(_answer_board_question(game, board, phone_clean, "hint") if wanted else "Okay.")
        _bump_call_stats(retries=1)
        return make_twiml_response("<Say>Sorry, I didn't catch that.</Say>" + ask_again)

    changed, chosen, refused = _settle_question(kind, pending, board, digits, speech)
    if changed:
        return _follow_interpretation(game, board, phone_clean, changed)
    if refused:
        _clear_pending(game)
        db.session.commit()
        _bump_call_stats(retries=1)
        again = _heard_query(game, board, phone_clean)
        return make_twiml_response(f"<Say>Okay, let's try again.</Say><Redirect>/api/voice{again}</Redirect>")
    if len(chosen) == 1:
        return _play_move(game, board, chosen[0], phone_clean)
    if chosen:  # the chosen pawn promotes
        return _follow_interpretation(game, board, phone_clean, speech_moves.Interpretation("promotion", chosen))
    _bump_call_stats(retries=1)
    return make_twiml_response("<Say>Sorry, I didn't catch that.</Say>" + ask_again)


@app.route("/api/voice/calibrate", methods=["GET", "POST"])
@voice_caller
def voice_calibrate():
    """First-call strength calibration: seed Elo at 800/1200/1600 instead of a
    flat 1000. Only ever seeds before the first game — never clobbers a real rating."""
    phone_clean = request.caller_phone

    digits = request.values.get("Digits", "").strip()
    speech = request.values.get("SpeechResult", "").strip().lower()

    seed, label = None, None
    if digits == "1" or "new" in speech or "beginner" in speech or "never played" in speech:
        seed, label = 800, "welcome to the game"
    elif digits == "2" or "casual" in speech:
        seed, label = 1200, "a casual player"
    elif digits == "3" or "rated" in speech or "experienced" in speech or "tournament" in speech:
        seed, label = 1600, "a rated player"

    with app.app_context():
        _touch_call_log(phone_clean)
        if seed:
            user = db.session.get(User, phone_clean)
            if not user:
                user = User(phone_number=phone_clean)
                db.session.add(user)
            if _games_played(phone_clean) == 0:
                user.elo = seed
            db.session.commit()
            if seed == 800 and not user.lessons_done:
                return _menu_prompt("Great, welcome to the game. Would you like a short lesson first, or shall we play?",
                                    after="new")
            return make_twiml_response(
                f"<Say>Great, {_xml_escape(label)}.</Say><Redirect>/api/voice?calibrated=1</Redirect>"
            )

    return make_twiml_response(
        "<Say>No problem, we'll start balanced.</Say><Redirect>/api/voice?calibrated=skip</Redirect>"
    )


def _answer_board_question(game, board, phone_clean, speech):
    """The answer if the caller asked about the position, for help or for a hint; else None."""
    intent_clean = speech.lower().replace(".", "").replace(",", "").replace("-", "")
    # 1. Caller's pieces
    if any(k in intent_clean for k in ("repeat", "position", "read the board", "my pieces")):
        caller_color = chess.WHITE if _caller_color(game, phone_clean) == "white" else chess.BLACK
        pieces_str = _pieces_to_speech(board, caller_color)
        res_speech = f"Your pieces: {pieces_str}."
        return res_speech

    # 2. Opponent's pieces
    if any(k in intent_clean for k in ("opponent pieces", "opponents pieces", "opponent's pieces", "your pieces")):
        other_color = chess.BLACK if _caller_color(game, phone_clean) == "white" else chess.WHITE
        pieces_str = _pieces_to_speech(board, other_color)
        res_speech = f"Opponent's pieces: {pieces_str}."
        return res_speech

    # 3. Square query (requires interrogative "what" or "which" and a square to avoid move hijacking)
    if "what" in intent_clean or "which" in intent_clean or "whats" in intent_clean:
        named = speech_moves.squares(speech)
        if named:
            sq = named[0]
            res_speech = _square_query_to_speech(board, sq)
            return res_speech

    # 4. Their last move, explained. Not in friend games, where it would be engine help.
    # Until Thara has answered a move there is nothing to explain yet.
    if game.source == "voice_bot" and re.search(r"\b(explain|why)\b", intent_clean):
        if (board.turn == chess.WHITE) != (_caller_color(game, phone_clean) == "white"):
            return None
        return _explain_last_move(board)

    # 5. Last move
    if any(k in intent_clean for k in ("last move", "previous move", "what did you play", "what did you move")):
        res_speech = _last_move_to_speech(board)
        if board.move_stack:
            temp = board.copy()
            temp.pop()
            player_name = "White" if temp.turn == chess.WHITE else "Black"
            res_speech = f"Last move: {player_name} played {res_speech}."
        return res_speech

    # 6. Game status / material count difference
    if any(k in intent_clean for k in ("whose turn", "status", "score", "material", "who to move")):
        res_speech = _game_status_to_speech(board, _caller_color(game, phone_clean))
        return res_speech

    # 7. Spoken help menu
    if any(k in intent_clean for k in ("help", "commands", "what can i say", "what commands")):
        res_speech = "You can say a move like, knight to f3, or castle. You can also ask, repeat position, what's on e4, last move, whose turn, or say hint, resign, draw, or takeback."
        if game.source == "voice_pvp":
            res_speech = "You can say a move like, knight to f3, or castle. You can also ask, repeat position, what's on e4, last move, or whose turn, or say resign, or offer a draw."
        return res_speech

    # 8. Something else to do on this call
    if game.source == "voice_bot" and _wanted(speech) in ("puzzle", "lesson"):
        return "Let's finish this game first. Or, to end it, say: I resign."

    # 9. Engine hint — the forgiveness feature (bot games only, 3 per game)
    if any(k in intent_clean for k in ("hint", "suggest a move", "what would you play", "what should i play", "help me out")):
        if game.pending_confirmation_uci == "hint":  # asked for in full while she was offering one
            _clear_pending(game)
            db.session.commit()
        if game.source != "voice_bot":
            res_speech = "Hints are only available in games against me, not against another player."
        elif (game.hints_used or 0) >= 3:
            res_speech = "You've used all three hints for this game. You've got this — trust your calculation."
        else:
            hint_san = None
            sf_path = find_stockfish()
            if sf_path:
                try:
                    with chess.engine.SimpleEngine.popen_uci(sf_path) as engine:
                        hint_res = engine.play(board, chess.engine.Limit(time=0.2))
                        if hint_res.move:
                            hint_san = board.san(hint_res.move)
                except Exception as e:
                    print(f"Hint engine error: {e}")
            if hint_san:
                game.hints_used = (game.hints_used or 0) + 1
                db.session.commit()
                left = 3 - game.hints_used
                plural = "hints" if left != 1 else "hint"
                res_speech = f"I would consider {_san_to_speech(hint_san)}. You have {left} {plural} left."
            else:
                res_speech = "Sorry, I can't calculate a hint right now. Trust your instincts."
        return res_speech
    return None


EXACT_WORDS = {"resign": "To resign, say: I resign.",
               "draw": "To offer a draw, say: offer a draw.",
               "takeback": "To undo your last move, say: take back."}
AGENT_LOST = "Sorry, I didn't catch that. Say help to hear what you can do."
# What the agent chose, as words the rules know. Never words that end a game or change a move.
AGENT_WORDS = {"last_move": "last move", "turn": "whose turn", "help": "help", "explain": "explain",
               "puzzle": "puzzle", "lesson": "lesson", "hint": "hint"}


def _agent_in_game(game, board, phone_clean, speech):
    """Let the AI say what the caller wants in a game against Thara, and do that. None if it can't.

    It is asked without the live-games lock, so the game is checked again afterwards.
    """
    choice = agent.choose(speech, "game", agent.GAME, request.call_sid)
    if not choice:
        return None
    with _live_games():
        if not _still_at(game, board) or _pending_moves(game, board, phone_clean)[0]:
            return make_twiml_response("<Redirect>/api/voice?resume=1</Redirect>")
        if choice.action == "move":
            move = agent.one_move(choice.detail, board)
            if not move:
                return None
            _clear_pending(game)
            game.pending_confirmation_uci = move.uci()
            db.session.commit()
            _bump_call_stats(confirms=1)
            return make_twiml_response(_pending_prompt(game, board, phone_clean, first=_did_you_mean(board, move)))
        if choice.action == "hint" and (game.hints_used or 0) < 3:
            _clear_pending(game)
            game.pending_confirmation_uci = "hint"
            db.session.commit()
            request.turn_result = "command"
            return make_twiml_response(_pending_prompt(game, board, phone_clean))

    if choice.action == "again":
        _bump_call_stats(retries=1)
        return _say_and_continue(AGENT_LOST)
    request.turn_result = "command"
    if choice.action in EXACT_WORDS:
        return _say_and_continue(EXACT_WORDS[choice.action])
    if choice.action == "read":
        words = ("my pieces", "your pieces")
    elif choice.action == "square":
        words = (f"what's on {choice.detail}",)
    else:
        words = (AGENT_WORDS[choice.action],)
    return _say_and_continue(" ".join(_answer_board_question(game, board, phone_clean, w) for w in words))


@app.route("/api/voice/process_move", methods=["GET", "POST"])
@voice_caller
def process_voice_move():
    phone_clean = request.caller_phone

    digits = request.values.get("Digits", "").strip()
    digit_commands = {"1": "resign", "2": "draw", "3": "takeback"}
    speech = ""
    if not digits:
        speech = request.values.get("SpeechResult", "").strip()
        if not speech:
            _bump_call_stats(retries=1)
            request.turn_result = "silence"
            again = f"?heard={request.args['heard']}" if _heard() else ""
            return make_twiml_response(f"<Say>I didn't hear anything. Let's try again.</Say><Redirect>/api/voice{again}</Redirect>")

    with app.app_context():
        _touch_call_log(phone_clean)

        with _live_games():
            game = find_active_live_game(phone_clean)
            if game and game.source == "voice_pvp":
                return _friend_reply(game, phone_clean, digits, speech)
        if _heard():  # their friend game has just ended; /api/voice tells them how
            return make_twiml_response("<Redirect>/api/voice</Redirect>")
        if not game:
            return make_twiml_response("<Say>No active game found. Let's start over.</Say><Redirect>/api/voice</Redirect>")

        board = _board_from_pgn(game.pgn)

        if not digits:
            answer = _answer_board_question(game, board, phone_clean, speech)
            if answer:
                return _say_and_continue(answer)

        command, certain = speech_moves.command(speech) if speech else (None, False)
        if command:
            request.turn_result = "command"

        # An open question comes before keys and moves; only a plain command overrides it.
        if not (command and certain):
            answer = _answer_open_question(game, board, phone_clean, digits, speech)
            if answer:
                return answer

        if digits:
            command, certain = digit_commands.get(digits), True
            if not command:
                return make_twiml_response("<Say>Invalid key. Press 1 to resign, 2 for a draw, or 3 for a takeback.</Say><Redirect>/api/voice</Redirect>")

        if command and not certain:
            heard = "" if command == "takeback" else f"I heard the word {command}. "
            return _say_and_continue(heard + EXACT_WORDS[command])

        if command == "resign":
            result = "0-1" if _caller_color(game, phone_clean) == "white" else "1-0"
            return _end_game_for_caller(game, board, result, "resignation", phone_clean,
                                        "You resigned. The game is over.", "You resigned.")

        if board.turn != (chess.WHITE if _caller_color(game, phone_clean) == "white" else chess.BLACK):
            # Their last move was saved but Thara has not answered yet, e.g. a lost reply.
            return make_twiml_response("<Redirect>/api/voice</Redirect>")

        if command == "draw":
            return _offer_thara_a_draw(game, board, phone_clean)

        if command == "takeback":
            position = board.copy()
            plies_to_undo = min(2, len(board.move_stack))
            for _ in range(plies_to_undo):
                board.pop()
            with _live_games():
                if not _still_at(game, position):
                    return make_twiml_response("<Redirect>/api/voice?resume=1</Redirect>")
                _save_pgn(game, board)
                _clear_pending(game)
                game.draw_offered_by = None
                db.session.commit()
            return _say_and_continue("Move taken back.")

        reading = speech_moves.interpret(speech, board)
        if reading.moves:
            return _follow_interpretation(game, board, phone_clean, reading)
        if reading.kind == "unknown":
            answer = _agent_in_game(game, board, phone_clean, speech)
            if answer:
                return answer

        _bump_call_stats(retries=1)
        if len(speech.split()) > 6:  # talk in the room rather than a move
            say_msg = "Sorry, I didn't hear a move. Let's try again."
        else:
            say_msg = f"Sorry, {speech} is not a legal move. Let's try again."
        return make_twiml_response(f"<Say>{_xml_escape(say_msg)}</Say><Redirect>/api/voice</Redirect>")


@app.route("/api/voice/process_promotion", methods=["POST"])
@app.route("/api/voice/confirm_move", methods=["POST"])
@voice_caller
def voice_answer_question():
    """Answers to "Which piece would you like?" and "I heard ..., yes or no?".

    The open question is stored on the game, so the shared handler settles it. If it
    is already gone, stop here: this key press must not be read as a command.
    """
    phone_clean = request.caller_phone
    with _live_games():
        game = find_active_live_game(phone_clean)
        open_question = game and _pending_moves(game, _board_from_pgn(game.pgn), phone_clean)[0]
        if not open_question and _heard():
            return make_twiml_response("<Redirect>/api/voice</Redirect>")
    if not open_question:
        return make_twiml_response("<Say>Sorry, I couldn't find your pending move. Let's try again.</Say><Redirect>/api/voice</Redirect>")
    return process_voice_move()


# ── Puzzles and lessons by phone ──
# A caller without an open game chooses what to do. The row in Practice holds the puzzle or lesson;
# every answer address carries its step, so a repeated request can't count twice.
_library = puzzles.load()
PRACTICE_QUIET_SECONDS = 30
PRACTICE_QUIET_MAX = 3       # quiet spells in a row, then the call ends
PRACTICE_RESUME_HOURS = 1    # after a dropped call it is offered again for this long
PRACTICE_HINTS = "hint, repeat, show me the answer, skip, stop, stalemate, " + CHESS_VOCABULARY_HINTS
GOODBYE = "<Say>Thank you for playing ChessNow. Goodbye.</Say><Hangup/>"


def _wanted(speech):
    """"game", "puzzle" or "lesson" if the caller asked for one, "none" if they declined it, else None."""
    words = re.sub(r"[^a-z' ]", " ", speech.lower().replace("\u2019", "'")).split()
    for item, names in (("puzzle", ("puzzle", "puzzles")), ("lesson", ("lesson", "lessons", "learn")),
                        ("game", ("game", "games"))):
        at = next((i for i, w in enumerate(words) if w in names), None)
        if at is None:
            continue
        # "no, a puzzle" asks for one; "no more puzzles" and "I don't want a puzzle" do not
        if {"don't", "dont", "not", "never", "stop"} & set(words[:at]) or words[at - 1:at] == ["no"] \
                or "no more" in " ".join(words[:at]) or "no other" in " ".join(words[:at]):
            return "none"
        return item
    return None


def _choices():
    return ["game"] + (["puzzle"] if _library else []) + ["lesson"]


def _choice_question():
    choices = _choices()
    names, keys = [f"a {c}" for c in choices], [str(i + 1) for i in range(len(choices))]
    return (f"Would you like {', '.join(names[:-1])} or {names[-1]}? Press {', '.join(keys[:-1])} or {keys[-1]}.")


def _menu_prompt(question, after="", asked=0):
    """Ask what to do next. `after` says what the answer "yes" means."""
    query = f"after={after}&amp;asked={asked + 1}"
    quiet = {"": f"<Redirect>/api/voice/menu?{query}</Redirect>", "resume": "<Redirect>/api/voice/practice</Redirect>",
             "new": "<Redirect>/api/voice?calibrated=1</Redirect>"}
    silence = quiet.get(after, GOODBYE)
    return make_twiml_response(f"""
    <Gather input="dtmf speech" numDigits="1" action="/api/voice/menu?{query}" timeout="6" speechTimeout="auto" hints="game, puzzle, lesson, play, yes, no, another one">
        <Say>{_xml_escape(question)}</Say>
    </Gather>
    {silence}
    """)


def _first_question(phone_clean, is_new):
    """What a caller without an open game hears first."""
    row = db.session.get(Practice, phone_clean)
    fresh = _now() - timedelta(hours=PRACTICE_RESUME_HOURS)
    unfinished = row and not row.result and row.updated_at > fresh and _practice_exists(row)
    if unfinished and row.call_sid == request.call_sid and "resume" in request.values:
        return make_twiml_response("<Redirect>/api/voice/practice</Redirect>")  # the page lost the connection
    if unfinished and row.call_sid != request.call_sid:
        return _menu_prompt(f"Welcome back! Shall we go on with your {row.kind}?", after="resume")
    welcome = ""
    if "back" not in request.args:  # already on the line
        user = db.session.get(User, phone_clean)
        new = is_new and not (user and user.lessons_done) and not db.session.execute(select(PuzzleResult.caller).filter_by(caller=phone_clean)).first()
        welcome = "Welcome to ChessNow! I'm Thara, your chess companion." if new else "Welcome back!"
        if _is_guest(phone_clean):
            welcome += " Your number is hidden, so games are not rated and end with the call."
    return _menu_prompt(f"{welcome} {_choice_question()}".strip())


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@app.route("/api/voice/menu", methods=["POST"])
@voice_caller
def voice_menu():
    """The answer to "a game, a puzzle or a lesson?", also after one of them."""
    phone_clean = request.caller_phone
    digits = request.values.get("Digits", "").strip()
    speech = request.values.get("SpeechResult", "").strip()
    after = request.args.get("after", "")
    asked = request.args.get("asked", 1, type=int)
    _touch_call_log(phone_clean)

    # What "yes" means here
    offered = {"game": "game", "puzzle": "puzzle", "lesson": "lesson", "new": "lesson", "resume": "resume"}.get(after)
    row = db.session.get(Practice, phone_clean) if after in ("lesson", "resume") else None
    wanted = _wanted(speech)
    if after == "resume" and row and wanted == row.kind:
        wanted = "resume"
    if digits and after in ("puzzle", "lesson", "new", "resume"):
        wanted = {"1": offered, "2": "none"}.get(digits)
    elif digits:
        wanted = dict(zip("123", _choices())).get(digits)
    elif after == "new" and not wanted and "play" in speech.lower():
        wanted = "game"
    elif speech and not wanted:
        answer = speech_moves.yes_no(speech, extra_yes=("again", "another", "ok", "okay", "please", "continue"))
        if answer is not None and (after or not answer):
            wanted = offered if answer else "none"
        elif re.search(r"\bplay\b", speech, re.IGNORECASE):
            wanted = "game"
        elif {"stop", "goodbye", "bye", "quit"} & set(speech.lower().strip(".!").split()):
            wanted = "none"

    if wanted == "resume":
        return make_twiml_response("<Redirect>/api/voice/practice</Redirect>")
    if wanted == "lesson":
        follows = int(row.item) + 1 if after == "lesson" and row and row.kind == "lesson" else None
        return _new_lesson(phone_clean, lessons.asked_for(speech) or follows)
    if wanted == "puzzle" and _library:
        return _new_puzzle(phone_clean)
    if wanted == "puzzle":
        return _menu_prompt("Sorry, I can't find my puzzles right now. Would you like to play a game?", after="game")
    if after == "new" and wanted in ("game", "none"):  # their strength is known already
        return make_twiml_response("<Redirect>/api/voice?calibrated=1</Redirect>")
    if wanted == "game":
        return _new_game(phone_clean)
    if wanted == "none" and after == "resume":
        with _live_games():
            _forget_practice(Practice.caller == phone_clean)
            db.session.commit()
        return make_twiml_response("<Redirect>/api/voice?back=1</Redirect>")
    if wanted == "none" and after in ("puzzle", "lesson"):
        return make_twiml_response("<Say>Okay.</Say><Redirect>/api/voice?back=1</Redirect>")
    if wanted == "none":
        return make_twiml_response(GOODBYE)

    # Nothing, or nothing I understood
    if asked >= 2:
        if after == "new":
            return make_twiml_response("<Redirect>/api/voice?calibrated=1</Redirect>")
        return make_twiml_response(GOODBYE) if after else _new_game(phone_clean)
    sorry = "Sorry, I didn't catch that. " if speech or digits else ""
    if speech or digits:
        _bump_call_stats(retries=1)
    question = {"puzzle": "Say yes for another puzzle, or no to stop.",
                "lesson": "Say yes for the next lesson, or no to stop.",
                "new": "Say lesson, or say play.",
                "game": "Say yes for a game, or no to stop.",
                "resume": f"Say yes to go on with your {row.kind if row else 'puzzle'}, or no to stop."}.get(after, _choice_question())
    return _menu_prompt(sorry + question, after=after, asked=asked)


def _new_game(phone_clean):
    """Start a game against Thara, unless a friend's challenge has come in."""
    with _live_games():
        game = find_active_live_game(phone_clean)
        if game and game.source == "voice_bot":
            _abort_game(game)
            db.session.commit()
        if game and game.source == "voice_pvp":
            return make_twiml_response("<Redirect>/api/voice</Redirect>")
    return make_twiml_response("<Redirect>/api/voice?start=game</Redirect>")


def _forget_practice(*of_caller):
    """Delete practice rows. Takes a filter for Practice and, if given, one for PuzzleResult."""
    for model, which in zip((Practice, PuzzleResult), of_caller):
        db.session.execute(db.delete(model).where(which))


def _caller_user(phone_clean):
    user = db.session.get(User, phone_clean)
    if not user:
        user = User(phone_number=phone_clean)
        db.session.add(user)
    return user


def _practice_exists(row):
    if row.kind == "lesson":
        return row.item.isdigit() and 1 <= int(row.item) <= len(lessons.LESSONS) \
            and (row.result or row.ply < len(lessons.LESSONS[int(row.item) - 1].steps))
    return row.item in _library


def _start_practice(phone_clean, kind, item):
    """Replace the caller's puzzle or lesson. Needs the live-games lock."""
    row = db.session.get(Practice, phone_clean)
    # An address from an earlier one must not fit this one
    step = row.step + 1 if row else random.randrange(1, 10**6)
    if row:
        db.session.delete(row)
        db.session.flush()
    row = Practice(caller=phone_clean, call_sid=request.call_sid, kind=kind, item=item, ply=0,
                   step=step, wrong=0, hints=0, updated_at=_now())
    db.session.add(row)
    db.session.commit()
    return row


def _new_puzzle(phone_clean, before="Here is a puzzle.", theme=None):
    """Read out the next puzzle at the caller's level, if possible one with this theme."""
    with _live_games():
        # Hidden callers whose "call ended" message never came
        old = _now() - timedelta(days=1)
        _forget_practice(and_(Practice.caller.like("guest#_%", escape="#"), Practice.updated_at < old),
                         and_(PuzzleResult.caller.like("guest#_%", escape="#"), PuzzleResult.created_at < old))
        user = _caller_user(phone_clean)
        if user.puzzle_level is None:
            user.puzzle_level = puzzles.start_level(user.elo)
        seen = set(db.session.execute(select(PuzzleResult.puzzle_id).filter_by(caller=phone_clean)).scalars())
        themed = {i: p for i, p in _library.items() if theme in p.themes and i not in seen} if theme else {}
        puzzle = puzzles.choose(themed or _library, user.puzzle_level, seen)
        row = _start_practice(phone_clean, "puzzle", puzzle.id)
        first = not seen
        say = f"{before} {_puzzle_position(row)}"
        if first:
            say += " You can say hint, repeat, or stop."
        return _practice_say(row, say)


def _puzzle_position(row):
    puzzle = _library[row.item]
    board = puzzles.position(puzzle, row.ply)
    you = "White" if board.turn == chess.WHITE else "Black"
    check = ", and you are in check" if board.is_check() else ""
    return (f"White has: {_pieces_to_speech(board, chess.WHITE)}. Black has: {_pieces_to_speech(board, chess.BLACK)}. "
            f"You are {you}{check}. Find the best move. Take your time.")


def _practice_say(row, message, quiet=0, first=None):
    """Speak, then wait for the next answer. After a finished puzzle or lesson, offer the next.
    `first` replaces the wording of the open question this once."""
    if row.result and row.kind == "lesson":
        following = int(row.item) + 1
        if following > len(lessons.LESSONS):
            return _menu_prompt(f"{message} Would you like to play a game?".strip(), after="game")
        return _menu_prompt(f"{message} Shall we go on with lesson {following}, {lessons.LESSONS[following - 1].title}?".strip(),
                            after="lesson")
    if row.result:
        return _menu_prompt(f"{message} Another one?".strip(), after="puzzle")
    hints = PRACTICE_HINTS
    if row.question:
        kind, ucis = json.loads(row.question)
        moves = [chess.Move.from_uci(u) for u in ucis]
        question, reminder = _question_words(kind, _practice_board(row), moves)
        message, hints = (f"{message} {first or question}".strip() if not quiet else reminder), QUESTION_HINTS[kind]
    return make_twiml_response(f"""
    <Say>{_xml_escape(message)}</Say>
    <Gather input="dtmf speech" numDigits="1" action="/api/voice/practice/answer?step={row.step}" timeout="{PRACTICE_QUIET_SECONDS}" speechTimeout="auto" hints="{hints}"/>
    <Redirect>/api/voice/practice?quiet={quiet + 1}</Redirect>
    """)


def _practice_board(row):
    if row.kind == "lesson":
        fen = _lesson_step(row).fen
        return chess.Board(fen) if fen else None
    return puzzles.position(_library[row.item], row.ply)


def _practice_task(row):
    """The puzzle's position, or what the lesson asks now."""
    return _lesson_step(row).text if row.kind == "lesson" else _puzzle_position(row)


def _open_practice(phone_clean):
    """(the caller's puzzle or lesson, None), or (None, reply) if they have to go elsewhere first.
    Needs the live-games lock."""
    game = find_active_live_game(phone_clean)
    if game and game.source == "voice_pvp":
        board = _board_from_pgn(game.pgn)
        if (board.turn == chess.WHITE) == (_caller_color(game, phone_clean) == "white"):
            news = f"{_friend_name(game, phone_clean)} has moved." if board.move_stack else "A friend has challenged you."
            return None, make_twiml_response(
                f"<Say>{_xml_escape(news)} Let's go to your game.</Say><Redirect>/api/voice</Redirect>")
    row = db.session.get(Practice, phone_clean)
    if not row or not _practice_exists(row):
        return None, make_twiml_response("<Redirect>/api/voice?back=1</Redirect>")
    row.call_sid, row.updated_at = request.call_sid, _now()
    db.session.commit()
    return row, None


@app.route("/api/voice/practice", methods=["POST"])
@voice_caller
def voice_practice():
    """Say where the puzzle or lesson stands: after a pause, a dropped call or an error."""
    phone_clean = request.caller_phone
    quiet = request.args.get("quiet", 0, type=int)
    _touch_call_log(phone_clean)
    with _live_games():
        row, elsewhere = _open_practice(phone_clean)
        if elsewhere:
            return elsewhere
        if quiet >= PRACTICE_QUIET_MAX:
            return make_twiml_response(f"<Say>I'll keep your {row.kind} for an hour. Call back to go on. Goodbye.</Say><Hangup/>")
        if quiet:
            return _practice_say(row, "Still thinking? Say repeat, or hint, or take your time.", quiet)
        return _practice_say(row, "" if row.result else _practice_task(row))


@app.route("/api/voice/practice/answer", methods=["POST"])
@voice_caller
def voice_practice_answer():
    phone_clean = request.caller_phone
    digits = request.values.get("Digits", "").strip()
    speech = request.values.get("SpeechResult", "").strip()
    _touch_call_log(phone_clean)
    with _live_games():
        row, elsewhere = _open_practice(phone_clean)
        if elsewhere:
            return elsewhere
        if row.result or request.args.get("step", type=int) != row.step:  # a repeated request
            if row.result:
                return _practice_say(row, "")
            return _practice_say(row, _practice_task(row) if row.kind == "lesson" else "What is your move?")
        if not digits and not speech:
            request.turn_result = "silence"
            return _practice_say(row, "I didn't hear anything. Say your answer, or say repeat.")
        answer = _practice_judge(row, phone_clean, digits, speech)
        if answer:
            return answer
        kind, item, step = row.kind, row.item, row.step
        if kind == "puzzle":
            allowed = agent.PUZZLE
        else:
            allowed = agent.LESSON_MOVE if isinstance(_lesson_step(row), lessons.Move) else agent.LESSON_QUESTION

    # The rules found nothing. Ask the AI without the lock, then make sure nothing has changed.
    choice = agent.choose(speech, kind, allowed, request.call_sid)
    with _live_games():
        row, elsewhere = _open_practice(phone_clean)
        if elsewhere:
            return elsewhere
        if row.result or (row.kind, row.item, row.step) != (kind, item, step):
            return _practice_say(row, "" if row.result else _practice_task(row))
        answer = _agent_in_practice(row, phone_clean, choice) if choice else None
        if answer:
            return answer
        _bump_call_stats(retries=1)
        if choice and choice.action == "again":
            return _practice_say(row, AGENT_LOST)
        return _practice_say(row, "Sorry, I didn't catch that. Say repeat to hear it again, or say hint."
                             if row.kind == "lesson" else
                             "Sorry, I didn't catch that. Say a move, or say hint, repeat or stop.")


def _practice_judge(row, phone_clean, digits, speech):
    """The reply to an answer, or None if the rules don't understand it. Needs the live-games lock."""
    return (_lesson_answer if row.kind == "lesson" else _puzzle_answer)(row, phone_clean, digits, speech)


def _agent_in_practice(row, phone_clean, choice):
    """Do what the AI chose in a puzzle or lesson. None if that isn't possible. Needs the live-games lock."""
    board = _practice_board(row)
    if choice.action == "move":
        move = agent.one_move(choice.detail, board)
        if not move:
            return None
        row.step += 1
        row.question = json.dumps(["confirm", [move.uci()]])
        db.session.commit()
        _bump_call_stats(confirms=1)
        return _practice_say(row, "", first=_did_you_mean(board, move))
    if choice.action == "again":
        return None
    request.turn_result = "command"
    if choice.action == "hint":
        row.step += 1
        row.question = json.dumps(["hint", []])
        db.session.commit()
        return _practice_say(row, "")
    if choice.action == "last_move":
        last = f"The last move was {_last_move_to_speech(board)}." if board.move_stack else _last_move_to_speech(board)
        return _practice_say(row, f"{last} What is your move?")
    if choice.action == "turn":
        return _practice_say(row, f"It's your turn, and you are {'White' if board.turn else 'Black'}. What is your move?")
    words = {"read": "repeat", "square": f"what's on {choice.detail}"}.get(choice.action) or AGENT_WORDS[choice.action]
    return _practice_judge(row, phone_clean, "", words)


def _puzzle_command(speech):
    """What the caller asked for, if it was not a move."""
    words = set(re.sub(r"[^a-z ]", " ", speech.lower()).split())
    for name, any_of in (("hint", {"hint", "clue"}), ("show", {"answer", "solution", "show"}),
                         ("repeat", {"repeat", "position", "board"}), ("skip", {"skip", "next"}),
                         ("stop", {"stop", "menu", "quit", "exit", "goodbye", "bye"}), ("help", {"help", "commands"})):
        if words & any_of:
            return name
    if "give up" in speech.lower():
        return "show"
    return None


def _practice_settle(row, board, digits, speech):
    """Use an answer to settle "did you mean ...?" and the like. None if it was a command instead."""
    if not digits and _puzzle_command(speech):
        row.question = None
        return None
    kind, ucis = json.loads(row.question)
    if kind == "hint":
        reading = speech_moves.interpret(speech, board) if speech and board else None
        if reading and reading.moves:
            row.question = None
            return _practice_reading(row, board, reading)
        wanted = _wants_hint(digits, speech)
        if wanted is None:
            _bump_call_stats(retries=1)
            return _practice_say(row, "Sorry, I didn't catch that.")
        _puzzle_step(row)
        if wanted:
            return _practice_judge(row, row.caller, "", "hint")
        request.turn_result = "command"
        return _practice_say(row, "Okay. " + ("What is your move?" if row.kind == "puzzle" else _practice_task(row)))
    changed, chosen, refused = _settle_question(kind, [chess.Move.from_uci(u) for u in ucis], board, digits, speech)
    if changed:
        return _practice_reading(row, board, changed)
    if chosen:
        return _practice_reading(row, board, speech_moves.Interpretation("play" if len(chosen) == 1 else "promotion", chosen))
    _bump_call_stats(retries=1)
    if refused:
        _puzzle_step(row)
        return _practice_say(row, "Okay, let's try again. What is your move?")
    return _practice_say(row, "Sorry, I didn't catch that.")


def _puzzle_answer(row, phone_clean, digits, speech):
    """Act on one answer to a puzzle, or None if it wasn't understood. Needs the live-games lock."""
    puzzle = _library[row.item]
    board = _practice_board(row)

    if row.question:
        settled = _practice_settle(row, board, digits, speech)
        if settled:
            return settled
        command = _puzzle_command(speech)
    else:
        command = {"1": "repeat", "2": "hint", "3": "show", "4": "stop"}.get(digits) if digits else None
        if digits and not command:
            return _practice_say(row, "Press 1 to repeat, 2 for a hint, 3 for the answer, or 4 to stop.")

    if speech and not command:
        named = speech_moves.squares(speech)
        asks = {"what", "what's", "whats", "which"} & set(speech.lower().replace("\u2019", "'").split())
        if asks and named:
            request.turn_result = "command"
            return _practice_say(row, _square_query_to_speech(board, named[0]) + ". What is your move?")
        reading = speech_moves.interpret(speech, board)
        if reading.moves:
            return _practice_reading(row, board, reading)
        command = _puzzle_command(speech)
        if not command:
            wanted = _wanted(speech)
            if wanted in ("game", "none"):
                command = "stop"
            elif wanted == "puzzle":
                command = "skip"
            elif wanted == "lesson":
                return _new_lesson(phone_clean, lessons.asked_for(speech))
            elif reading.kind == "illegal":
                _bump_call_stats(retries=1)
                return _practice_say(row, "That isn't legal here. Try again.")
            else:
                return None

    request.turn_result = "command"
    if command == "repeat":
        db.session.commit()
        return _practice_say(row, _puzzle_position(row))
    if command == "help":
        db.session.commit()
        return _practice_say(row, "Say your move, like knight to f 3. You can also say: repeat, hint, show me the answer, "
                                  "next puzzle, what's on e 4, or stop.")
    if command == "skip":  # not finished, but it should not come straight back
        _record_puzzle(phone_clean, row.item, "skipped")
        return _new_puzzle(phone_clean)
    if command == "stop":
        db.session.delete(row)
        db.session.commit()
        return make_twiml_response("<Say>Okay.</Say><Redirect>/api/voice?back=1</Redirect>")

    best = chess.Move.from_uci(puzzle.moves[row.ply])
    if command == "hint":
        row.hints += 1
        _puzzle_step(row)
        piece = chess.piece_name(board.piece_type_at(best.from_square))
        if row.hints == 1:
            here = chess.square_name(best.from_square)
            return _practice_say(row, f"Look at your {piece} on {here}. What is your move?")
        return _practice_say(row, f"Move your {piece} to {chess.square_name(best.to_square)}. Say the whole move.")

    said = []  # show the answer
    for uci in puzzle.moves[row.ply:]:
        move = chess.Move.from_uci(uci)
        said.append(_san_to_speech(board.san(move)))
        board.push(move)
    answer = f"The answer is {said[0]}." + (f" Then {', then '.join(said[1:])}." if said[1:] else "")
    return _finish_puzzle(row, phone_clean, "shown", answer)


def _puzzle_step(row):
    row.step += 1
    row.question = None
    db.session.commit()


def _practice_reading(row, board, reading):
    """Judge a clear move; otherwise ask which one was meant."""
    if reading.kind == "play" and row.kind == "lesson":
        return _lesson_move(row, board, reading.moves[0])
    if reading.kind == "play":
        return _puzzle_move(row, _library[row.item], board, reading.moves[0], row.caller)
    row.step += 1
    row.question = json.dumps([reading.kind, [m.uci() for m in reading.moves]])
    db.session.commit()
    if reading.kind == "confirm":
        _bump_call_stats(confirms=1)
    return _practice_say(row, "")


def _puzzle_move(row, puzzle, board, move, phone_clean):
    request.turn_result = "played"
    played = _san_to_speech(board.san(move))
    if not puzzles.is_right(puzzle, row.ply, board, move):
        row.wrong += 1
        _puzzle_step(row)
        help_ = " Say hint if you would like some help." if row.wrong >= 2 else ""
        return _practice_say(row, f"{played} is not the best move. Try again.{help_}")
    if puzzles.is_last(puzzle, row.ply, board, move):
        return _finish_puzzle(row, phone_clean, "helped" if row.hints else "solved", f"Yes! {played}. Puzzle solved.")
    board.push(move)
    reply = chess.Move.from_uci(puzzle.moves[row.ply + 1])
    them = "White" if board.turn == chess.WHITE else "Black"
    answer = f"{them} plays {_san_to_speech(board.san(reply))}."
    row.ply += 2
    _puzzle_step(row)
    return _practice_say(row, f"Yes! {played}. {answer} What now?")


def _record_puzzle(phone_clean, puzzle_id, result):
    if not db.session.get(PuzzleResult, (phone_clean, puzzle_id)):
        db.session.add(PuzzleResult(caller=phone_clean, puzzle_id=puzzle_id, result=result))


def _finish_puzzle(row, phone_clean, result, message):
    row.result = result
    _record_puzzle(phone_clean, row.item, result)
    user = _caller_user(phone_clean)
    level = user.puzzle_level if user.puzzle_level is not None else puzzles.start_level(user.elo)
    user.puzzle_level = puzzles.next_level(level, result)
    _puzzle_step(row)
    return _practice_say(row, message)


# ── Lessons ──
PRAISE = ("Yes!", "Very good.", "Exactly.", "That's right.")


def _lesson_step(row):
    return lessons.LESSONS[int(row.item) - 1].steps[row.ply]


def _new_lesson(phone_clean, chosen=None):
    """Start this lesson, or the first one the caller hasn't done."""
    with _live_games():
        number = chosen or (_caller_user(phone_clean).lessons_done or 0) + 1
        if number > len(lessons.LESSONS):
            return _menu_prompt("You have finished all twelve lessons. To hear one again, say lesson and its number, "
                                "like lesson 3. " + _choice_question())
        lesson = lessons.LESSONS[number - 1]
        row = _start_practice(phone_clean, "lesson", str(number))
        help_ = " You can say repeat, hint or stop at any time." if number == 1 else ""
        return _practice_say(row, f"Lesson {number}: {lesson.title}. {lesson.intro}{help_} {lesson.steps[0].text}")


def _lesson_answer(row, phone_clean, digits, speech):
    """Act on one answer in a lesson, or None if it wasn't understood. Needs the live-games lock."""
    step, board = _lesson_step(row), _practice_board(row)
    is_move = isinstance(step, lessons.Move)
    if row.question:
        settled = _practice_settle(row, board, digits, speech)
        if settled:
            return settled

    command = {"1": "repeat", "2": "hint", "3": "show", "4": "stop"}.get(digits) if digits else None
    if digits and not command:
        return _practice_say(row, "Press 1 to repeat, 2 for a hint, 3 for the answer, or 4 to stop.")
    if speech:
        illegal = False
        if is_move:
            named = speech_moves.squares(speech)
            asks = {"what", "what's", "whats", "which"} & set(speech.lower().replace("\u2019", "'").split())
            if asks and named:
                request.turn_result = "command"
                return _practice_say(row, _square_query_to_speech(board, named[0]) + ". What is your move?")
            reading = speech_moves.interpret(speech, board)
            if reading.moves:
                return _practice_reading(row, board, reading)
            illegal = reading.kind == "illegal"
            if illegal and len(named) == 1 and not any(t.kind == "piece" for t in speech_moves.tokenize(speech)):
                # Only the square, which means a pawn. Here it is clear, so teach the full way to say it
                for uci in step.accept or ():
                    move = chess.Move.from_uci(uci)
                    if chess.square_name(move.to_square) == named[0]:
                        return _lesson_next(row, f"Yes! Next time, say the piece too: {_san_to_speech(board.san(move))}.")
        else:
            right = lessons.judge(step, speech)
            if right:
                request.turn_result = "played"
                return _lesson_next(row, f"{PRAISE[row.ply % len(PRAISE)]} {step.done}".strip())
            if right is False:
                return _lesson_wrong(row, "Not quite.")

        wanted = _wanted(speech)
        if wanted == "lesson":
            following = int(row.item) + 1 if "next" in speech.lower().split() else int(row.item)
            return _new_lesson(phone_clean, lessons.asked_for(speech) or following)
        if wanted == "puzzle" and _library:
            return _new_puzzle(phone_clean)
        command = "stop" if wanted in ("game", "none") else _puzzle_command(speech)
        if not command and illegal:
            return _lesson_wrong(row, "That isn't possible here.")
        if not command:
            return None

    request.turn_result = "command"
    if command == "stop":
        db.session.delete(row)
        db.session.commit()
        return make_twiml_response("<Say>Okay.</Say><Redirect>/api/voice?back=1</Redirect>")
    if command == "skip":
        return _lesson_next(row, "Okay.")
    if command == "show":
        return _lesson_next(row, f"The answer is {_lesson_solution(step, board)}.")
    db.session.commit()
    if command == "hint":
        return _practice_say(row, step.reminder)
    if command == "help":
        return _practice_say(row, "You can say: repeat, hint, show me the answer, skip, or stop. " + step.text)
    return _practice_say(row, step.text)


def _lesson_solution(step, board):
    if isinstance(step, lessons.Move):
        move = chess.Move.from_uci(step.accept[0]) if step.accept else next(iter(board.legal_moves))
        return _san_to_speech(board.san(move))
    if isinstance(step.accept, str):
        return " ".join(step.accept)
    return step.accept if isinstance(step.accept, int) else step.accept[0]


def _lesson_move(row, board, move):
    step = _lesson_step(row)
    played = _san_to_speech(board.san(move))
    if step.accept is not None and move.uci() not in step.accept:
        return _lesson_wrong(row, f"{played} is possible, but it's not what I asked for.")
    request.turn_result = "played"
    return _lesson_next(row, f"{PRAISE[row.ply % len(PRAISE)]} {played}. {step.done}".strip())


def _lesson_wrong(row, message):
    request.turn_result = "played"
    row.wrong += 1
    _puzzle_step(row)
    more = " Or say: show me the answer." if row.wrong >= 2 else ""
    return _practice_say(row, f"{message} {_lesson_step(row).reminder} Try again.{more}")


def _lesson_next(row, message):
    """Go on to the next try, or end the lesson."""
    number, lesson = int(row.item), lessons.LESSONS[int(row.item) - 1]
    row.ply += 1
    row.wrong = 0
    if row.ply < len(lesson.steps):
        _puzzle_step(row)
        return _practice_say(row, f"{message} {_lesson_step(row).text}")
    row.result = "done"
    user = _caller_user(row.caller)
    user.lessons_done = max(user.lessons_done or 0, number)
    _puzzle_step(row)
    if number < len(lessons.LESSONS):
        return _practice_say(row, f"{message} That was lesson {number}.")
    finished = f"{message} That was the last lesson. Well done!"
    if _library:
        return _new_puzzle(row.caller, f"{finished} Now try a real puzzle. It is checkmate in one move.", theme="mateIn1")
    return _practice_say(row, finished)


if __name__ == "__main__":
    print("\n♟  Chess Analyzer — Local Edition")
    print("─" * 42)
    # load_cache() is now called at the module level
    sf = find_stockfish()
    if sf:
        print(f"✅  Stockfish: {sf}")
    else:
        print("⚠️   Stockfish not found — install with: brew install stockfish")
    port = int(os.environ.get("PORT", 5174))
    print(f"\n🌐  http://0.0.0.0:{port}")
    print("─" * 42 + "\n")
    app.run(debug=False, host="0.0.0.0", port=port, threaded=True)
