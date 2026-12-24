"""Lessons by phone: the lesson texts and boards, and whole lessons taken through simulated calls."""
import chess
import pytest

import app as server
import lessons
from models import Practice, User, db
from test_puzzles import spoken

ME = "15550001111"
STEPS = [(n, i, step) for n, lesson in enumerate(lessons.LESSONS, 1) for i, step in enumerate(lesson.steps)]
MOVES = [s for s in STEPS if isinstance(s[2], lessons.Move)]
ASKS = [s for s in STEPS if isinstance(s[2], lessons.Ask)]


def row():
    db.session.expire_all()
    return db.session.get(Practice, ME)


def done():
    db.session.expire_all()
    return db.session.get(User, ME).lessons_done


@pytest.fixture
def lesson(phone):
    """Start this lesson, optionally at a later try."""
    def start(number, at=0):
        p = phone()
        p.call("lesson")
        p.heard = p.say(f"lesson {number}")
        if at:
            row().ply = at
            db.session.commit()
        return p
    return start


# ── The lessons themselves ──

def test_there_are_twelve_lessons_with_a_few_tries_each():
    assert len(lessons.LESSONS) == 12
    assert all(2 <= len(lesson.steps) <= 4 for lesson in lessons.LESSONS)


@pytest.mark.parametrize("number,at,step", MOVES)
def test_accepted_moves_are_legal(number, at, step):
    board = chess.Board(step.fen)
    assert board.turn == chess.WHITE
    for uci in step.accept or ():
        assert chess.Move.from_uci(uci) in board.legal_moves


def test_boards_do_what_the_text_says():
    def board(number, at, played=True):
        step = lessons.LESSONS[number - 1].steps[at]
        b = chess.Board(step.fen)
        if played and isinstance(step, lessons.Move):
            b.push_uci(step.accept[0])
        return b
    assert board(11, 0).is_checkmate() and board(11, 1).is_checkmate()
    assert board(11, 2).is_stalemate() and board(11, 3).is_checkmate()
    assert all(board(10, at, played=False).is_check() for at in range(3))
    mates = [m for at in (0, 1) for b in [board(11, at, played=False)] for m in b.legal_moves
             if (b.push(m), b.is_checkmate(), b.pop())[1]]
    assert len(mates) == 2  # no other checkmate that would be called wrong


@pytest.mark.parametrize("said,expected", [("sixty four", 64), ("64", 64), ("it's ten", 10), ("one two", None), ("many", None)])
def test_numbers(said, expected):
    assert lessons.number(said) == expected


@pytest.mark.parametrize("at,said,expected", [
    (2, "still mate", True), (2, "stale mate", True), (2, "check mate", False), (2, "checkmate or stalemate", False),
    (2, "umbrella", None), (3, "checkmate", True)])
def test_checkmate_or_stalemate(at, said, expected):
    assert lessons.judge(lessons.LESSONS[10].steps[at], said) is expected


# ── Every try, by voice ──

@pytest.mark.parametrize("number,at,step", MOVES)
def test_only_the_accepted_moves_are_right(lesson, number, at, step):
    board = chess.Board(step.fen)
    lesson(number, at)
    for move in board.legal_moves:
        with server.app.test_request_context():
            server.request.caller_phone, server.request.call_sid = ME, "CA1"
            heard = server._lesson_move(row(), board, move).get_data(as_text=True)
        db.session.expire_all()
        right = step.accept is None or move.uci() in step.accept
        assert ("not what I asked" in heard) != right, move
        if right:
            lesson(number, at)


@pytest.mark.parametrize("number,at,step", MOVES)
def test_every_try_can_be_answered_by_voice(lesson, number, at, step):
    board = chess.Board(step.fen)
    p = lesson(number, at)
    move = chess.Move.from_uci(step.accept[0]) if step.accept else next(iter(board.legal_moves))
    before = row().step
    p.say(spoken(board, move))
    now = row()
    assert now.wrong == 0 and now.step > before and (now.ply == at + 1 or now.kind == "puzzle")


@pytest.mark.parametrize("number,at,step", ASKS)
def test_every_question(lesson, number, at, step):
    p = lesson(number, at)
    wrong = {str: "h 8", int: "seven"}.get(type(step.accept)) or step.others[0]
    assert "Not quite" in p.say(wrong) and row().ply == at
    right = " ".join(step.accept) if isinstance(step.accept, str) else str(step.accept) if isinstance(step.accept, int) else step.accept[0]
    p.say(right)
    assert row().ply == at + 1


# ── Through a call ──

def test_a_whole_lesson_and_the_next(lesson):
    p = lesson(3)
    assert "Lesson 3: the rook" in p.heard
    p.say("rook a 8")
    p.say("rook f 8")
    heard = p.say("rook f 4")
    assert "That was lesson 3. Shall we go on with lesson 4, the bishop?" in heard and done() == 3
    assert "Lesson 4: the bishop" in p.say("yes")


def test_which_rook(lesson):
    p = lesson(2, at=2)
    assert "Which rook" in p.say("rook to d 1")
    assert "That was lesson 2" in p.say("the one on a 1")


def test_only_the_square_is_understood_and_corrected(lesson):
    assert "say the piece too: Rook a 8" in lesson(3).say("a 8")


def test_promotion(lesson):
    p = lesson(12, at=2)
    assert "Which piece" in p.say("a 8")
    assert "Try again" in p.say("knight")
    p.say("a 8")
    assert "last lesson" in p.press("1")


def test_wrong_and_impossible_moves(lesson):
    p = lesson(3)
    assert "not what I asked" in p.say("rook a 5")
    heard = p.say("rook b 7")
    assert "isn't possible" in heard and "show me the answer" in heard
    assert "Very good" in p.say("rook a 8") or row().ply == 1


@pytest.mark.parametrize("key,said,expected", [("1", "repeat", "Move it to a 8"), ("2", "hint", "straight lines"),
                                               ("3", "show me the answer", "The answer is Rook a 8")])
def test_the_same_keys_as_in_a_puzzle(lesson, key, said, expected):
    assert expected in lesson(3).press(key)
    assert expected in lesson(3).say(said)


@pytest.mark.parametrize("said", ["stop", "I want to play a game"])
def test_stopping(lesson, said):
    assert "a game, a puzzle or a lesson" in lesson(3).say(said) and row() is None


def test_unclear_answers(lesson):
    assert "didn't catch that" in lesson(3).say("umbrella") and "didn't catch that" in lesson(1).say("umbrella")


def test_lessons_follow_the_progress(phone):
    p = phone()
    p.call("lesson")
    assert row().item == "1"
    db.session.get(User, ME).lessons_done = 4
    db.session.commit()
    p = phone()
    p.call(None)
    p.say("no")
    assert "Lesson 5: the queen" in p.say("a lesson")


def test_an_earlier_lesson_does_not_lower_the_progress(lesson):
    p = lesson(3, at=2)
    db.session.get(User, ME).lessons_done = 7
    db.session.commit()
    p.say("rook f 4")
    assert done() == 7


def test_after_the_last_lesson_comes_a_puzzle(lesson):
    p = lesson(12, at=2)
    assert "Now try a real puzzle" in p.say("a 8 queen")
    assert row().kind == "puzzle" and done() == 12
    p.say("stop")
    assert "finished all twelve" in p.say("lesson")
    assert "Lesson 3" in p.say("lesson three")


def test_the_last_lesson_without_puzzles(lesson, monkeypatch):
    monkeypatch.setattr(server, "_library", {})
    p = lesson(12, at=2)
    old = p.action
    assert "play a game?" in p.say("a 8 queen")
    p.action = old
    assert "play a game?" in p.say("a 8 queen")


def test_a_dropped_call_goes_on(lesson, phone):
    lesson(3).say("rook a 8")
    p = phone()
    assert "go on with your lesson" in p.call(None)
    assert "Now your rook is on a 8" in p.say("yes")


def test_quiet_spells(lesson):
    p = lesson(3)
    assert "Still thinking" in p.stay_silent()
    p.stay_silent()
    assert "keep your lesson" in p.stay_silent() and p.hung_up


def test_a_repeated_answer_counts_once(lesson):
    p = lesson(3)
    old = p.action
    p.say("rook a 8")
    p.action = old
    assert "Now your rook is on a 8" in p.say("rook a 8") and row().ply == 1


def test_from_a_lesson_to_a_puzzle_and_back(lesson):
    p = lesson(3)
    assert "Here is a puzzle" in p.say("a puzzle please")
    assert "Lesson 2" in p.say("lesson two")


@pytest.mark.parametrize("answer,expected", [("a lesson", "Lesson 1"), ("yes", "Lesson 1"), ("let's play", None), ("no", None)])
def test_beginners_are_offered_a_lesson(phone, answer, expected):
    p = phone()
    p.call("game")
    assert "short lesson first" in p.say("new")
    heard = p.say(answer)
    if expected:
        assert expected in heard
    else:
        assert row() is None and "new to chess" not in heard and "White" in heard


def test_a_silent_beginner_gets_a_game(phone):
    p = phone()
    p.call("game")
    p.say("new")
    assert "White" in p.stay_silent()


def test_no_lesson_during_a_game(phone):
    p = phone()
    p.call("game")
    p.say("casual")
    assert "finish this game first" in p.say("lesson") and row() is None


def test_a_repeated_last_answer_is_not_an_error(lesson):
    p = lesson(1, at=3)
    address = p.action
    assert "That was lesson 1" in p.say("64")
    again = p._request(address, SpeechResult="64")
    assert "went wrong" not in again and "lesson 2" in again
    assert done() == 1
