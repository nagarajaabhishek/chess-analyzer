"""One-off: join web accounts saved as ten digits to the same person's phone account.

The website used to save "5550001111" while calls arrive as "15550001111", which
gave one person two accounts. Run this once, after deploying the server that saves
both the same way, and after backing up the database.

    DATABASE_URL=... python3 scripts/merge_phone_accounts.py           # preview, changes nothing
    DATABASE_URL=... python3 scripts/merge_phone_accounts.py --apply

It does not import app.py, because that import alters the database.
"""
import argparse
import os
import re
import sys

from sqlalchemy import create_engine, text

VOICE = "source IN ('voice_bot', 'voice_pvp')"


def mask(number):
    return "…" + number[-4:]


def find_split_accounts(conn):
    """(accounts to join, accounts to leave alone).

    A ten-digit key can also be a foreign caller. Owning a game without ever having
    called means the person signed in on the website, with a code sent to +1.
    """
    join, leave = [], []
    for (phone,) in conn.execute(text("SELECT phone_number FROM users ORDER BY phone_number")).all():
        if not re.fullmatch(r"[2-9][0-9]{9}", phone):
            continue
        games = conn.execute(text("SELECT COUNT(*) FROM games WHERE user_phone = :p"), {"p": phone}).scalar()
        calls = conn.execute(text("SELECT COUNT(*) FROM call_logs WHERE phone_number = :p"), {"p": phone}).scalar()
        (join if games and not calls else leave).append(phone)
    return join, leave


def join_account(conn, old):
    """Move everything from `old` to its 11-digit key. Returns a summary line."""
    new = "1" + old
    both = {"old": old, "new": new}
    user_sql = text("SELECT elo, sms_opt_out, puzzle_level, lessons_done FROM users WHERE phone_number = :p")
    old_user = conn.execute(user_sql, {"p": old}).one()
    new_user = conn.execute(user_sql, {"p": new}).one_or_none()

    if new_user is None:
        conn.execute(text("INSERT INTO users (phone_number, created_at, elo, sms_opt_out, puzzle_level, lessons_done) "
                          "SELECT :new, created_at, elo, sms_opt_out, puzzle_level, lessons_done FROM users WHERE phone_number = :old"), both)
        rating = old_user.elo
    else:
        def higher(column):
            return max((v for v in (getattr(old_user, column), getattr(new_user, column)) if v is not None), default=None)
        finished = conn.execute(text(
            f"SELECT COUNT(*) FROM games WHERE {VOICE} AND result NOT IN ('*', 'aborted') "
            "AND (user_phone = :new OR white_phone = :new OR black_phone = :new)"), both).scalar()
        rating = new_user.elo if finished else old_user.elo
        conn.execute(text("UPDATE users SET elo = :elo, sms_opt_out = :out, puzzle_level = :level, lessons_done = :lessons "
                          "WHERE phone_number = :new"),
                     {"new": new, "elo": rating, "out": bool(old_user.sms_opt_out or new_user.sms_opt_out),
                      "level": higher("puzzle_level"), "lessons": higher("lessons_done")})

    moved = conn.execute(text("SELECT COUNT(*) FROM games WHERE user_phone = :old"), both).scalar()
    for column in ("user_phone", "white_phone", "black_phone", "draw_offered_by"):
        conn.execute(text(f"UPDATE games SET {column} = :new WHERE {column} = :old"), both)

    # Finished puzzles, and the newer of two open ones
    conn.execute(text("DELETE FROM puzzle_results WHERE caller = :old AND puzzle_id IN "
                      "(SELECT puzzle_id FROM puzzle_results WHERE caller = :new)"), both)
    conn.execute(text("UPDATE puzzle_results SET caller = :new WHERE caller = :old"), both)
    rows = conn.execute(text("SELECT caller FROM practice WHERE caller IN (:old, :new) ORDER BY updated_at DESC"), both).all()
    for (caller,) in rows[1:]:
        conn.execute(text("DELETE FROM practice WHERE caller = :p"), {"p": caller})
    conn.execute(text("UPDATE practice SET caller = :new WHERE caller = :old"), both)

    # Close games that can no longer be played: the same person on both sides, or an
    # empty game that would hide one with moves. Marked as acknowledged, so callers
    # are not told about them.
    open_games = conn.execute(text(
        f"SELECT id, pgn, white_phone, black_phone FROM games WHERE {VOICE} AND result = '*' "
        "AND (white_phone = :new OR black_phone = :new)"), both).all()
    started = {g.id for g in open_games if re.search(r"(?m)^1\. ", g.pgn or "")}
    close = [g.id for g in open_games
             if g.white_phone == g.black_phone or (started and g.id not in started)]
    for game_id in close:
        conn.execute(text("UPDATE games SET result = 'aborted', white_acknowledged = :yes, "
                          "black_acknowledged = :yes WHERE id = :id"), {"id": game_id, "yes": True})

    # Plain SQL on purpose: an ORM delete would cascade to the games just moved.
    conn.execute(text("DELETE FROM users WHERE phone_number = :old"), both)
    ratings = f"{old_user.elo} and {new_user.elo if new_user else 'no phone account'}"
    return f"{mask(old)}: {moved} games moved, ratings {ratings} -> {rating}, {len(close)} open games closed"


def run(engine, apply):
    with engine.connect() as conn:
        join, leave = find_split_accounts(conn)
        conn.rollback()
        for old in join:
            transaction = conn.begin()
            try:
                print(join_account(conn, old))
            except Exception:
                transaction.rollback()
                raise
            # The preview does the same work and undoes it, so its numbers are real.
            transaction.commit() if apply else transaction.rollback()
    for phone in leave:
        print(f"{mask(phone)}: left alone (foreign number, or never signed in on the website)")
    print(f"{len(join)} accounts {'joined' if apply else 'would be joined'}, {len(leave)} left alone.")
    return join, leave


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="change the database (default: preview)")
    args = parser.parse_args()
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is not set.")
    engine = create_engine(url.replace("postgres://", "postgresql://", 1))
    print(f"Database: {engine.url.host or 'local file'} / {engine.url.database}")
    run(engine, args.apply)
    if not args.apply:
        print("Preview only, nothing was changed. Back up the database, then add --apply.")


if __name__ == "__main__":
    main()
