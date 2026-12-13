# Changelog

## 1.1.0 (2026-12-13)

Hosted mode: one Harbor server can now give other teams their own accounts.
Off by default, so self-hosted servers behave as in 1.0.

### Added
- Sign-up, log-in and log-out with email and password (`HARBOR_SIGNUP_MODE`
  = `invite`, `open` or `closed`). Invite codes are one-time and made with
  `harbor-crisis invite`.
- Per-account API keys (`hbr_...`), shown once, stored as hashes, revocable,
  at most five active per account. Each account is its own tenant.
- Account dashboard: checks and referrals for 14 days, monthly use, the SB 243
  report as JSON, password change (logs out every session) and account
  deletion (erases keys, sessions and the account's audit rows).
- Web app built with React and Meta's Astryx design system: landing page,
  sign-up, log-in, dashboard, quickstart, terms and privacy pages. The terms
  and privacy pages name the operator from `HARBOR_OPERATOR` and
  `HARBOR_CONTACT_EMAIL`.
- `harbor-crisis invite`, `invites` and `reset-password EMAIL`.
- 24 account tests, run on SQLite and Postgres. CI also builds the web app.

### Security
- Session cookie is HttpOnly and SameSite=Strict, and Secure off localhost.
  State-changing account requests must come from the same origin.
- Five failed log-ins lock an email for 15 minutes; unknown emails take the
  same time as wrong passwords.
- The app page is served with a Content-Security-Policy that allows only its
  own inline script by hash. All responses get nosniff, frame denial and a
  referrer policy; account responses are `no-store`.
- With sign-ups on, a server without `HARBOR_API_KEYS` no longer falls back to
  open dev mode; keyless requests are the rate-limited demo tenant.

### Changed
- The old static landing page and key-based dashboard are replaced by the web
  app. `/demo` stays as it was.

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
