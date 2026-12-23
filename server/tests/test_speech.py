"""What a caller says -> what happens on the board."""
import pytest

DIGIT_PHRASES = [
    ("", "e4", "e2e4"), ("", "pawn to e 4", "e2e4"), ("", "e2 to e4", "e2e4"),
    ("", "echo four", "e2e4"), ("", "delta 4", "d2d4"), ("", "see 4", "c2c4"), ("", "before", "b2b4"),
    ("", "knight to f3", "g1f3"), ("", "night f3", "g1f3"), ("", "N F 3", "g1f3"),
    ("", "knight to charlie 3", "b1c3"),
    ("e4 d5", "e takes d5", "e4d5"), ("e4 d5", "e4 takes d5", "e4d5"),
    ("e4 e5 Nf3 Nc6", "knight takes e5", "f3e5"), ("e4 e5 Nf3 Nc6", "bishop to b5", "f1b5"),
    ("e4 e5 Nf3 Nc6 Bc4 Bc5", "castle", "e1g1"), ("e4 e5 Nf3 Nc6 Bc4 Bc5", "O-O", "e1g1"),
    ("d4 d5 Nc3 Nc6 Bf4 Bf5 Qd2 Qd7", "castle queenside", "e1c1"),
    ("d4 d5 Nf3 Nf6 e3 e6", "knight b to d2", "b1d2"),
    ("e3 d5 b3 c5 Bd3 c4 a3 h6", "bishop takes c4", "d3c4"),
]


@pytest.mark.parametrize("moves,said,uci", DIGIT_PHRASES)
def test_phrase_plays_move(phone, seed, played, moves, said, uci):
    gid = seed(moves)
    phone().say(said)
    assert played(gid)[len(moves.split())] == uci


NUMBER_WORDS = [
    ("", "d four", "d2d4"), ("", "c four", "c2c4"), ("", "a four", "a2a4"), ("", "e three", "e2e3"),
    ("", "charlie four", "c2c4"), ("", "knight f three", "g1f3"),
    ("", "knight to foxtrot three", "g1f3"), ("", "e for", "e2e4"),
    ("e4 d5", "echo takes delta five", "e4d5"), ("e4 e5 Nf3 Nc6", "bishop bravo five", "f1b5"),
    ("e4 e5 Nf3 Nc6 Bc4 Bc5 O-O Nf6", "rook echo one", "f1e1"),
]


@pytest.mark.xfail(strict=True, reason="number words are only handled for a few squares")
@pytest.mark.parametrize("moves,said,uci", NUMBER_WORDS)
def test_number_words(phone, seed, played, moves, said, uci):
    gid = seed(moves)
    phone().say(said)
    assert played(gid)[len(moves.split()):][:1] == [uci]


@pytest.mark.xfail(strict=True, reason="lower-casing SAN makes 'bxc4' and 'Bxc4' identical")
@pytest.mark.parametrize("said", ["b takes c4", "b3 takes c4", "bravo takes c4"])
def test_b_pawn_is_not_a_bishop(phone, seed, played, said):
    gid = seed("e3 d5 b3 c5 Bd3 c4 a3 h6")
    phone().say(said)
    assert played(gid)[8] == "b3c4"


@pytest.mark.parametrize("said", ["maybe knight to f3", "knight f3 I think"])
def test_unfamiliar_words_ask_first(phone, seed, played, said):
    gid = seed()
    p = phone()
    assert "I heard Knight f 3" in p.say(said)
    assert played(gid) == []
    p.say("yes")
    assert played(gid)[0] == "g1f3"


@pytest.mark.parametrize("answer", ["no", "cancel", "no try again"])
def test_confirmation_can_be_refused(phone, seed, played, answer):
    gid = seed()
    p = phone()
    p.say("maybe knight to f3")
    p.say(answer)
    assert played(gid) == []


@pytest.mark.xfail(strict=True, reason="'play' counts as yes even after 'no'")
def test_no_dont_play_it_means_no(phone, seed, played):
    gid = seed()
    p = phone()
    p.say("maybe knight to f3")
    p.say("no don't play it")
    assert played(gid) == []


@pytest.mark.parametrize("answer", ["b1", "the one on b 1"])
def test_two_knights_asks_which(phone, seed, played, answer):
    gid = seed("d4 d5 Nf3 Nf6 e3 e6")
    p = phone()
    assert p.say("knight to d2").startswith("Which knight?")
    p.say(answer)
    assert played(gid)[6] == "b1d2"


def test_which_menu_key_one_does_not_resign(phone, seed, game, played):
    gid = seed("d4 d5 Nf3 Nf6 e3 e6")
    p = phone()
    p.say("knight to d2")
    p.press("1")
    assert game(gid).result == "*"
    assert played(gid)[6] in ("b1d2", "f3d2")


@pytest.mark.xfail(strict=True, reason="number words are not understood in the 'which' answer")
def test_which_answer_in_words(phone, seed, played):
    gid = seed("d4 d5 Nf3 Nf6 e3 e6")
    p = phone()
    p.say("knight to d2")
    p.say("bravo one")
    assert played(gid)[6:7] == ["b1d2"]


PROMOTION = "a4 b5 axb5 a6 bxa6 Bb7 axb7 Nc6"


@pytest.mark.parametrize("answer,piece", [("queen", "q"), ("rook", "r"), ("bishop", "b"), ("knight", "n")])
def test_promotion(phone, seed, played, answer, piece):
    gid = seed(PROMOTION)
    p = phone()
    assert "Which piece would you like" in p.say("b8")
    p.say(answer)
    assert played(gid)[8] == "b7b8" + piece


@pytest.mark.xfail(strict=True, reason="a capturing promotion is treated as four different pawns")
def test_promotion_by_capture(phone, seed, played):
    gid = seed(PROMOTION)
    p = phone()
    assert "Which piece would you like" in p.say("b takes a8")
    p.say("knight")
    assert played(gid)[8] == "b7a8n"


@pytest.mark.parametrize("said", ["resign", "I resign"])
def test_resign(phone, seed, game, said):
    gid = seed("e4 e5")
    assert "You resigned" in phone().say(said)
    assert game(gid).result == "0-1"


@pytest.mark.xfail(strict=True, reason="commands match anywhere inside a sentence")
@pytest.mark.parametrize("said", ["I don't want to resign", "what are the drawbacks"])
def test_mentioning_a_command_does_not_end_the_game(phone, seed, game, said):
    gid = seed("e4 e5")
    phone().say(said)
    assert game(gid).result == "*"


@pytest.mark.parametrize("said", ["takeback", "take back", "undo"])
def test_takeback(phone, seed, played, said):
    gid = seed("e4 e5 Nf3 Nc6")
    phone().say(said)
    assert played(gid) == ["e2e4", "e7e5"]


@pytest.mark.xfail(strict=True, reason="only the exact words 'take back' and 'undo' are known")
@pytest.mark.parametrize("said", ["take that back", "take it back"])
def test_natural_takeback(phone, seed, played, said):
    gid = seed("e4 e5 Nf3 Nc6")
    phone().say(said)
    assert played(gid) == ["e2e4", "e7e5"]


@pytest.mark.parametrize("said,heard", [
    ("what's on e4", "e4: white pawn"), ("last move", "Black played e 5"),
    ("whose turn", "White to move, move 2"), ("repeat position", "King on e1"),
    ("opponent's pieces", "King on e8"), ("help", "You can say a move like"),
    ("hint", "You have 2 hints left"),
])
def test_questions_do_not_move_pieces(phone, seed, played, said, heard):
    gid = seed("e4 e5")
    assert heard in phone().say(said)
    assert played(gid) == ["e2e4", "e7e5"]


@pytest.mark.parametrize("said", ["queen to h7", "banana"])
def test_impossible_or_unknown_speech_plays_nothing(phone, seed, played, said):
    gid = seed()
    assert "not a legal move" in phone().say(said)
    assert played(gid) == []


@pytest.mark.xfail(strict=True, reason="after a pause the keypad falls back to 1 = resign")
@pytest.mark.parametrize("moves,said", [("", "maybe knight to f3"), (PROMOTION, "b8")])
def test_late_key_one_answers_the_question(phone, seed, game, played, moves, said):
    gid = seed(moves)
    p = phone()
    p.say(said)
    p.call()  # what Twilio does when the prompt times out
    p.press("1")
    assert game(gid).result == "*"
    assert len(played(gid)) > len(moves.split())


@pytest.mark.xfail(strict=True, reason="any sentence containing 'castle' castles")
@pytest.mark.parametrize("said", ["don't castle", "can I castle"])
def test_mentioning_castling_does_not_castle(phone, seed, played, said):
    gid = seed("e4 e5 Nf3 Nc6 Bc4 Bc5")
    phone().say(said)
    assert len(played(gid)) == 6
