# CI, security checks and environment variables

Goal: before ChessNow opens to other contributors, catch broken code, leaked secrets,
vulnerable packages and undocumented settings, without adding build tooling.

## What runs

| Check | On failure | Why |
|---|---|---|
| Client: `npm ci`, syntax, Stockfish copy, tests | Blocks | Caused by the change itself |
| Server: env list, compile, pytest | Blocks | Same |
| Workflow lint (actionlint) | Blocks | Same |
| Secrets, full history (TruffleHog) | Blocks | A leaked key in a public repo must be caught before merge. The history is clean, so any hit is new |
| `npm audit`, `pip-audit` | Reports; the weekly run fails on high or critical npm advisories and any pip advisory | New advisories appear without any change here and would block unrelated pull requests |
| CodeQL | Reports in the Security tab | Existing alerts need sorting first |

"Blocks" takes effect once the repository requires these checks on `main`.
Third-party actions are pinned to commits, downloaded tools to checksums, and jobs get
read-only access (CodeQL may also write its results). No job uses a repository secret.
`keepalive.yml` is unchanged.

## Decisions

- **Secret scan without verification.** Verifying sends each candidate to its provider.
  Mark a false positive with a `trufflehog:ignore` comment on its line.
- **Environment variables.** `server/.env.example` is the list. `scripts/check_env_example.py`
  parses the code rather than searching text, and fails on variables that are missing,
  unused, or whose name it cannot read.
- **Mock sign-in is opt-in.** It needs `ALLOW_MOCK_AUTH=true` and is ignored in production
  or when Twilio is configured. Requiring a "production" flag instead would leave a server
  open whenever someone forgets it.
- **Unsigned Twilio requests are opt-in**, for the same reason. They need
  `ALLOW_UNSIGNED_TWILIO=true` and are refused in production or when `TWILIO_AUTH_TOKEN` is set.
- **Capacitor version test.** The iOS app is built from Swift pins, so an npm security
  update alone would not reach it.
- **No deployment from CI.** Render deploys on its own; it can be set to wait for checks.
