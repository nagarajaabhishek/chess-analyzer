"""Thara's short comment on the caller's last move.

Stockfish and the rules of chess decide the facts. A language model may only put
them into words, and `is_true` drops its sentence unless every chess claim in it
matches those facts. Then, or without a model, a prewritten sentence is used.

Two things are never said because they would be a free hint: what the caller
should play next, and that Thara's own reply was a mistake.
"""
import os
import re
from dataclasses import dataclass

import chess
import chess.engine
import requests

LOOK = chess.engine.Limit(depth=14, time=0.4)
AI_TIMEOUT = 4  # seconds; the caller is waiting in silence
MAX_WORDS = 30
PIECES = {"pawn": chess.PAWN, "knight": chess.KNIGHT, "bishop": chess.BISHOP,
          "rook": chess.ROOK, "queen": chess.QUEEN, "king": chess.KING}
CASTLING = {"O-O": "castling kingside", "O-O-O": "castling queenside"}


@dataclass
class Facts:
    board: chess.Board     # now, with the caller to move
    before: chess.Board    # before the caller's last move
    played: chess.Move     # the caller's last move
    reply: chess.Move      # Thara's answer to it
    best: chess.Move       # Stockfish's choice instead of `played`
    line: list             # how that would have continued, as moves
    verdict: str           # best | good | inaccuracy | mistake | blunder
    only_move: bool        # every other move was clearly worse
    forced: bool           # there was no other legal move
    standing: str = None   # the caller is: winning | better | equal | worse | losing
    score: float = None    # in pawns for the caller; None if mate is near or `standing` is
    may_name_best: bool = False  # False if it is played already or would be a hint now

    @property
    def is_error(self):
        return self.verdict in ("inaccuracy", "mistake", "blunder")


# ── Facts ──

def _chance(score):
    """The mover's chance to win, 0 to 100."""
    return 100 * score.wdl(model="lichess").expectation()


def _standing(chance):
    for limit, name in ((85, "winning"), (62, "better"), (38, "equal"), (15, "worse")):
        if chance >= limit:
            return name
    return "losing"


def find_facts(engine, board):
    """Facts about the last two moves of `board`, or None before both sides have moved."""
    if len(board.move_stack) < 2 or board.is_game_over():
        return None
    before = board.copy()
    reply, played = before.pop(), before.pop()

    lines = engine.analyse(before, LOOK, multipv=2)
    best, top = lines[0]["pv"][0], lines[0]["score"].relative
    if played == best:
        mine = top
    else:
        mine = engine.analyse(before, LOOK, root_moves=[played])["score"].relative
    drop = _chance(top) - _chance(mine)
    if played == best or drop <= 0.5:
        verdict = "best"
    else:
        verdict = next((v for limit, v in ((5, "good"), (10, "inaccuracy"), (20, "mistake")) if drop <= limit),
                       "blunder")
    if verdict != "best" and played != best and top.is_mate() and mine.is_mate() and mine.mate() > 0:
        verdict = "good"  # a slower mate still wins

    now = engine.analyse(board, LOOK)
    current = now["score"].relative
    # If Thara's reply changed the picture, saying where the caller stands would
    # either be false or give her mistake away.
    standing = _standing(_chance(current))
    if standing != _standing(_chance(mine)):
        standing = None
    return Facts(
        board=board, before=before, played=played, reply=reply, best=best,
        line=lines[0]["pv"][:4], verdict=verdict,
        only_move=len(lines) > 1 and _chance(top) - _chance(lines[1]["score"].relative) >= 10,
        forced=before.legal_moves.count() == 1, standing=standing,
        score=None if standing is None or current.is_mate() else round(current.score() / 100, 1),
        may_name_best=verdict not in ("best", "good") and best != now["pv"][0])


# ── Words ──

def say_move(board, move):
    """'knight takes f 3', the way the rest of the call says it."""
    san = board.san(move).rstrip("+#")
    if san in CASTLING:
        return CASTLING[san]
    piece = chess.piece_name(board.piece_type_at(move.from_square))
    text = f"{piece} {'takes' if board.is_capture(move) else 'to'} {_square(move.to_square)}"
    return text + (f", promoting to a {chess.piece_name(move.promotion)}" if move.promotion else "")


def _square(square):
    name = chess.square_name(square)
    return f"{name[0]} {name[1]}"


def prewritten(facts):
    """A true sentence made without a language model, or "" if nothing is worth saying."""
    if facts.forced:
        return ""
    turn = facts.board.fullmove_number
    if facts.is_error:
        opening = {"inaccuracy": ("That was a little inaccurate.", "That wasn't quite the best."),
                   "mistake": ("That was a mistake.", "That move had a problem."),
                   "blunder": ("That was a serious mistake.", "That move was costly.")}[facts.verdict][turn % 2]
        if facts.may_name_best:
            return f"{opening} Better was {say_move(facts.before, facts.best)}."
        return opening
    if facts.verdict == "best" and facts.only_move:
        return ("Well found. That was the best move.", "Excellent. Nothing else was as good.")[turn % 2]
    return ""


def _prompt(facts):
    side = chess.COLOR_NAMES[facts.board.turn].capitalize()
    line, line_board = [], facts.before.copy()
    for move in facts.line:
        line.append(say_move(line_board, move))
        line_board.push(move)
    known = [f"Board now (FEN): {facts.board.fen()}",
             f"The player has {side} and just played: {say_move(facts.before, facts.played)}.",
             f"Verdict on that move: {facts.verdict}."]
    if facts.forced:
        known.append("It was the only legal move.")
    elif facts.only_move and facts.verdict == "best":
        known.append("Every other move was clearly worse.")
    if facts.may_name_best:
        known.append(f"The better move was: {line[0]}. It would have continued: {', then '.join(line)}.")
    if facts.standing:
        score = f" ({facts.score:+.1f} pawns)" if facts.score is not None else ""
        known.append(f"The player now stands: {facts.standing}{score}.")
    task = ("Say kindly that the move was a mistake" + (f", and that {line[0]} was better." if facts.may_name_best else ".")
            if facts.is_error else "Say in a friendly way that the move was good.")
    return (
        "You are Thara, a warm, polite chess companion, talking to a player on the phone. "
        f"React to the player's last move. {task}\n"
        "Rules:\n"
        "- One or two short, natural spoken sentences, at most 20 words, without quotation marks.\n"
        "- Talk to the player as you. Never say I, me, my or the player.\n"
        "- Use only the facts below. Never work out threats, tactics, plans or openings yourself.\n"
        "- Write a move exactly as the facts do, for example: knight to f 3. Name no other move, piece or square.\n"
        "- Give no score and no advice for the next move.\n\n"
        "Facts:\n" + "\n".join(f"- {fact}" for fact in known))


# ── Check ──

_PIECE = "(?:pawn|knight|bishop|rook|queen|king)"
_MOVE = re.compile(
    rf"\b(?:(?P<piece>{_PIECE})\s+)?(?:(?P<how>takes|captures|to|on)\s+)?(?:on\s+)?"
    rf"(?P<square>[a-h][\s-]?[1-8])\b(?:,?\s+promoting to an? (?P<promotion>{_PIECE}))?", re.I)
_SAN = re.compile(r"\b(?:[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8]|[a-h][18]=[QRBN])|\b[Oo0]-[Oo0]\b")


def _words(pattern):
    return re.compile(rf"\b(?:{pattern})\b", re.I)


# Claims that nothing here can verify, so they are never allowed. That includes every
# "I" and "my": who a claim is about cannot be told apart reliably.
_UNKNOWABLE = _words(
    r"i|me|my|mine|we|our|player|caller|opponent|play|playing|fork\w*|pin(?:s|ned|ning)?|skewer\w*|threat\w*|attack\w*|defen[cds]\w*|sacrific\w*|gambit|"
    r"opening|variation|discover\w*|trap\w*|hang(?:s|ing)?|undefended|protect\w*|tempo|develop\w*|"
    r"cent(?:er|re|ral)\w*|flank|diagonals?|files?|ranks?|endgame|middlegame|passed|structure|outposts?|weak\w*|"
    r"material|exchange\w*|trade[ds]?|pieces?|pressure|initiative|combination|tactic\w*|zugzwang|stalemate|draw\w*|"
    r"resign\w*|next|should|must|consider|try|watch|careful|beware|can|could|will|win|wins|won|advantag\w*|ahead|"
    r"behind|edge|upper hand|disadvantag\w*|favou?r\w*|(?:check)?mat(?:e|es|ed|ing)|two|three|four|five|six|\d+")
_CHECK = _words(r"check(?:s|ed|ing)?")
_CAPTURE = _words(r"takes?|took|taking|captur\w*|recaptur\w*")
_CASTLE = _words(r"castl\w*")
_PROMOTE = _words(r"promot\w*")
_TOP = _words(r"best|perfect\w*|optimal\w*|ideal\w*|flawless\w*|only")
_PRAISE = _words(
    r"good|great|excellent|best|strong\w*|brilliant\w*|perfect\w*|precise\w*|accurate\w*|superb\w*|fine|nice\w*|"
    r"well|solid\w*|correct\w*|impressive\w*|wonderful\w*|optimal\w*|splendid\w*|sound|clever\w*|sharp\w*|"
    r"right|ideal\w*|exact\w*|outstanding\w*|commendable|admirabl\w*|flawless\w*|congratulations|bravo|reasonable")
_BLAME = _words(
    r"mistake\w*|blunder\w*|inaccura\w*|error\w*|bad\w*|poor\w*|wrong\w*|costly|slip\w*|dubious|careless\w*|"
    r"imprecis\w*|unfortunate\w*|misstep\w*|oversight|suboptimal|missed|regrettabl\w*|questionable|problem\w*|"
    r"incorrect\w*|damag\w*|terrible|grave|serious")
_SEVERE = _words(r"blunder\w*|costly|serious\w*|terrible|grave\w*|severe\w*|major|damag\w*")
_MILD = _words(r"slight\w*|minor|small|little|bit|inaccura\w*|imprecis\w*|quite")
_BETTER = _words(r"better|stronger|preferable|preferred|superior|instead|best|strongest|more (?:accurate|precise)")
_NOT = re.compile(r"(?:\b(?:not|never|less|than)|n't) (?:(?!only)\w+ ){0,3}$", re.I)
_SIDE = re.compile(r"\b(?:stand\w*|you are|you're|you remain|position (?:is|remains|looks)|leaves you|puts you|still|now)"
                   r"(?: \w+)? (better|worse)\b", re.I)
_STANDING = {"winning": _words(r"winning|decisive\w*"), "losing": _words(r"losing|lost|lose|loses|hopeless"),
             "equal": _words(r"equal\w*|even|balanced?|level")}


def _name_moves(text, facts):
    """Replace every move and square by PLAYED or BETTERMOVE; None if one is neither."""
    known = [("PLAYED", facts.played)] + ([("BETTERMOVE", facts.best)] if facts.may_name_best else [])
    before = facts.before
    for name, move in known:  # castling has no square to look for
        san = before.san(move).rstrip("+#")
        if san in CASTLING:
            side = "king" if san == "O-O" else "queen"
            text = re.sub(rf"\bcastl(?:e|es|ed|ing) {side}side\b", name, text, flags=re.I)

    unknown = []

    def tag(match):
        square = chess.parse_square(re.sub(r"[\s-]", "", match["square"]).lower())
        piece = PIECES.get((match["piece"] or "").lower())
        promotion = PIECES.get((match["promotion"] or "").lower())
        how = (match["how"] or "").lower()
        for name, move in known:
            if (square == move.to_square and piece in (None, before.piece_type_at(move.from_square))
                    and (how not in ("takes", "captures") or before.is_capture(move))
                    and (promotion is None or promotion == move.promotion)
                    and (how != "on" or name == "PLAYED")):
                return name
        unknown.append(match[0])
        return " "

    text = _MOVE.sub(tag, text)
    return None if unknown else text


def is_true(text, facts):
    """Whether a comment is safe to speak: every chess claim in it must match the facts.

    It is deliberately strict. Dropping a true sentence costs nothing, because a
    prewritten one takes its place.
    """
    text = (text or "").replace("’", "'")
    if (not text or len(text.split()) > MAX_WORDS or _SAN.search(text)
            or re.search(r"[^\w\s.,;:!?'\"—–-]|_|\n", text)):
        return False
    text = _name_moves(text, facts)
    if text is None or re.search(rf"\b{_PIECE}s?\b", text, re.I) or _CASTLE.search(text) or _UNKNOWABLE.search(text):
        return False
    if _CHECK.search(text) and not facts.before.gives_check(facts.played):
        return False
    if _CAPTURE.search(text) and not facts.before.is_capture(facts.played):
        return False
    if _PROMOTE.search(text) and not facts.played.promotion:
        return False
    if _words(chess.COLOR_NAMES[not facts.board.turn]).search(text):
        return False  # only the caller's own side may be named
    if any(pattern.search(text) and facts.standing != name for name, pattern in _STANDING.items()):
        return False
    if any(match[1].lower() != facts.standing for match in _SIDE.finditer(text)):
        return False
    text = _SIDE.sub(" ", text)
    return _error_is_told(text, facts) if facts.is_error else _is_fair_praise(text, facts)


def _is_fair_praise(text, facts):
    if _BLAME.search(text) or any(_NOT.search(text[:word.start()]) for word in _PRAISE.finditer(text)):
        return False
    if re.search(r"\b(?:better|stronger|preferable|preferred|superior|instead|more)\b", text, re.I):
        return False
    if facts.forced and not re.search(r"\bonly\b", text, re.I):
        return False  # nothing to praise in a move without a choice
    return facts.verdict == "best" or not _TOP.search(text)


def _error_is_told(text, facts):
    """An error has to be called one, at about its real size, and the right move blamed."""
    if facts.verdict == "blunder" and _MILD.search(text) or facts.verdict == "inaccuracy" and _SEVERE.search(text):
        return False
    told = False
    for clause in re.split(r"[.;:,!?—–]|\b(?:but|and|while|although|though|whereas|as)\b", text):
        compared = re.sub(r"\b(?:than|over|instead of) PLAYED\b", "", clause)
        better = "BETTERMOVE" in compared
        if better and (_BLAME.search(compared) or not _BETTER.search(compared) or _NOT.search(compared + " ")):
            return False
        if "PLAYED" in compared and _BETTER.search(compared) and not _denied(_BETTER, compared):
            return False
        if not better and not _denied(_PRAISE, compared):
            return False
        told = told or better or bool(_BLAME.search(compared) and not _denied(_BLAME, compared, some=True)
                                      or _PRAISE.search(compared) or _BETTER.search(compared))
    return told


def _denied(pattern, clause, some=False):
    """Whether every match (or, with `some`, any match) comes after a "not"."""
    denied = [bool(_NOT.search(clause[:word.start()])) for word in pattern.finditer(clause)]
    return any(denied) if some else all(denied)


# ── The language model ──

def ask_ai(prompt, timeout=AI_TIMEOUT, temperature=0.7):
    """The model's answer, or "" if none is set up or it fails.

    THARA_LOCAL_AI names a model in Ollama, for example gemma4. Otherwise Gemini is
    used if GEMINI_API_KEY is set.
    """
    local, key = os.environ.get("THARA_LOCAL_AI", ""), os.environ.get("GEMINI_API_KEY", "")
    try:
        if local:
            url = os.environ.get("OLLAMA_URL") or "http://localhost:11434"
            response = requests.post(f"{url}/api/chat", timeout=timeout, json={
                "model": local, "stream": False, "think": False, "keep_alive": "10m",
                "messages": [{"role": "user", "content": prompt}],
                "options": {"num_predict": 80, "temperature": temperature}})
            response.raise_for_status()
            body = response.json()
            text, finished = body["message"]["content"], body.get("done_reason") == "stop"
        elif key:
            model = os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"
            # The key goes in a header: in the URL it would end up in error messages.
            response = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key}, timeout=timeout, json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"maxOutputTokens": 80, "temperature": temperature,
                                         "thinkingConfig": {"thinkingBudget": 0}}})
            response.raise_for_status()
            answer = response.json()["candidates"][0]
            text, finished = answer["content"]["parts"][0]["text"], answer.get("finishReason") == "STOP"
        else:
            return ""
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e:
        print(f"⚠️ AI failed: {type(e).__name__}")
        return ""
    return " ".join(text.split()).strip("\"' ") if finished else ""


def comment(engine, board, ask=ask_ai):
    """What Thara adds after announcing her move. May be empty."""
    facts = find_facts(engine, board)
    if not facts:
        return ""
    text = ask(_prompt(facts))
    return text if text and is_true(text, facts) else prewritten(facts)
