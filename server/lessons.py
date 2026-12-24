"""The lessons Thara gives by phone: what she says, the small boards and the answers she accepts.

Plain data, written for the ear. No engine and no AI are involved.
"""
import re
from collections import namedtuple

import speech_moves

Lesson = namedtuple("Lesson", "title intro steps")
# accept: UCI moves, or None for any legal move
Move = namedtuple("Move", "text fen accept reminder done", defaults=("",))
# accept: a square ("c5"), a number (64), or words; `others` are the wrong choices that were offered
Ask = namedtuple("Ask", "text accept reminder done fen others", defaults=("", None, ()))

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

LESSONS = [
    Lesson("the board",
           "The board has eight columns and eight rows. The columns are the letters a to h. The rows are the numbers "
           "1 to 8, starting on White's side. A square is its letter and then its number, like e 4.", [
        Ask("Which square is in column c, row 5?", "c5", "Say the letter first, then the number."),
        Ask("Start on e 2 and go two rows up. Which square is that?", "e4",
            "The letter stays the same. The number goes up by two."),
        Ask("Start on b 3 and go one column to the right, toward h. Which square is that?", "c3",
            "The number stays the same. The letter after b comes next."),
        Ask("How many squares are on the whole board?", 64, "There are eight rows with eight squares each."),
    ]),
    Lesson("saying a move",
           "To make a move, say the piece and the square it goes to. For a pawn, the square alone is enough. "
           "If I'm not sure what I heard, I ask first, and nothing is played until you say yes.", [
        Move("This is the start of a game, and you are White. Move the pawn in front of your king by saying: e 4.",
             START, ("e2e4",), "Just say: e 4."),
        Move("Black answers with a pawn to e 5. Now bring out a knight by saying: knight to f 3.",
             "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", ("g1f3",), "Say: knight to f 3."),
        Move("Sometimes two pieces can go to the same square. Here you have rooks on a 1 and h 1. Say: rook to d 1. "
             "I will ask which one, and you say: the one on a 1.",
             "8/8/8/8/8/8/8/R6R w - - 0 1", ("a1d1",), "First say: rook to d 1. When I ask, say: the one on a 1."),
    ]),
    Lesson("the rook",
           "A rook moves in straight lines: along a row or a column, as far as it likes, until something is in the way.", [
        Move("You have one rook, on a 1. Move it to a 8.", "8/8/8/8/8/8/8/R7 w - - 0 1", ("a1a8",),
             "A rook only moves in straight lines."),
        Move("Now your rook is on a 8. Move it along the row to f 8.", "R7/8/8/8/8/8/8/8 w - - 0 1", ("a8f8",),
             "A rook only moves in straight lines."),
        Move("Your rook is on f 8 and your own pawn is on f 3. Move the rook down the column, as far as it can go.",
             "5R2/8/8/8/8/5P2/8/8 w - - 0 1", ("f8f4",), "It can't jump over your pawn, so it stops one square before it."),
    ]),
    Lesson("the bishop",
           "A bishop moves diagonally, as far as it likes. So it always stays on squares of one colour.", [
        Move("You have one bishop, on c 1. Move it to g 5.", "8/8/8/8/8/8/8/2B5 w - - 0 1", ("c1g5",),
             "A bishop only moves diagonally."),
        Move("Now it is on g 5. Move it to d 8.", "8/8/8/6B1/8/8/8/8 w - - 0 1", ("g5d8",),
             "A bishop only moves diagonally."),
        Move("This bishop is on a 1. Move it all the way to the opposite corner.", "8/8/8/8/8/8/8/B7 w - - 0 1",
             ("a1h8",), "The corner opposite a 1 is h 8."),
    ]),
    Lesson("the queen",
           "The queen is your strongest piece. She moves like a rook and a bishop together: straight or diagonally, "
           "as far as she likes.", [
        Move("Your queen is on d 1. Move her straight up to d 7.", "8/8/8/8/8/8/8/3Q4 w - - 0 1", ("d1d7",),
             "Straight up means the letter stays the same."),
        Move("Now she is on d 7. Move her diagonally to h 3.", "8/3Q4/8/8/8/8/8/8 w - - 0 1", ("d7h3",),
             "The queen moves straight or diagonally."),
        Move("Now she is on h 3. Move her along the row to the other side of the board.", "8/8/8/8/8/7Q/8/8 w - - 0 1",
             ("h3a3",), "Along the row means the number stays the same. The other side is column a."),
    ]),
    Lesson("the king",
           "The king is the piece you must not lose. He moves one square at a time, in any direction. "
           "He may never step onto a square where he could be taken.", [
        Move("Your king is on e 1. Move him one square up.", "8/8/8/8/8/8/8/4K3 w - - 0 1", ("e1e2",),
             "One square up from e 1 is e 2."),
        Move("Now he is on e 2. Move him one square diagonally, to f 3.", "8/8/8/8/8/8/4K3/8 w - - 0 1", ("e2f3",),
             "The king moves one square in any direction."),
        Move("Your king is on e 4. A black rook on d 8 guards the whole d column. Move your king to the row above, "
             "but stay away from the d column.", "3r4/8/8/8/4K3/8/8/8 w - - 0 1", ("e4e5", "e4f5"),
             "The row above has e 5 and f 5 for you. On d 5 the rook could take your king."),
    ]),
    Lesson("the knight",
           "A knight moves in the shape of an L: two squares straight, then one to the side. "
           "It is the only piece that can jump over others.", [
        Move("Your knight is on g 1. Move it to f 3: two up and one to the left.", "8/8/8/8/8/8/8/6N1 w - - 0 1",
             ("g1f3",), "A knight goes two squares straight and one to the side."),
        Move("Now it is on f 3. Move it two squares up and one to the left.", "8/8/8/8/8/5N2/8/8 w - - 0 1", ("f3e5",),
             "Two up from f 3 is f 5. One to the left of that is e 5."),
        Move("This knight is on b 1, with your own pawns right in front of it on a 2, b 2, c 2 and d 2. "
             "Jump over them to c 3.", "8/8/8/8/8/8/PPPP4/1N6 w - - 0 1", ("b1c3",),
             "Say: knight to c 3. It can jump over the pawns."),
    ]),
    Lesson("the pawn",
           "A pawn moves one square forward, and never back. From its starting square it may go two. "
           "But it takes diagonally: one square forward and to the side.", [
        Move("Your pawn is on its starting square, e 2. Move it two squares.", "8/8/8/8/8/8/4P3/8 w - - 0 1", ("e2e4",),
             "Two squares up from e 2 is e 4."),
        Move("Now it is on e 4. Move it forward again.", "8/8/8/8/4P3/8/8/8 w - - 0 1", ("e4e5",),
             "It may only go one square now, to e 5."),
        Move("Your pawn is on e 5. There is a black pawn on d 6. Take it.", "8/8/3p4/4P3/8/8/8/8 w - - 0 1", ("e5d6",),
             "Say: e takes d 6."),
    ]),
    Lesson("taking pieces",
           "You take a piece by moving onto its square. A pawn is worth 1. A knight or a bishop is worth 3. "
           "A rook is worth 5, and a queen 9. The king has no number, because without him the game is over.", [
        Move("Your rook is on d 1. There is a black knight on d 6. Take it.", "8/8/3n4/8/8/8/8/3R4 w - - 0 1", ("d1d6",),
             "Say: rook takes d 6."),
        Move("Your bishop is on c 1. It can take a black knight on a 3 or a black rook on h 6. Take the one that is "
             "worth more.", "8/8/7r/8/8/n7/8/2B5 w - - 0 1", ("c1h6",), "The rook is worth 5 and the knight only 3."),
        Ask("Which is worth more: a queen, or a rook and a bishop together?", ("queen",),
            "A rook and a bishop make 5 plus 3. A queen is 9.", others=("rook", "bishop")),
        Ask("How much are two rooks worth together?", 10, "One rook is worth 5."),
    ]),
    Lesson("check",
           "When your king could be taken on the next move, that is check, and you must do something about it. "
           "There are three ways out: move the king, put a piece in between, or take the attacker.", [
        Move("Your king is on e 1. A black rook on e 8 gives check, down the e column. Move your king out of check.",
             "4r2k/8/8/8/8/8/8/4K3 w - - 0 1", None, "Step off the e column, for example to d 1."),
        Move("The same check again, but now you have a rook on a 3. Put it in between, on e 3.",
             "4r2k/8/8/8/8/R7/8/4K3 w - - 0 1", ("a3e3",), "Say: rook to e 3."),
        Move("Once more, and now you have a bishop on b 5. Take the rook on e 8 with it.",
             "4r2k/8/8/1B6/8/8/8/4K3 w - - 0 1", ("b5e8",), "Say: bishop takes e 8."),
    ]),
    Lesson("checkmate and stalemate",
           "Check with no way out is checkmate, and wins the game. But when a player is not in check and has no legal "
           "move at all, that is stalemate, and the game is a draw.", [
        Move("Black's king is on g 8, stuck behind his own pawns on f 7, g 7 and h 7. Your king is on g 1 and your rook "
             "is on d 1. Give checkmate.", "6k1/5ppp/8/8/8/8/8/3R2K1 w - - 0 1", ("d1d8",),
             "Give check along the last row, on d 8.", "That is checkmate!"),
        Move("Black's king is on e 8. Your rook on a 7 guards the whole seventh row. Your other rook is on b 1, and your "
             "king on g 1. Give checkmate.", "4k3/R7/8/8/8/8/8/1R4K1 w - - 0 1", ("b1b8",),
             "Bring the other rook to the last row, on b 8.", "That is checkmate!"),
        Ask("Black's king is on h 8, and it is his turn. Your queen is on f 7. He is not in check, but she guards every "
            "square around him, and he has no other pieces. Is that checkmate or stalemate?", ("stalemate",),
            "He is not in check, but he can't move.", "It's stalemate, so the game is a draw.",
            fen="7k/5Q2/8/8/8/8/8/K7 b - - 0 1", others=("checkmate",)),
        Ask("Black's king is on h 8 again. Now your queen is on g 7, right next to him, and your king on g 6 protects "
            "her. Is that checkmate or stalemate?", ("checkmate",),
            "The queen gives check, he can't take her, and he has nowhere to go.", "Checkmate wins the game.",
            fen="7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", others=("stalemate",)),
    ]),
    Lesson("castling and promotion",
           "Castling brings your king to safety. He moves two squares toward a rook, and the rook jumps over him. You can "
           "castle only if neither has moved, nothing stands between them, and the king doesn't start on, cross or "
           "reach a square where he could be taken.", [
        Move("Your king is on e 1, with rooks on a 1 and h 1, and nothing in between. The h side is the king's side. "
             "Say: castle kingside.", "r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1", ("e1g1",),
             "Say: castle kingside.", "Your king is now on g 1, and the rook on f 1."),
        Move("The same position again. This time, castle to the other side, by saying: castle queenside.",
             "r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1", ("e1c1",), "Say: castle queenside.",
             "Your king is now on c 1, and the rook on d 1."),
        Move("A pawn that reaches the last row becomes another piece, usually a queen. That is called promotion. "
             "Your pawn is on a 7. Move it to a 8, and make it a queen.", "8/P7/8/8/8/8/8/8 w - - 0 1", ("a7a8q",),
             "Say: a 8, queen."),
    ]),
]

_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}


def number(text):
    """The one whole number in this text ("sixty four", "64"), or None."""
    found, tens = [], False
    for word in re.sub(r"[^a-z0-9]", " ", text.lower()).split():
        if word.isdigit() and len(word) < 4:
            found.append(int(word))
        elif word in _TENS:
            found.append(_TENS[word])
        elif word in _ONES:
            if tens and 0 < _ONES[word] < 10:
                found[-1] += _ONES[word]
            else:
                found.append(_ONES[word])
        tens = word in _TENS
    return found[0] if len(found) == 1 else None


def judge(step, speech):
    """True or False for an answer to a question, None when it wasn't one."""
    if isinstance(step.accept, int):
        said = number(speech)
        return None if said is None else said == step.accept
    if isinstance(step.accept, str):
        said = speech_moves.squares(speech)
        return None if len(said) != 1 else said[0] == step.accept
    text = re.sub(r"[^a-z ]", " ", speech.lower())
    text = re.sub(r"\b(check|stale|still|steel) ?mate\b", lambda m: ("check" if m[1] == "check" else "stale") + "mate", text)
    said = {w for w in step.accept + step.others if re.search(rf"\b{w}s?\b", text)}
    if not said:
        return None
    # "a rook and a bishop" names the other choice
    return said <= set(step.accept)


def asked_for(speech):
    """The lesson number in "lesson five", or None."""
    match = re.search(r"\blessons?\b(.*)", speech.lower())
    chosen = number(match[1].replace(" to ", " two ").replace(" for ", " four ") if match else "")
    return chosen if chosen and 1 <= chosen <= len(LESSONS) else None
