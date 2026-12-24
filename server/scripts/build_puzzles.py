"""Choose the puzzles Thara reads out on a call, from the Lichess puzzle database.

Download lichess_db_puzzle.csv.zst from https://database.lichess.org/#puzzles (public
domain, CC0), then run this once on a developer's computer. It needs zstd and Stockfish:

    STOCKFISH="node client/static/js/stockfish.js" \\
        python server/scripts/build_puzzles.py lichess_db_puzzle.csv.zst

It writes server/data/puzzles.csv. The same database always gives the same file.
"""
import collections
import csv
import hashlib
import io
import os
import shlex
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import chess
import chess.engine

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "puzzles.csv")
MAX_PIECES = 10      # kings included; more is hard to hold in your head
MAX_CALLER_MOVES = 2
MIN_PLAYS, MIN_POPULARITY, MAX_DEVIATION = 500, 80, 100
PER_BAND = 400       # puzzles per 100 rating points
EASY = 1200          # below this, fewer pieces come first
LOOK = chess.engine.Limit(depth=14)


def candidates(path):
    """(rating, pieces, id, position, moves, themes) of every puzzle within the limits."""
    unpack = subprocess.Popen(["zstd", "-dcq", path], stdout=subprocess.PIPE)
    for row in csv.DictReader(io.TextIOWrapper(unpack.stdout, encoding="utf-8")):
        moves = row["Moves"].split()  # the opponent's last move, then the solution
        if (len(moves) > 2 * MAX_CALLER_MOVES or int(row["NbPlays"]) < MIN_PLAYS
                or int(row["Popularity"]) < MIN_POPULARITY or int(row["RatingDeviation"]) > MAX_DEVIATION
                or any(len(m) == 5 and m[4] != "q" for m in moves)):
            continue
        if sum(c.isalpha() for c in row["FEN"].split()[0]) > MAX_PIECES + 1:  # the first move may capture
            continue
        board = chess.Board(row["FEN"])
        board.push_uci(moves[0])
        pieces = len(board.piece_map())
        if pieces <= MAX_PIECES:
            yield int(row["Rating"]), pieces, row["PuzzleId"], board.fen(), " ".join(moves[1:]), row["Themes"]
    if unpack.wait():
        sys.exit("zstd could not read the file")


def order(puzzle):
    """Easy puzzles with few pieces first; otherwise a fixed shuffle."""
    rating, pieces, puzzle_id = puzzle[:3]
    return pieces if rating < EASY else 0, hashlib.md5(puzzle_id.encode()).hexdigest()


def confirmed(puzzles):
    """Those where Stockfish also finds every move of the solution."""
    good = []
    with chess.engine.SimpleEngine.popen_uci(shlex.split(os.environ.get("STOCKFISH") or "stockfish")) as engine:
        for puzzle in puzzles:
            board, agrees = chess.Board(puzzle[3]), True
            for i, uci in enumerate(puzzle[4].split()):
                move = chess.Move.from_uci(uci)
                if i % 2 == 0:
                    best = engine.play(board, LOOK).move
                    if best != move:
                        after = board.copy()
                        after.push(best)
                        # Another checkmate is accepted on a call, so it does not spoil the puzzle
                        agrees = after.is_checkmate() and i == len(puzzle[4].split()) - 1
                if not agrees:
                    break
                board.push(move)
            if agrees:
                good.append(puzzle)
    return good


def main(path):
    bands = collections.defaultdict(list)
    for puzzle in candidates(path):
        bands[puzzle[0] // 100].append(puzzle)
    # A few spare ones replace those that Stockfish turns down
    chosen = [p for band in bands.values() for p in sorted(band, key=order)[:PER_BAND * 5 // 4]]
    jobs = max(1, (os.cpu_count() or 2) // 3)
    with ProcessPoolExecutor(jobs) as pool:
        good = [p for part in pool.map(confirmed, [chosen[i::jobs] for i in range(jobs)]) for p in part]

    kept = collections.defaultdict(list)
    for puzzle in sorted(good, key=order):
        band = kept[puzzle[0] // 100]
        if len(band) < PER_BAND:
            band.append(puzzle)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["id", "rating", "fen", "moves", "themes"])
        for rating, _, puzzle_id, fen, moves, themes in sorted(p for band in kept.values() for p in band):
            writer.writerow([puzzle_id, rating, fen, moves, themes])
    print("rating   found   kept   average pieces")
    for band in sorted(bands):
        some = kept[band]
        print(f"{band * 100:>6} {len(bands[band]):>7} {len(some):>6}   "
              f"{sum(p[1] for p in some) / len(some) if some else 0:.1f}")
    print(f"{sum(map(len, kept.values()))} puzzles, Stockfish agreed with {len(good)} of {len(chosen)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
