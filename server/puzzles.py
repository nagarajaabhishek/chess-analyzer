"""The puzzles Thara reads out: loading the library, choosing one and judging answers.

The library is server/data/puzzles.csv, made by scripts/build_puzzles.py. Its moves were
checked by Stockfish then, so no engine is needed during a call.
"""
import csv
import os
import random
from collections import namedtuple

import chess

LIBRARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "puzzles.csv")
LEVEL_STEP = 50
MIN_LEVEL, MAX_LEVEL = 400, 2600
CLOSEST = 10  # choose among this many, so that callers don't all get the same ones

# moves: UCI, the caller's first and then in turn with the opponent's
Puzzle = namedtuple("Puzzle", "id rating fen moves themes")


def load(path=LIBRARY):
    """{id: Puzzle}. Empty when the file is missing or broken: calls then offer no puzzles."""
    try:
        with open(path, newline="", encoding="utf-8") as f:
            return {row["id"]: Puzzle(row["id"], int(row["rating"]), row["fen"],
                                      tuple(row["moves"].split()), tuple(row["themes"].split()))
                    for row in csv.DictReader(f)}
    except (OSError, KeyError, ValueError, AttributeError) as e:
        print(f"⚠️  No puzzles on calls: {type(e).__name__} while reading {path}")
        return {}


def start_level(rating):
    """Solving by ear is harder than on a board."""
    return max(600, min(2000, (rating or 1000) - 200))


def next_level(level, result):
    """Up when solved without help, down when the answer was shown."""
    change = {"solved": LEVEL_STEP, "shown": -LEVEL_STEP}.get(result, 0)
    return max(MIN_LEVEL, min(MAX_LEVEL, level + change))


def choose(library, level, seen):
    """A puzzle near this level that the caller has not had. Repeats only if none is left."""
    unseen = [p for p in library.values() if p.id not in seen] or list(library.values())
    return random.choice(sorted(unseen, key=lambda p: (abs(p.rating - level), p.id))[:CLOSEST])


def position(puzzle, ply):
    """The board after this many moves of the solution."""
    board = chess.Board(puzzle.fen)
    for uci in puzzle.moves[:ply]:
        board.push_uci(uci)
    return board


def is_right(puzzle, ply, board, move):
    """The library's move, or any move that gives checkmate."""
    if move.uci() == puzzle.moves[ply]:
        return True
    after = board.copy(stack=False)
    after.push(move)
    return after.is_checkmate()


def is_last(puzzle, ply, board, move):
    after = board.copy(stack=False)
    after.push(move)
    return after.is_checkmate() or ply + 1 >= len(puzzle.moves)
