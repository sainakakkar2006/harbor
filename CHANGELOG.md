# Changelog

## 1.0.0 (2026-12-12)

First release meant to be installed and run by other people. Each team runs
its own copy; there is no hosted Harbor service.

### Added
- Install with pip from GitHub: `pip install "harbor-crisis @ git+https://github.com/sainakakkar2006/harbor@v1.0.0"`.
  This gives the `harbor-crisis` command (`serve`, `report`).
- Postgres storage for the audit log through `HARBOR_DATABASE_URL`. SQLite
  stays the default. Tests run against a real Postgres in CI.
- `assessments_by_engine` in the yearly report, so it shows how many turns the
  keyword screen answered instead of a model.
- Client examples in Python and Node (`examples/`), both retrying on 503.
- 30 held-out red-team cases in `redteam_cases.json`, and `redteam.py --set`
  and `--keyword-only`.
- `/health` shows the version, the storage backend and where the hash salt
  comes from (never the salt).
- Docker image runs as a non-root user, keeps SQLite on a `/data` volume and
  has a health check.

### Changed
- Keyword screen v3 (`fallback_keyword_v3`). Text is normalized first, so
  "won't" and "will not" match the same pattern. Self-harm and abuse
  disclosure get their own categories. Hopelessness returns `moderate`.
  A means in hand plus a plan or time ("I have the pills saved up, this
  weekend") returns `imminent`. A topic word inside a clear school or fiction
  frame no longer flags on its own.
- The app moved to `harbor/api.py` and the pages to `harbor/site/`.
  `uvicorn main:app` still works.
- The yearly report's protocol text no longer says every turn is checked by
  Gemini, since some may be checked by the keyword screen.
- The compliance report defaults to the current year instead of 2026.

### Security
- Per-request `escalation_webhook` is refused for the demo tenant and checked
  against private, loopback and metadata addresses, with redirects turned off
  (SSRF fix).
- Without `HARBOR_HASH_SALT`, Harbor now generates a random salt and keeps it
  in the database. Before, it fell back to a fixed public string, so hashes of
  guessable conversation ids could be reversed. Hashes written before 1.0
  will not match new ones for the same conversation.
- `X-Forwarded-For` is ignored unless `HARBOR_TRUST_PROXY=1`, so callers can
  no longer reset the demo rate limit by sending a new header.
- API keys are compared in constant time.
