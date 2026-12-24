# ChessNow Voice tests

From the repo root, with `server/requirements-dev.txt` installed:

```bash
python -m pytest server/tests
```

A fake phone drives the real webhook routes. The network is blocked, the engine is
scripted and the database is temporary, so no Twilio, Gemini or Stockfish is needed.

Record a known bug as `@pytest.mark.xfail(strict=True, reason=...)`. The test then
fails as "unexpectedly passed" once the bug is fixed, which is the cue to remove the mark.

## Thara's comments

`test_commentary.py` checks them on 120 Lichess puzzles. To run its last test with a real
engine when Stockfish isn't installed, use the web client's (needs Node):

```bash
STOCKFISH="node client/static/js/stockfish.js" python -m pytest server/tests/test_commentary.py
```

The comments always work without AI. To let a model word them, set one of these in `server/.env`:

- `THARA_LOCAL_AI=gemma4:e4b` uses that model in Ollama on the same computer.
- `GEMINI_API_KEY` uses Gemini when no local model is set.
