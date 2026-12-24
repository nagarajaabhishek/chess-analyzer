"""Turn what a caller said into a chess move, a question, or a command.

Pure functions over text and a chess.Board. Words keep their meaning: "bishop" is
a piece and the single letter "b" is a file, so "b takes c4" is a pawn move.
Whatever was stated filters the legal moves; a stated detail is never dropped to
force a match, and words we do not know turn "play" into "ask first".
"""
import re
from collections import namedtuple

import chess

# kind: play | confirm | which | promotion | illegal | unknown
Interpretation = namedtuple("Interpretation", "kind moves")
Token = namedtuple("Token", "kind value")

_FILES = {**{c: c for c in "bcdefgh"},
          "alpha": "a", "alfa": "a", "bravo": "b", "charlie": "c", "delta": "d",
          "echo": "e", "foxtrot": "f", "golf": "g", "hotel": "h"}
_SOUNDS_LIKE_FILE = {"see": "c", "sea": "c", "bee": "b", "be": "b", "dee": "d", "gee": "g"}
_NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4",
                 "five": "5", "six": "6", "seven": "7", "eight": "8"}
_SOUNDS_LIKE_RANK = {"for": "4", "fore": "4", "too": "2", "won": "1",
                     "ate": "8", "tree": "3", "free": "3"}
_PIECES = {"pawn": chess.PAWN, "knight": chess.KNIGHT, "night": chess.KNIGHT,
           "nite": chess.KNIGHT, "horse": chess.KNIGHT, "n": chess.KNIGHT,
           "bishop": chess.BISHOP, "rook": chess.ROOK, "r": chess.ROOK,
           "queen": chess.QUEEN, "q": chess.QUEEN, "king": chess.KING, "k": chess.KING}
_CAPTURE = {"take", "takes", "capture", "captures", "x"}
_PROMOTE = {"promote", "promotes", "promoting", "equals", "="}
_FILLER = {"move", "play", "my", "the", "a", "to", "on", "at", "with", "please", "i",
           "check", "checkmate", "mate", "uh", "um", "en", "passant"}
_NEGATIVE = {"no", "nope", "not", "don't", "dont", "never", "didn't", "cancel", "wrong"}

_CASTLE = {"castle", "castles", "castling"}
_ACCEPT_DRAW = {"accept", "i accept", "accept draw", "accept the draw", "i accept the draw",
                "accept the offer", "i accept the offer"}
_COMMANDS = {
    "resign": {"resign", "i resign", "i want to resign", "resign the game"},
    "draw": {"draw", "offer a draw", "i offer a draw", "accept the draw", "i accept the draw"},
    "takeback": {"takeback", "take back", "take that back", "take it back", "undo"},
}


def _words(text):
    text = text.lower().replace("\u2019", "'").replace("=", " = ")
    return re.sub(r"[.,?!;:]", "", text).replace("-", " ").split()


def _split_notation(word):
    """'e4' -> e 4, 'nf3' -> n f 3, 'exd5' -> e x d 5. Other words are unchanged."""
    if re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?|[nrqkb]?[a-h]?[1-8]?x?[a-h][1-8][+#]?", word):
        parts = [c for c in word if c not in "+#"]
        if len(parts) == 5 and parts[-1] == "b":
            parts[-1] = "bishop"
        return parts
    return [word]


def tokenize(text):
    words = [part for word in _words(text) for part in _split_notation(word)]
    ranks = set("12345678")

    def starts_file(i):
        return i < len(words) and (words[i] in _FILES or words[i] == "a" or words[i] in _SOUNDS_LIKE_FILE)

    def is_rank(i):
        return i < len(words) and (words[i] in ranks or words[i] in _NUMBER_WORDS or words[i] in _SOUNDS_LIKE_RANK)

    tokens = []
    for i, word in enumerate(words):
        previous = tokens[-1].kind if tokens else None
        if word in ("before", "befour"):
            tokens += [Token("file", "b"), Token("rank", "4")]
        elif word in ranks:
            tokens.append(Token("rank", word))
        elif word in _NUMBER_WORDS and previous in ("file", "piece"):
            tokens.append(Token("rank", _NUMBER_WORDS[word]))
        elif word in _SOUNDS_LIKE_RANK and previous == "file":
            tokens.append(Token("rank", _SOUNDS_LIKE_RANK[word]))
        elif word == "to" and previous == "file" and not any(starts_file(j) for j in range(i + 1, len(words))):
            tokens.append(Token("rank", "2"))
        elif word == "a" and i + 1 < len(words) and words[i + 1] == "pawn":
            # "a pawn takes b5": the a-pawn, or any pawn? Not certain, so ask.
            tokens.append(Token("unknown", word))
        elif word == "a" and (is_rank(i + 1) or (i + 1 < len(words) and words[i + 1] in _CAPTURE)
                              or (previous == "piece" and not (i + 1 < len(words) and words[i + 1] in _PIECES))):
            tokens.append(Token("file", "a"))
        elif word in _FILES:
            tokens.append(Token("file", _FILES[word]))
        elif word in _SOUNDS_LIKE_FILE and is_rank(i + 1):
            tokens.append(Token("file", _SOUNDS_LIKE_FILE[word]))
        elif word in _PIECES:
            tokens.append(Token("piece", _PIECES[word]))
        elif word in _CAPTURE:
            tokens.append(Token("capture", word))
        elif word in _PROMOTE:
            tokens.append(Token("promote", word))
        elif word == "from":
            tokens.append(Token("from", word))
        elif word in _FILLER:
            tokens.append(Token("filler", word))
        else:
            tokens.append(Token("unknown", word))
    return tokens


def _join_squares(tokens):
    """Drop filler and unknown words, and join a file and the rank after it."""
    joined = []
    for token in tokens:
        if token.kind == "rank" and joined and joined[-1].kind == "file":
            joined[-1] = Token("square", joined[-1].value + token.value)
        else:
            joined.append(token)
    return [t for t in joined if t.kind not in ("filler", "unknown")]


def squares(text):
    """Every square named in the text, in order."""
    return [t.value for t in _join_squares(tokenize(text)) if t.kind == "square"]


def is_negative(text):
    return any(w in _NEGATIVE for w in _words(text))


def _notation(text, board):
    """A single word of written notation, such as Nf3, Bxc4 or e2e4."""
    word = text.strip().rstrip(".,?!")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9=+#]+", word):
        return None
    for parse, value in ((board.parse_san, word), (board.parse_uci, word.lower())):
        try:
            move = parse(value)
        except ValueError:
            continue
        if move in board.legal_moves:
            break
    else:
        return None
    if word[0] in "Bb" and not re.match(r"[a-h][1-8][a-h][1-8]", word.lower()):
        same = [m for m in board.legal_moves if m.to_square == move.to_square and m.promotion == move.promotion]
        bishops = [m for m in same if board.piece_type_at(m.from_square) == chess.BISHOP]
        pawns = [m for m in same if board.piece_type_at(m.from_square) == chess.PAWN
                 and chess.square_file(m.from_square) == 1 and board.is_capture(m)]
        if bishops and pawns:
            return Interpretation("which", bishops + pawns)
    return Interpretation("play", [move])


def _castling(text, board):
    words = _words(text)
    if re.fullmatch(r"[o0]{2,3}", "".join(words)):
        sides, extra = {"queen" if len("".join(words)) == 3 else "king"}, []
    elif _CASTLE & set(words):
        if _CAPTURE & set(words):
            return Interpretation("unknown", [])
        side_words = {"kingside": "king", "king": "king", "king's": "king", "short": "king",
                      "queenside": "queen", "queen": "queen", "queen's": "queen", "long": "queen"}
        sides = {side_words[w] for w in words if w in side_words}
        extra = [w for w in words if w not in side_words and w not in _CASTLE
                 and w not in _FILLER and w != "side"]
    else:
        return None
    if len(sides) > 1:
        return Interpretation("unknown", [])
    legal = {"king": [m for m in board.legal_moves if board.is_kingside_castling(m)],
             "queen": [m for m in board.legal_moves if board.is_queenside_castling(m)]}
    if sides:
        moves, certain = legal[sides.pop()], not extra
    elif legal["king"]:
        moves, certain = legal["king"], not extra
    else:
        moves, certain = legal["queen"], False
    if not moves:
        return Interpretation("illegal", [])
    return Interpretation("play" if certain else "confirm", moves)


def _victim(board, move):
    return chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)


def interpret(text, board):
    """What the caller wants to play. `moves` are always legal."""
    special = _notation(text, board) or _castling(text, board)
    if special:
        return special

    tokens = tokenize(text)
    certain = not any(t.kind == "unknown" for t in tokens)
    parts = _join_squares(tokens)
    unknown = Interpretation("unknown", [])

    # The destination is the last square that does not follow "from".
    target_at = [i for i, t in enumerate(parts)
                 if t.kind == "square" and not (i and parts[i - 1].kind == "from")]
    if not target_at:
        return unknown
    target_at = target_at[-1]
    target = chess.parse_square(parts[target_at].value)

    movers, victims, promotions, sources = [], [], [], []
    captured = promoting = False
    for i, (kind, value) in enumerate(parts):
        if kind == "capture":
            captured = True
        elif kind == "promote":
            promoting = True
        elif kind == "piece":
            if promoting and value != chess.PAWN:
                promotions.append(value)
            elif i > target_at:
                (victims if value == chess.PAWN else promotions).append(value)
            else:
                (victims if captured else movers).append(value)
        elif kind in ("square", "file", "rank") and i != target_at:
            sources.append((kind, value))
    if max(len(movers), len(victims), len(promotions), len(sources)) > 1:
        return unknown

    source_kind, source = sources[0] if sources else (None, None)
    promotion = promotions[0] if promotions else None

    def matching(piece, use_source=True):
        found = []
        for move in board.legal_moves:
            if move.to_square != target or (captured and not board.is_capture(move)):
                continue
            if piece and board.piece_type_at(move.from_square) != piece:
                continue
            if victims and _victim(board, move) != victims[0]:
                continue
            if promotion and move.promotion != promotion:
                continue
            if use_source and source and source not in chess.square_name(move.from_square):
                continue
            found.append(move)
        return found

    if movers:
        moves = matching(movers[0])
    elif source_kind == "square" or (captured and not source):
        moves = matching(None)
    else:
        moves = matching(chess.PAWN)
        if source == "b":  # "b" may also be short for bishop
            bishops = matching(chess.BISHOP, use_source=False)
            if not moves:
                moves, certain = bishops, False
            elif not captured:
                moves = moves + bishops

    if not moves:
        return Interpretation("illegal", [])
    if len({m.from_square for m in moves}) > 1:
        return Interpretation("which", moves)
    if len(moves) > 1:
        return Interpretation("promotion", moves)
    return Interpretation("play" if certain else "confirm", moves)


def command(text):
    """(name, certain): certain only when the sentence is nothing but the command."""
    sentence = _phrase(text)
    words = sentence.split()
    for name, phrases in _COMMANDS.items():
        if sentence in phrases:
            return name, True
    if {"resign", "resigning"} & set(words):
        return "resign", False
    if "draw" in words:
        return "draw", False
    if {"takeback", "undo"} & set(words) or re.search(r"\btake (\w+ ){0,2}back\b", sentence):
        return "takeback", False
    return None, False


def _phrase(text):
    return " ".join(w for w in _words(text) if w not in ("please", "uh", "um"))


def draw_answer(text):
    """"accept", "decline", "yes" (too vague to end a game), or None."""
    phrase = _phrase(text)
    if phrase in _ACCEPT_DRAW:
        return "accept"
    if "decline" in phrase.split() or phrase == "no draw":
        return "decline"
    return {True: "yes", False: "decline", None: None}[None if "draw" in phrase.split() else yes_no(text)]


def is_cancel(text):
    return _phrase(text) in {"cancel", "cancel the challenge", "cancel challenge", "cancel the game"}


def yes_no(text, extra_yes=()):
    """True, False, or None when unclear. A no-word beats a yes-word."""
    words = set(_words(text))
    if words & _NEGATIVE or ("try again" in " ".join(_words(text)) and "again" not in extra_yes):
        return False
    if words & ({"yes", "yeah", "yep", "sure", "correct", "play"} | set(extra_yes)):
        return True
    return None


def promotion_piece(text):
    """'q', 'r', 'b' or 'n'; None when negated, missing or more than one."""
    if is_negative(text):
        return None
    letters = {chess.QUEEN: "q", chess.ROOK: "r", chess.BISHOP: "b", chess.KNIGHT: "n"}
    named = {letters[_PIECES[w]] for w in _words(text) if _PIECES.get(w) in letters}
    return named.pop() if len(named) == 1 else None
