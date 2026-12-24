"""The move parser on its own, including the counter-examples from the design review."""
import chess
import pytest

from speech_moves import command, interpret, promotion_piece, squares, yes_no

NATO = dict(zip("abcdefgh", "alpha bravo charlie delta echo foxtrot golf hotel".split()))
WORDS = dict(zip("12345678", "one two three four five six seven eight".split()))
ITALIAN = "e4 e5 Nf3 Nc6 Bc4 Bc5"
B_CLASH = "e3 d5 b3 c5 Bd3 c4 a3 h6"
PROMOTION = "a4 b5 axb5 a6 bxa6 Bb7 axb7 Nc6"


def after(moves):
    board = chess.Board()
    for san in moves.split():
        board.push_san(san)
    return board


def read(moves, said):
    kind, found = interpret(said, after(moves))
    return kind, sorted(m.uci() for m in found)


POSITIONS = [
    "", ITALIAN, B_CLASH, PROMOTION, "d4 d5 Nf3 Nf6 e3 e6", "e4 e5 f4 Qh4+",
    "d4 d5 Nc3 Nc6 Bf4 Bf5 Qd2 Qd7", "e4 a6 e5 d5",
    "e4 e5 Nf3 Nc6 Bc4 Bc5 O-O d6 Qe2 a6",
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6",
]
STYLES = {
    "digits": lambda sq: sq,
    "spaced": lambda sq: f"{sq[0]} {sq[1]}",
    "words": lambda sq: f"{sq[0]} {WORDS[sq[1]]}",
    "nato": lambda sq: f"{NATO[sq[0]]} {WORDS[sq[1]]}",
}


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("moves", POSITIONS)
def test_every_legal_move_is_played_or_asked_about(moves, style):
    """Spoken naturally, a legal move is never turned into a different one."""
    board, square = after(moves), STYLES[style]
    for move in board.legal_moves:
        origin, target = chess.square_name(move.from_square), chess.square_name(move.to_square)
        piece = chess.piece_name(board.piece_type_at(move.from_square))
        verb = "takes" if board.is_capture(move) else "to"
        tail = " " + chess.piece_name(move.promotion) if move.promotion else ""
        phrases = [f"{piece} {verb} {square(target)}{tail}",
                   f"{piece} on {square(origin)} {verb} {square(target)}{tail}",
                   f"{square(origin)} {verb} {square(target)}{tail}"]
        if piece == "pawn" and verb == "takes":
            phrases.append(f"{square(origin).split()[0][0] if style != 'nato' else NATO[origin[0]]} takes {square(target)}{tail}")
        for said in phrases:
            kind, found = interpret(said, board)
            assert move in found, (said, kind, found)
            assert kind == "play" or len(found) > 1 or kind == "confirm", (said, kind)
        # A full starting square leaves nothing to guess.
        assert interpret(phrases[2], board) == ("play", [move]), phrases[2]


@pytest.mark.parametrize("moves", POSITIONS)
def test_written_notation(moves):
    board = after(moves)
    for move in board.legal_moves:
        for text in (board.san(move), move.uci()):
            kind, found = interpret(text, board)
            assert move in found and kind in ("play", "which"), text


@pytest.mark.parametrize("moves,said,kind,found", [
    # b-pawn against bishop
    (B_CLASH, "b takes c4", "play", ["b3c4"]), (B_CLASH, "bishop takes c4", "play", ["d3c4"]),
    (B_CLASH, "Bxc4", "which", ["b3c4", "d3c4"]), (B_CLASH, "B x c4", "play", ["b3c4"]),
    (ITALIAN, "b takes f7", "confirm", ["c4f7"]),
    # misheard "b4" must not become Be4
    ("e3 d5 Bd3 a6", "Be 4", "play", ["b2b4"]),
    # castling
    (ITALIAN, "castle", "play", ["e1g1"]), (ITALIAN, "don't castle", "confirm", ["e1g1"]),
    (ITALIAN, "can I castle?", "confirm", ["e1g1"]), (ITALIAN, "castle to g1", "confirm", ["e1g1"]),
    (ITALIAN, "castle queenside", "illegal", []), ("", "castle", "illegal", []),
    ("d4 d5 Nc3 Nc6 Bf4 Bf5 Qd2 Qd7", "castle", "confirm", ["e1c1"]),
    ("d4 d5 Nc3 Nc6 Bf4 Bf5 Qd2 Qd7", "queen side castle", "play", ["e1c1"]),
    # the captured piece is not the promotion piece
    (PROMOTION, "b takes rook on a8", "promotion", ["b7a8b", "b7a8n", "b7a8q", "b7a8r"]),
    (PROMOTION, "b takes a8 knight", "play", ["b7a8n"]), (PROMOTION, "b takes knight on a8", "illegal", []),
    (PROMOTION, "promote to a queen on b8", "play", ["b7b8q"]),
    # a stated file is kept
    ("e4 e5 Nf3 Nc6 Bc4 Bc5 O-O d6 Qe2 a6", "rook a to d1", "illegal", []),
    ("e4 e5 Nf3 Nc6 Bc4 Bc5 O-O d6 Qe2 a6", "rook to d1", "play", ["f1d1"]),
    # nothing plays without a destination
    ("e4 e5 f4 Qh4+", "um, check?", "unknown", []), ("e4 d5", "e takes", "unknown", []),
    # an unnamed capture considers every piece
    ("e4 d5 Nc3 a6", "takes d5", "which", ["c3d5", "e4d5"]),
    ("e4 e5 Nf3 Nc6", "knight takes d4", "illegal", []),
    ("", "knight to f3 from g1", "play", ["g1f3"]), ("", "maybe e4", "confirm", ["e2e4"]),
    ("", "banana", "unknown", []), ("", "", "unknown", []),
])
def test_reading(moves, said, kind, found):
    assert read(moves, said) == (kind, found)


@pytest.mark.parametrize("said,expected", [
    ("resign", ("resign", True)), ("I want to resign.", ("resign", True)),
    ("I don't want to resign", ("resign", False)), ("offer a draw please", ("draw", True)),
    ("what are the drawbacks", (None, False)), ("is it a draw", ("draw", False)),
    ("take that back", ("takeback", True)), ("don't take it back", ("takeback", False)),
    ("knight takes e5", (None, False)),
])
def test_command(said, expected):
    assert command(said) == expected


@pytest.mark.parametrize("said,expected", [
    ("yes", True), ("yeah play it", True), ("no", False), ("no don't play it", False),
    ("try again", False), ("what", None), ("I know", None),
])
def test_yes_no(said, expected):
    assert yes_no(said) is expected


def test_again_means_yes_only_when_asked_to_play_again():
    assert yes_no("again") is None
    assert yes_no("let's try again", extra_yes=("again",)) is True
    assert yes_no("no, don't play again", extra_yes=("again",)) is False


@pytest.mark.parametrize("said,expected", [
    ("queen", "q"), ("a knight please", "n"), ("never", None), ("not queen, knight", None), ("queen or rook", None),
])
def test_promotion_piece(said, expected):
    assert promotion_piece(said) == expected


def test_squares():
    assert squares("what's on e four") == ["e4"]
    assert squares("not b1, f3") == ["b1", "f3"]
