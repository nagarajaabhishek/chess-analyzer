"""Friend games by phone, heard from both sides."""
import threading
from datetime import datetime, timedelta, timezone

import chess
import pytest

import app as server
from conftest import CALLER, FRIEND, digits
from models import Game, User, db

W, B = digits(CALLER), digits(FRIEND)
WHITE_MATES = "e4 e5 Qh5 Nc6 Bc4 Nf6"
BLACK_MATES = "f3 e5 g4"
PROMOTION = "a4 b5 axb5 a6 bxa6 Bb7 axb7 Nc6"


@pytest.fixture
def players(phone):
    return phone(CALLER), phone(FRIEND)


@pytest.fixture
def start(seed):
    return lambda moves="", **fields: seed(moves, number=CALLER, opponent=FRIEND, **fields)


@pytest.fixture
def ratings():
    def _ratings():
        db.session.expire_all()
        return tuple(db.session.get(User, p).elo for p in (W, B))
    return _ratings


@pytest.fixture
def texts(monkeypatch):
    sent = []
    monkeypatch.setattr(server, "send_postgame_sms", lambda to, gid, result, moves: sent.append((to, result)))
    return sent


@pytest.fixture
def challenge(client, sign_in):
    def _challenge(challenger=CALLER, friend=FRIEND):
        who, headers = sign_in(challenger)
        server.otp_rate_limits.clear()
        return client.post("/api/voice/challenge", json={"phone": who, "opponent_phone": friend}, headers=headers)
    return _challenge


def make_quiet(game_id, **ago):
    game = db.session.get(Game, game_id)
    game.last_activity_at = game.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(**ago)
    db.session.commit()


# ── Hearing your own game ──

def test_first_challenge_heard_from_both_sides(players, challenge, played):
    gid = challenge().get_json()["game_id"]
    white, black = players
    heard = black.call()
    assert "Player 1111 challenged you to a game. You are playing Black. To make a move, just say it" in heard
    assert "Waiting for Player 1111 to move" in heard and "within a day" in heard
    assert "Press 1 to cancel the challenge" in heard
    assert "You are playing White against Player 2222" in white.call()
    heard = white.say("e4")
    assert "Ok, you played e 4." in heard and "Waiting for Player 2222" in heard
    assert black.stay_silent() == "Player 1111 played e 4. What is your move?"
    heard = black.say("e5")
    assert "Ok, you played e 5." in heard and "within 3 days" in heard and "Press 1 to resign" in heard
    assert "Player 2222 played e 5. What is your move?" in white.stay_silent()
    assert "Welcome" not in white.say("knight f3") + black.stay_silent()
    assert played(gid) == ["e2e4", "e7e5", "g1f3"]


def test_board_questions_use_the_callers_side(players, start):
    start("e4 e5 Nf3 d6 Nxe5 dxe5")
    white, black = players
    assert "King on e8" in black.say("repeat position")
    assert "King on e1" in black.say("opponent's pieces")
    assert "King on e1" in white.say("repeat position")
    assert "up 2 in material" in black.say("whose turn")
    assert "down 2 in material" in white.say("whose turn")


def test_question_while_waiting_is_answered(players, start):
    start("e4 e5 Nf3")
    white, _ = players
    white.call()
    heard = white.say("what's on e4")
    assert "e4: white pawn" in heard and "Waiting for Player 2222" in heard


def test_help_leaves_out_what_friend_games_lack(players, start):
    start("e4 e5")
    heard = players[0].say("help")
    assert "hint" not in heard and "takeback" not in heard and "offer a draw" in heard


# ── Endings and ratings ──

@pytest.mark.parametrize("moves,said,winner,result", [
    (WHITE_MATES, "h5 to f7", 0, "1-0"), (BLACK_MATES, "queen to h4", 1, "0-1")])
def test_checkmate_from_both_sides(players, start, game, ratings, texts, moves, said, winner, result):
    gid = start(moves)
    win, lose = players[winner], players[1 - winner]
    lose.call()
    heard = win.say(said)
    assert "Congratulations! You win. Your rating changed by +16 to 1016" in heard and "I win" not in heard
    assert "against me, Thara" in heard
    assert game(gid).result == result
    assert ratings() == ((1016, 984) if winner == 0 else (984, 1016))
    heard = lose.stay_silent()
    assert "checkmate. You lost. Your rating is now 984." in heard
    assert "is over. They played Queen" in heard
    assert texts == [((W, B)[winner], "You won by checkmate.")]
    assert "is over" not in lose.call()


def test_resignation_from_both_sides(players, start, game, ratings, texts):
    gid = start("e4 e5")
    white, black = players
    assert "You resigned. The game is over. Your rating changed by -16 to 984." in black.press("1")
    assert "They resigned. You won. Your rating is now 1016." in white.call()
    assert ratings() == (1016, 984) and texts == [(B, "You resigned.")]
    assert 'Termination "resignation"' in game(gid).pgn and 'Result "1-0"' in game(gid).pgn


@pytest.mark.parametrize("say", ["resign", "cancel", "cancel the challenge", None])
@pytest.mark.parametrize("moves", ["", "e4"])
def test_cancelling_before_both_moved_is_unrated(players, start, game, ratings, moves, say):
    gid = start(moves)
    white, black = players
    black.call()
    assert "The challenge is cancelled." in (black.say(say) if say else black.press("1"))
    assert game(gid).result == "aborted" and ratings() == (1000, 1000)
    heard = white.call()
    assert "Your challenge with Player 2222 was cancelled or expired." in heard and "draw" not in heard


def test_cancel_does_not_resign_a_started_game(players, start, game):
    gid = start("e4 e5")
    assert "say: I resign" in players[0].say("cancel")
    assert game(gid).result == "*"


def test_a_check_during_the_final_move_changes_ratings_once(players, start, ratings, monkeypatch):
    """The friend's phone checks in from another thread while the mate is being saved."""
    start(BLACK_MATES)
    white, black = players
    white.call()
    heard, original, checks = [], server._apply_ratings, []

    def slow(game, result):
        def check():
            with server.app.app_context():
                heard.append(white.stay_silent())
        checks.append(threading.Thread(target=check))
        checks[0].start()
        checks[0].join(0.2)
        assert not heard  # it has to wait for the result
        return original(game, result)

    monkeypatch.setattr(server, "_apply_ratings", slow)
    black.say("queen to h4")
    checks[0].join(5)
    assert len(checks) == 1 and ratings() == (984, 1016)
    assert "You lost. Your rating is now 984." in heard[0]


def test_a_finished_game_cannot_be_finished_again(start, game, ratings):
    gid = start("e4 e5")
    board = chess.Board()
    assert "+16" in server._finish_game(game(gid), board, "1-0", "resignation", W)
    assert server._finish_game(game(gid), board, "0-1", "resignation", B) is None
    assert game(gid).result == "1-0" and ratings() == (1016, 984)


def test_playing_only_as_black_is_not_a_new_caller(players, start, ratings):
    start("e4 e5")
    _, black = players
    black.press("1")
    heard = black.say("yes")
    assert "Starting a new game" in heard and "are you new to chess" not in heard
    black.client.post("/api/voice/calibrate", data={"From": FRIEND, "Digits": "3"})
    assert ratings()[1] == 984


def test_unanswered_challenge_still_counts_as_new(players, start):
    start()
    _, black = players
    black.call()
    black.press("1")
    assert "are you new to chess" in black.say("yes")


# ── Only the position the caller heard ──

def test_late_cancel_does_not_become_a_resignation(players, start, game, ratings):
    gid = start("e4")
    white, black = players
    assert "cancel the challenge" in white.call()
    black.say("e5")
    assert white.press("1") == "Player 2222 played e 5. What is your move?"
    assert game(gid).result == "*" and ratings() == (1000, 1000)


def test_move_spoken_before_hearing_the_reply_is_not_played(players, start, played):
    gid = start("e4 e5 Nf3")
    white, black = players
    white.call()
    black.say("knight c6")
    assert "Player 2222 played Knight c 6. What is your move?" in white.say("d4")
    assert len(played(gid)) == 4


@pytest.mark.parametrize("heard", ["", "x", "1.2.3", "-1.0.0", "99999.0.0", "2.0", "2.0.0&heard=1"])
def test_invalid_heard_values(client, start, played, heard):
    gid = start("e4 e5")
    assert client.post(f"/api/voice?heard={heard}", data={"From": CALLER}).status_code == 200
    client.post(f"/api/voice/process_move?heard={heard}", data={"From": CALLER, "SpeechResult": "d4"})
    assert len(played(gid)) == 3 or heard == "99999.0.0"


def test_move_after_the_friend_resigned(players, start, played):
    gid = start("e4 e5")
    white, black = players
    white.call()
    black.say("resign")
    heard = white.say("knight f3")
    assert "They resigned. You won." in heard and "No active game" not in heard
    assert played(gid) == ["e2e4", "e7e5"]


def test_key_after_the_friend_game_ended_does_not_touch_a_thara_game(players, start, seed, game):
    start("e4 e5")
    white, black = players
    white.call()
    black.say("resign")
    thara = seed("d4 d5")
    white.press("1")
    assert game(thara).result == "*"


# ── Draw offers ──

def test_draw_offered_and_accepted(players, start, game, ratings, texts):
    gid = start("e4 e5 Nf3")
    white, black = players
    white.call()
    assert "Draw offered. If they play on, they have declined." in black.say("offer a draw")
    assert "Player 2222 offers a draw" in white.stay_silent()
    assert "offers a draw" not in white.stay_silent() + white.say("what's on e4")
    assert "Draw accepted" in white.press("2")
    assert game(gid).result == "1/2-1/2" and ratings() == (1000, 1000)
    assert "You agreed a draw. Your rating is now 1000." in black.call()
    assert texts == [(W, "You agreed a draw.")]


@pytest.mark.parametrize("said", ["accept", "I accept", "accept the draw", "draw", "offer a draw"])
def test_ways_to_accept(players, start, game, said):
    gid = start("e4 e5")
    white, black = players
    black.say("draw")
    white.call()
    white.say(said)
    assert game(gid).result == "1/2-1/2"


@pytest.mark.parametrize("said,reply", [
    ("no", "Okay, play on."), ("decline", "Okay, play on."), ("decline the draw", "Okay, play on."),
    ("no draw", "Okay, play on."), ("yes", "To accept the draw, say"), ("is it a draw", "I heard the word draw")])
def test_answers_that_do_not_end_the_game(players, start, game, said, reply):
    gid = start("e4 e5")
    white, black = players
    black.say("draw")
    white.call()
    assert reply in white.say(said)
    assert game(gid).result == "*"


def test_offer_must_be_heard_before_it_is_accepted_or_declined(players, start, game):
    gid = start("e4 e5")
    white, black = players
    white.call()
    black.say("draw")
    assert "Player 2222 offers a draw" in white.press("2")
    assert game(gid).result == "*"
    black.say("resign")


def test_playing_on_declines_only_an_offer_that_was_heard(players, start, game):
    gid = start("e4 e5")
    white, black = players
    white.call()
    black.say("draw")
    assert "Player 2222 offers a draw" in white.say("knight f3")  # moved without having heard it
    assert game(gid).draw_offered_by == B
    black.call()
    black.say("knight c6")
    assert game(gid).draw_offered_by == B  # the offerer's own move keeps it
    white.stay_silent()
    white.say("bishop c4")
    assert game(gid).draw_offered_by is None


def test_you_cannot_accept_or_repeat_your_own_offer(players, start, game):
    gid = start("e4 e5")
    white, _ = players
    white.say("draw")
    for again in (lambda: white.press("2"), lambda: white.say("accept the draw"), lambda: white.say("draw")):
        assert "You already offered a draw." in again()
    assert game(gid).result == "*"


def test_accept_without_an_offer_makes_none(players, start, game):
    gid = start("e4 e5")
    assert "There is no draw offer." in players[0].say("accept the draw")
    assert game(gid).draw_offered_by is None


def test_no_draw_before_both_have_moved(players, start, game):
    gid = start("e4")
    assert "once you have both moved" in players[0].say("offer a draw")
    assert game(gid).draw_offered_by is None


def test_offer_waits_while_a_move_question_is_open(players, start, played, game):
    gid = start(PROMOTION)
    white, black = players
    white.call()
    assert "Which piece would you like" in white.say("b8")
    black.say("draw")
    assert "offers a draw" not in white.stay_silent()
    heard = white.press("2")  # rook, not "accept"
    assert played(gid)[-1] == "b7b8r" and game(gid).result == "*"
    assert "Player 2222 offers a draw" in heard


def test_answering_a_question_after_hearing_the_offer_declines_it(players, start, game):
    gid = start("e4 e5")
    white, black = players
    black.say("draw")
    white.call()
    white.say("maybe knight f3")
    white.say("yes")
    assert game(gid).draw_offered_by is None and game(gid).result == "*"


# ── Silence ──

@pytest.mark.parametrize("who,reminder,polls,goodbye", [
    (1, "Still waiting.", 36, "Player 1111 has not moved yet."),
    (0, "It is still your turn.", 120, "I haven't heard a move.")])
def test_silence_is_quiet_then_reminds_then_hangs_up(players, start, game, who, reminder, polls, goodbye):
    gid = start("e4 e5")
    p = players[who]
    p.call()
    assert p.stay_silent(5) == ""
    assert p.stay_silent() == reminder
    p.stay_silent(polls - 7)
    assert not p.hung_up
    heard = p.stay_silent()
    assert goodbye in heard and "Call back within 3 days" in heard and p.hung_up
    assert game(gid).result == "*"


def test_speaking_starts_the_wait_again(players, start):
    start("e4 e5")
    _, black = players
    black.call()
    black.stay_silent(35)
    assert "Waiting for Player 1111" in black.say("hello")
    black.stay_silent(35)
    assert not black.hung_up


# ── Quiet games ──

@pytest.mark.parametrize("moves,loser", [("e4 e5", 0), ("e4 e5 Nf3", 1)])
def test_three_days_without_a_move_loses(players, start, game, ratings, moves, loser):
    gid = start(moves)
    make_quiet(gid, days=2, hours=23)
    assert "is over" not in players[loser].call()
    make_quiet(gid, days=3, hours=1)
    assert "You did not move for 3 days. You lost. Your rating is now 984." in players[loser].call()
    assert "did not move for 3 days. You won. Your rating is now 1016." in players[1 - loser].call()
    assert game(gid).result == ("0-1" if loser == 0 else "1-0")
    assert ratings() == ((984, 1016) if loser == 0 else (1016, 984))


def test_quiet_game_from_before_the_limit_is_unrated(players, start, game, ratings):
    gid = start("e4 e5")
    game(gid).pgn = "1. e4 e5 *"
    make_quiet(gid, days=40)
    assert "closed without a result. Your rating did not change." in players[0].call()
    assert game(gid).result == "aborted" and ratings() == (1000, 1000)


def test_old_game_does_not_gain_the_limit_by_going_on(players, start, game):
    gid = start("e4 e5")
    game(gid).pgn = "1. e4 e5 *"
    db.session.commit()
    players[0].say("knight f3")
    assert "TimeControl" not in game(gid).pgn


@pytest.mark.parametrize("moves", ["", "e4"])
def test_unanswered_challenge_expires_after_a_day(players, start, game, ratings, moves):
    gid = start(moves)
    make_quiet(gid, hours=23)
    players[0].call()
    assert game(gid).result == "*"
    make_quiet(gid, hours=25)
    assert "cancelled or expired" in players[0].call()
    assert ratings() == (1000, 1000)


def test_finished_board_left_open_is_settled_once(players, start, game, ratings):
    gid = start("f3 e5 g4 Qh4")
    assert "They played Queen h 4, checkmate. You lost." in players[0].call()
    assert game(gid).result == "0-1" and ratings() == (984, 1016)
    assert "checkmate. You lost" not in players[1].call()
    assert ratings() == (984, 1016)


# ── Nothing else ends a started game ──

def test_web_call_and_play_again_lead_into_the_friend_game(client, players, start, game):
    gid = start("e4 e5")
    for url, data in [("/api/voice", {"force_new": "1", "elo": "800"}), ("/api/voice/play_again", {"Digits": "1"})]:
        client.post(url, data={"From": CALLER, **data})
        assert game(gid).result == "*"


def test_accept_on_the_website_joins_the_challenge(client, start, game):
    gid = start()
    heard = client.post("/api/voice", data={"From": FRIEND, "force_new": "1"}).data
    assert b"Player 1111 challenged you" in heard and game(gid).result == "*"


def test_challenging_someone_else_does_not_end_a_started_game(start, game, challenge):
    gid = start("e4 e5")
    for challenger, friend in ((CALLER, "+15550003333"), (FRIEND, "+15550003333"), ("+15550003333", CALLER), (CALLER, FRIEND)):
        assert challenge(challenger, friend).status_code == 409
    assert game(gid).result == "*"


@pytest.mark.parametrize("moves,status,listed", [("", 200, 1), ("e4", 200, 1), ("e4 e5", 409, 0), ("e4 e5 Nf3 Nc6", 409, 0)])
def test_decline_only_before_answering(client, start, game, sign_in, moves, status, listed):
    gid = start(moves)
    who, headers = sign_in(FRIEND)
    pending = client.get("/api/voice/pending_challenges", query_string={"phone": who}, headers=headers).get_json()
    assert len(pending["challenges"]) == listed
    reply = client.post("/api/voice/decline_challenge", json={"phone": who, "game_id": gid}, headers=headers)
    assert reply.status_code == status
    assert game(gid).result == ("aborted" if status == 200 else "*")


def test_old_result_and_an_open_game(players, start, game):
    old = start("e4 e5")
    players[1].say("resign")
    new = start("d4 d5")
    heard = players[0].call()
    assert "They resigned. You won." in heard and "Player 2222 played d 5. What is your move?" in heard
    players[0].say("yes")
    assert game(new).result == "*" and game(old).result == "1-0"


def test_news_before_a_thara_game(players, start, seed):
    start("e4 e5")
    players[1].say("resign")
    seed("d4 d5")
    heard = players[0].call()
    assert "They resigned. You won." in heard and "It is your turn. What is your move?" in heard


# ── Challenges ──

def test_crossed_challenges_leave_one_open_game(challenge, sign_in, client):
    tokens = [sign_in(n) for n in (CALLER, FRIEND)]
    ready = threading.Barrier(2)

    def send(i):
        who, headers = tokens[i]
        ready.wait()
        server.app.test_client().post(
            "/api/voice/challenge", json={"phone": who, "opponent_phone": tokens[1 - i][0]}, headers=headers)

    for _ in range(5):
        threads = [threading.Thread(target=send, args=(i,)) for i in (0, 1)]
        [t.start() for t in threads]
        [t.join(10) for t in threads]
        assert db.session.query(Game).filter_by(result="*").count() == 1
        db.session.rollback()


def test_rechallenge_replaces_quietly_and_texts_once(players, challenge, monkeypatch):
    invites = []
    monkeypatch.setattr(server, "send_challenge_invite_sms", lambda *a: invites.append(a))
    assert challenge().status_code == challenge().status_code == 200
    heard = players[1].call()
    assert "cancelled" not in heard and "Player 1111 challenged you" in heard
    assert invites == [(B, W)]


def test_replaced_challenge_is_announced_to_the_other_friend(phone, challenge):
    challenge(CALLER, "+15550003333")
    challenge(CALLER, FRIEND)
    assert "Your challenge with Player 1111 was cancelled" in phone("+15550003333").call()


def test_nested_lock_keeps_unsaved_work():
    with server._live_games():
        db.session.add(User(phone_number="15550009999"))
        server.find_active_live_game(W)
        db.session.commit()
    assert db.session.get(User, "15550009999")
    with pytest.raises(ValueError), server._live_games():
        raise ValueError
    assert server._live_games_depth == 0


def test_tharas_move_is_stored(phone, seed, played):
    gid = seed("e4")
    phone().call()
    assert len(played(gid)) == 2


# ── Website and texts ──

def test_both_players_see_the_game_on_the_website(client, start, sign_in):
    start("e4 e5")
    names = []
    for number in (CALLER, FRIEND):
        who, headers = sign_in(number)
        [listed] = client.get("/api/games", query_string={"phone": who}, headers=headers).get_json()["games"]
        names.append((listed["white_player"], listed["black_player"]))
    assert names[1] == ("Player 1111", "You")


def test_recap_respects_opt_out(monkeypatch):
    started = []
    for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER"):
        monkeypatch.setattr(server, name, "test")
    monkeypatch.setattr(server.threading, "Thread", lambda **k: started.append(k) or threading.Event())
    monkeypatch.setattr(threading.Event, "start", lambda self: None, raising=False)
    db.session.add_all([User(phone_number=W, sms_opt_out=True), User(phone_number=B)])
    db.session.commit()
    for to in (W, B):
        server.send_postgame_sms(to, "id", "You resigned.", 4)
    assert len(started) == 1


# ── Whole games ──

def test_random_games_stay_consistent(players, start, game, played, ratings):
    """Both players only ever hear about, and move in, the same position."""
    import random
    rng = random.Random(7)
    gid = start()
    board = chess.Board()
    for p in players:
        p.call()
    for _ in range(40):
        mover, other = players if board.turn == chess.WHITE else players[::-1]
        move = rng.choice([m for m in board.legal_moves if not m.promotion])
        san = server._san_to_speech(board.san(move))
        heard = mover.say(f"{chess.square_name(move.from_square)} {chess.square_name(move.to_square)}")
        board.push(move)
        assert f"Ok, you played {san}." in heard
        assert f"played {san}." in other.stay_silent()
        assert played(gid) == [m.uci() for m in board.move_stack]
        if board.is_game_over():
            break
    assert ratings() == (1000, 1000) or game(gid).result != "*"
