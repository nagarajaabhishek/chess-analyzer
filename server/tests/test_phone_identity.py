"""One person, one account, however their number is written."""
import pytest

from conftest import CALLER, FRIEND
from models import Game, User, db

WAYS_TO_TYPE = ["15550001111", "+1 (555) 000-1111",
                "5550001111",
                "(555) 000-1111"]


@pytest.mark.parametrize("typed", WAYS_TO_TYPE)
def test_web_sign_in_sees_phone_games(client, seed, sign_in, typed):
    gid = seed("e4 e5", number=CALLER)
    who, headers = sign_in(typed)
    games = client.get("/api/games", query_string={"phone": who}, headers=headers).get_json()["games"]
    assert [g["id"] for g in games] == [gid]
    assert db.session.query(User).count() == 1


@pytest.mark.parametrize("typed", [
    "15550002222",
    "5550002222",
])
def test_challenge_reaches_the_friends_phone(client, phone, sign_in, typed):
    who, headers = sign_in("15550001111")
    reply = client.post("/api/voice/challenge", json={"phone": who, "opponent_phone": typed}, headers=headers)
    assert reply.status_code == 200
    assert "Waiting for your opponent to move" in phone(FRIEND).call()


def test_cannot_challenge_yourself_by_respelling(client, sign_in):
    who, headers = sign_in("15550001111")
    reply = client.post("/api/voice/challenge", json={"phone": who, "opponent_phone": "5550001111"}, headers=headers)
    assert reply.status_code == 400


def test_token_does_not_open_someone_elses_games(client, sign_in):
    _, headers = sign_in("15550001111")
    reply = client.get("/api/games", query_string={"phone": "15550002222"}, headers=headers)
    assert reply.status_code == 403


def test_challenge_does_not_end_the_friends_game(client, seed, game, sign_in):
    gid = seed("e4 e5", number=FRIEND)
    who, headers = sign_in("15550001111")
    client.post("/api/voice/challenge", json={"phone": who, "opponent_phone": "15550002222"}, headers=headers)
    assert game(gid).result == "*"
