from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timezone

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = "users"
    phone_number = db.Column(db.String(30), primary_key=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    elo = db.Column(db.Integer, default=1000)
    sms_opt_out = db.Column(db.Boolean, default=False)  # STOP replies / Twilio 21610
    puzzle_level = db.Column(db.Integer, nullable=True)  # difficulty of the next puzzle; None before the first
    lessons_done = db.Column(db.Integer, nullable=True)  # the highest lesson finished; None before the first
    
    # Relationship to games
    games = db.relationship("Game", backref="user", lazy=True, cascade="all, delete-orphan")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

class AuthSession(db.Model):
    """One website sign-in. Only a hash of its token is kept, so the table alone signs nobody in."""
    __tablename__ = "auth_sessions"
    token_hash = db.Column(db.String(64), primary_key=True)
    phone_number = db.Column(db.String(30), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    expires_at = db.Column(db.DateTime, nullable=False, index=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

class CallLog(db.Model):
    """One row per phone call, or per web call (call_type "web") — the raw material for retention metrics
    (repeat-caller rate, call duration, games per caller)."""
    __tablename__ = "call_logs"
    id = db.Column(db.String(36), primary_key=True)
    call_sid = db.Column(db.String(64), unique=True, nullable=False, index=True)
    phone_number = db.Column(db.String(30), nullable=True, index=True)
    started_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    ended_at = db.Column(db.DateTime, nullable=True)      # best-effort bump on every webhook; exact via status callback
    duration_seconds = db.Column(db.Integer, nullable=True)  # authoritative, from Twilio CallDuration
    game_id = db.Column(db.String(36), db.ForeignKey("games.id"), nullable=True)
    hangup_reason = db.Column(db.String(30), nullable=True)  # CallStatus at completion: completed|busy|failed|no-answer|canceled
    call_type = db.Column(db.String(30), nullable=True)     # "inbound" (phone) | "web"

    # Activation & ASR-health instrumentation (product-expansion-v2 item 3)
    first_call = db.Column(db.Boolean, default=False)       # this phone's first-ever call
    moves_played = db.Column(db.Integer, default=0)         # successful moves in this call
    speech_retries = db.Column(db.Integer, default=0)       # empty/unparseable/illegal inputs
    confirm_prompts = db.Column(db.Integer, default=0)      # low-confidence confirmation loops triggered
    first_move_at = db.Column(db.DateTime, nullable=True)   # when the first successful move landed

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class CallTurn(db.Model):
    """One exchange in a call: where it was and how it went. Never what was said, the
    move or the phone number. Deleted after 90 days."""
    __tablename__ = "call_turns"
    id = db.Column(db.String(36), primary_key=True)
    call_sid = db.Column(db.String(64), nullable=False, index=True)  # call_logs.call_sid
    created_at = db.Column(db.DateTime, nullable=False, index=True)
    step = db.Column(db.String(30), nullable=False)    # last part of the address: voice, process_move, ...
    result = db.Column(db.String(20), nullable=False)  # played | confirm | command | misheard | silence | error | other
    confidence = db.Column(db.Float, nullable=True)    # of Twilio's speech recognition
    server_ms = db.Column(db.Integer, nullable=False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class Practice(db.Model):
    """The puzzle or lesson a caller is working on. One row per caller; replaced by the next one."""
    __tablename__ = "practice"
    caller = db.Column(db.String(30), primary_key=True)
    call_sid = db.Column(db.String(64), nullable=False, default="")  # the call it was last used in
    kind = db.Column(db.String(10), nullable=False)      # puzzle | lesson
    item = db.Column(db.String(20), nullable=False)      # puzzle id, or the lesson's number
    ply = db.Column(db.Integer, nullable=False, default=0)    # puzzle: moves made, the opponent's included; lesson: tries finished
    step = db.Column(db.Integer, nullable=False, default=0)   # goes up with every answer that counted
    wrong = db.Column(db.Integer, nullable=False, default=0)
    hints = db.Column(db.Integer, nullable=False, default=0)
    question = db.Column(db.Text, nullable=True)         # JSON [kind, UCI moves], e.g. "did you mean ...?"
    result = db.Column(db.String(10), nullable=True)     # None while open, then solved | helped | shown | done
    updated_at = db.Column(db.DateTime, nullable=False, index=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class PuzzleResult(db.Model):
    """A puzzle this caller has finished, so that it doesn't come again."""
    __tablename__ = "puzzle_results"
    caller = db.Column(db.String(30), primary_key=True)
    puzzle_id = db.Column(db.String(20), primary_key=True)
    result = db.Column(db.String(10), nullable=False)    # solved | helped | shown
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class EventLog(db.Model):
    """Lightweight client-side event beacon (e.g. web dial-button clicks) so the
    web→phone acquisition step is measurable."""
    __tablename__ = "event_logs"
    id = db.Column(db.String(36), primary_key=True)
    event = db.Column(db.String(40), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), index=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

class Feedback(db.Model):
    """A message from the feedback form. Kept so nothing is lost if emailing it fails."""
    __tablename__ = "feedback"
    id = db.Column(db.String(36), primary_key=True)
    message = db.Column(db.Text, nullable=False)
    reply_email = db.Column(db.String(200), nullable=True)
    platform = db.Column(db.String(20), nullable=True)
    emailed = db.Column(db.Boolean, default=False, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), index=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

class Game(db.Model):
    __tablename__ = "games"
    id = db.Column(db.String(36), primary_key=True)
    user_phone = db.Column(db.String(30), db.ForeignKey("users.phone_number"), nullable=False)
    white_player = db.Column(db.String(100), default="White")
    black_player = db.Column(db.String(100), default="Black")
    pgn = db.Column(db.Text, default="")
    white_accuracy = db.Column(db.Float, default=0.0)
    black_accuracy = db.Column(db.Float, default=0.0)
    opening = db.Column(db.String(150), default="Unknown Opening")
    result = db.Column(db.String(20), default="*")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Live voice/call play (bot or phone-vs-phone)
    source = db.Column(db.String(20), default="analyzed")  # "analyzed" | "voice_bot" | "voice_pvp"
    white_phone = db.Column(db.String(30), nullable=True)  # caller phone playing White (live games only)
    black_phone = db.Column(db.String(30), nullable=True)  # opponent phone playing Black (voice_pvp only)
    bot_elo = db.Column(db.Integer, nullable=True)          # locked in at game creation, doesn't drift per-call
    commentary_style = db.Column(db.String(30), default="formal") # "formal" | "minimal"
    draw_offered_by = db.Column(db.String(30), nullable=True)  # phone of whoever last offered a draw (voice_pvp)
    pending_promotion_uci = db.Column(db.String(5), nullable=True)  # e.g., 'e7e8'
    pending_ambiguous_moves = db.Column(db.Text, nullable=True)  # e.g., JSON list of UCI moves
    pending_confirmation_uci = db.Column(db.String(5), nullable=True) # e.g. 'e2e4' (low confidence fallback)
    player_color = db.Column(db.String(5), nullable=True)  # 'white' or 'black'
    last_activity_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))  # bumped on every real move
    white_acknowledged = db.Column(db.Boolean, default=False)
    black_acknowledged = db.Column(db.Boolean, default=False)
    hints_used = db.Column(db.Integer, default=0)  # engine hints spoken this game (cap 3, bot games)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

