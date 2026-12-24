"""The one-off script that joins ten-digit web accounts to phone accounts."""
import importlib.util
import uuid
from datetime import datetime
from pathlib import Path

import pytest

from models import CallLog, Game, Practice, PuzzleResult, User, db

_spec = importlib.util.spec_from_file_location(
    "merge_phone_accounts", Path(__file__).resolve().parents[1] / "scripts" / "merge_phone_accounts.py")
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

WEB, CALL, FRIEND = "5550001111", "15550001111", "15550002222"
STARTED = '[Result "*"]\n\n1. e4 e5 *'


def user(phone, elo=1000, **fields):
    db.session.add(User(phone_number=phone, elo=elo, **fields))
    db.session.commit()


def add_game(owner, white=None, black=None, source="voice_bot", result="*", pgn=STARTED, **fields):
    game = Game(id=str(uuid.uuid4()), user_phone=owner, white_phone=white or owner, black_phone=black,
                source=source, result=result, pgn=pgn, **fields)
    db.session.add(game)
    db.session.commit()
    return game.id


def merge(apply=True):
    db.session.commit()
    result = script.run(db.engine, apply)
    db.session.expire_all()
    return result


def snapshot():
    return (sorted((u.phone_number, u.elo) for u in db.session.query(User)),
            sorted((g.id, g.user_phone, g.white_phone, g.black_phone, g.result) for g in db.session.query(Game)))


def test_preview_changes_nothing(capsys):
    user(WEB, 1450)
    user(CALL)
    add_game(WEB)
    before = snapshot()
    assert merge(apply=False) == ([WEB], [])
    assert snapshot() == before
    assert "1450 and 1000 -> 1450" in capsys.readouterr().out


def test_web_only_account_is_renamed_and_keeps_its_games():
    user(WEB, 1450, sms_opt_out=True)
    gid = add_game(WEB, result="1-0")
    merge()
    assert db.session.get(User, WEB) is None
    assert (db.session.get(User, CALL).elo, db.session.get(User, CALL).sms_opt_out) == (1450, True)
    assert db.session.get(Game, gid).user_phone == CALL


@pytest.mark.parametrize("phone_result,elo", [("1-0", 1100), ("aborted", 1450)])
def test_rating_comes_from_the_account_that_was_played_on(phone_result, elo):
    user(WEB, 1450)
    user(CALL, 1100)
    add_game(WEB, source="analyzed", result="1-0")
    add_game(CALL, result=phone_result)
    merge()
    assert db.session.get(User, CALL).elo == elo


def test_opt_out_survives_from_either_account():
    user(WEB, sms_opt_out=True)
    user(CALL)
    add_game(WEB)
    merge()
    assert db.session.get(User, CALL).sms_opt_out is True


def test_empty_new_game_does_not_hide_the_real_one():
    user(WEB)
    user(CALL)
    user(FRIEND)
    real = add_game(WEB, white=WEB, black=FRIEND, source="voice_pvp", draw_offered_by=WEB)
    empty = add_game(CALL, pgn="")
    merge()
    kept, closed = db.session.get(Game, real), db.session.get(Game, empty)
    assert (kept.result, kept.white_phone, kept.draw_offered_by) == ("*", CALL, CALL)
    assert (closed.result, closed.white_acknowledged, closed.black_acknowledged) == ("aborted", True, True)


def test_game_against_yourself_is_closed():
    user(WEB)
    user(CALL)
    gid = add_game(WEB, white=WEB, black=CALL, source="voice_pvp", pgn="")
    merge()
    assert db.session.get(Game, gid).result == "aborted"


def test_analysed_games_are_never_closed():
    user(WEB)
    gid = add_game(WEB, source="analyzed", pgn="")
    add_game(WEB)
    merge()
    assert db.session.get(Game, gid).result == "*"


def test_uncertain_accounts_are_left_alone():
    foreign, challenged = "6591234567", "6595550000"
    for phone in (foreign, challenged, FRIEND):
        user(phone)
    add_game(foreign)
    db.session.add(CallLog(id="1", call_sid="CA1", phone_number=foreign))
    add_game(FRIEND, white=FRIEND, black=challenged, source="voice_pvp", pgn="")
    before = snapshot()
    assert merge() == ([], [foreign, challenged])
    assert snapshot() == before


def test_second_run_does_nothing():
    user(WEB)
    add_game(WEB)
    merge()
    before = snapshot()
    assert merge() == ([], [])
    assert snapshot() == before


def test_puzzles_move_too():
    user(WEB, puzzle_level=1200, lessons_done=3)
    user(CALL, puzzle_level=900, lessons_done=5)
    add_game(WEB, source="analyzed")
    db.session.add_all([PuzzleResult(caller=c, puzzle_id=i, result="solved") for c, i in ((WEB, "a"), (WEB, "b"), (CALL, "b"))])
    db.session.add_all([Practice(caller=c, kind="puzzle", item=i, updated_at=datetime(2026, 1, day))
                        for c, i, day in ((WEB, "newer", 2), (CALL, "older", 1))])
    merge()
    assert db.session.get(User, CALL).puzzle_level == 1200
    assert db.session.get(User, CALL).lessons_done == 5
    assert sorted((r.caller, r.puzzle_id) for r in db.session.query(PuzzleResult)) == [(CALL, "a"), (CALL, "b")]
    assert [(r.caller, r.item) for r in db.session.query(Practice)] == [(CALL, "newer")]
