# ChessNow Voice tests

From the repo root, with `server/requirements-dev.txt` installed:

```bash
python -m pytest server/tests
```

A fake phone drives the real webhook routes. The network is blocked, the engine is
scripted and the database is temporary, so no Twilio, Gemini or Stockfish is needed.

Tests marked `xfail` describe known bugs. When a fix lands, that test starts
failing as "unexpectedly passed": remove its mark.
