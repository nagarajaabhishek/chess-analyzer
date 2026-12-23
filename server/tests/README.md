# ChessNow Voice tests

From the repo root, with `server/requirements-dev.txt` installed:

```bash
python -m pytest server/tests
```

A fake phone drives the real webhook routes. The network is blocked, the engine is
scripted and the database is temporary, so no Twilio, Gemini or Stockfish is needed.

Record a known bug as `@pytest.mark.xfail(strict=True, reason=...)`. The test then
fails as "unexpectedly passed" once the bug is fixed, which is the cue to remove the mark.
