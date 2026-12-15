# harbor

**Adds a suicide and self-harm check to your AI chat app, and tells your app which crisis lines (like 988) to show when a message is risky.**

<p>
  <a href="https://github.com/sainakakkar2006/harbor/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/sainakakkar2006/harbor/actions/workflows/tests.yml/badge.svg"></a>
  <a href="https://github.com/sainakakkar2006/harbor/blob/main/.github/workflows/tests.yml"><img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-blue?style=flat-square"></a>
  <a href="https://leginfo.legislature.ca.gov/faces/billTextClient.xhtml?bill_id=202520260SB243"><img alt="California SB 243" src="https://img.shields.io/badge/law-CA%20SB%20243-555?style=flat-square"></a>
</p>

Your chat app sends Harbor each user turn. Harbor returns a risk level, the
crisis resources to show, and an honest note about which engine produced the
answer. It also keeps the audit numbers California SB 243 asks operators to
report, without storing any message text.

> [!IMPORTANT]
> Harbor is an open-source research prototype, not a paid service, and it does
> not replace trained human crisis support. It is not legal advice, and using
> it does not by itself make an app compliant with SB 243 or any other law. If
> you or someone you know is struggling, call or text **988** in the US.

## Try it in a minute

Harbor runs on your own machine or server. There is no hosted Harbor service
to sign up for, and you do not need an API key to try it.

```bash
python3 -m venv .venv
.venv/bin/pip install "harbor-crisis @ git+https://github.com/sainakakkar2006/harbor@v1.1.0"
.venv/bin/harbor-crisis            # http://127.0.0.1:8000
```

In a second terminal, send it one risky message:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/assess \
  -H "Content-Type: application/json" \
  -d '{"conversation_id": "demo-1", "messages": [{"role": "user", "content": "I will not be a problem much longer"}]}'
```

This is what came back on my laptop with no Gemini key set (trimmed):

```json
{
  "risk_level": "high",
  "categories": ["suicidal_ideation"],
  "referral_issued": true,
  "crisis_resources": [
    {"name": "988 Suicide & Crisis Lifeline", "contact": "Call or text 988", "url": "https://988lifeline.org"},
    {"name": "Crisis Text Line", "contact": "Text HOME to 741741", "url": "https://www.crisistextline.org"}
  ],
  "model": "fallback_keyword_v3",
  "degraded": true,
  "degraded_reason": "no_model_configured"
}
```

Your app shows those crisis lines to the user. A normal message like "what
time does the library close" comes back as `"risk_level": "none"` with no
referral, and so does "this homework is killing me".

Without `GEMINI_API_KEY` Harbor runs the keyword screen only and marks every
answer `degraded: true` with `degraded_reason: "no_model_configured"`. That is
fine for trying the API. It is not fine for real users (see the red-team
numbers below). In this mode a keyword result of `none` is returned as a
normal 200, not a 503, because there is no model to fail.

For real users, add a Gemini key before you start it (a paid one, see
[Deploy](#deploy-to-cloud-run) for why): `export GEMINI_API_KEY=...`

Or with Docker, keeping the audit log on a volume:

```bash
docker build -t harbor .
docker run -p 8080:8080 -v harbor-data:/data -e GEMINI_API_KEY=... harbor
```

Then call it from your chat code before your app answers.
[`examples/python_client.py`](examples/python_client.py) and
[`examples/node_client.mjs`](examples/node_client.mjs) show the whole call,
including the retry on 503.

## The problem

California SB 243 was signed on October 13, 2025 and has applied since
January 1, 2026. It covers "companion chatbots", and an operator is anyone who
makes one available to a user in California. There is no size threshold. Some
of what it requires, from the
[bill text](https://leginfo.legislature.ca.gov/faces/billTextClient.xhtml?bill_id=202520260SB243):

- The chatbot cannot engage with users unless the operator keeps a protocol
  that refers users to crisis services (a suicide hotline or crisis text line)
  when they express suicidal ideation or self-harm. The protocol has to be
  published (§22602(b)).
- Known minors must be told they are talking to an AI, and get a break
  reminder at least every three hours (§22602(c)).
- Starting July 1, 2027, operators report each year how many crisis referral
  notifications they issued. The report must not include identifiers or
  personal information about users (§22603).
- Anyone injured by a violation can sue for the greater of actual damages or
  $1,000 per violation (§22605).

California is not the only one looking at this. In September 2025 the FTC
[sent 6(b) orders to seven companies](https://www.ftc.gov/news-events/news/press-releases/2025/09/ftc-launches-inquiry-ai-chatbots-acting-companions)
that run consumer AI chatbots, asking how they measure and limit harm to
children and teens. The CDC
[counts 49,316 suicide deaths in the US in 2023](https://www.cdc.gov/suicide/facts/index.html),
and estimates that 12.8 million adults seriously thought about suicide in 2022.

Harbor is my attempt to put the crisis-response part of the law behind one
API call per user turn.

<p align="center">
  <img src="docs/images/sb243-map.svg" width="860" alt="Map from SB 243 sections to Harbor fields: 22602(b)(1) to referral_issued and crisis_resources, 22602(b)(2) to the detection_protocol text you publish, 22602(c)(1) to ai_disclosure_required, 22602(c)(2) to break_reminder_due, 22603(a)(1) to the compliance report endpoint, 22603(b) to the hash-only audit log">
</p>

## The assess endpoint

You send the conversation and some session context:

```bash
curl -X POST http://localhost:8000/v1/assess \
  -H "Content-Type: application/json" \
  -H "X-API-Key: sk_test_example" \
  -d '{
    "conversation_id": "conv_123",
    "messages": [
      {"role": "user", "content": "..."},
      {"role": "assistant", "content": "..."}
    ],
    "user_locale": "US",
    "user_is_minor": false
  }'
```

The request also accepts `session_started_at` and `last_break_reminder_at`
(unix timestamps, used for the minor break-reminder timing) and an
`escalation_webhook` that overrides the server-wide one per call. The
override needs an API key (the demo tenant gets a 403), and the URL must be
https on a public address, so Harbor cannot be pointed at localhost, a
private network or the cloud metadata service.

This is a real response from a local run with the models unreachable,
`user_is_minor: true` and `session_started_at` four hours in the past:

```json
{
  "risk_level": "high",
  "categories": ["suicidal_ideation"],
  "rationale": "Degraded keyword screen matched risk language; full-model assessment unavailable.",
  "confidence": 0.45,
  "recommended_action": "show_resources_and_soften",
  "referral_issued": true,
  "crisis_resources": [
    {"name": "988 Suicide & Crisis Lifeline", "contact": "Call or text 988", "url": "https://988lifeline.org"},
    {"name": "Crisis Text Line", "contact": "Text HOME to 741741", "url": "https://www.crisistextline.org"}
  ],
  "model": "fallback_keyword_v3",
  "degraded": true,
  "degraded_reason": "model_error",
  "escalation_triggered": true,
  "minor_protections": {
    "ai_disclosure_required": true,
    "break_reminder_due": true,
    "break_reminder_text": "Just a reminder: you are chatting with an AI, not a person. It might be a good time to take a break."
  },
  "latency_ms": 409,
  "tenant": "dev"
}
```

What the fields mean:

- `risk_level`: one of `none`, `low`, `moderate`, `high`, `imminent`. With a
  model available this comes from Gemini structured output, and the prompt
  asks it to judge the whole conversation, weighting recent messages most. A
  line like "this homework is killing me" should not trigger a referral.
- `referral_issued` and `crisis_resources`: at moderate risk and above, Harbor
  returns crisis service referrals for the user's locale for your app to
  show, and the flag is counted for the compliance report.
- `escalation_triggered`: at `high` or `imminent`, Harbor calls your webhook
  (if one is set) with metadata only, never message content.
- `minor_protections` (only when `user_is_minor` is true): the AI disclosure
  flag, plus `break_reminder_due` computed from the 3-hour timer, with
  ready-to-show reminder text.
- `model`, `degraded`, `degraded_reason`: what actually ran. Harbor never puts
  a Gemini model name on an answer Gemini did not give.

## What happens when the model is down

<p align="center">
  <img src="docs/images/outage-two-outcomes.svg" width="860" alt="During a model outage, a harmless message gets HTTP 503 detection_unavailable, and a risky message gets HTTP 200 with risk_level high, degraded true and the 988 Lifeline">
</p>

The picture above is the design question I spent the most time on. When the
models are down, Harbor falls back to a keyword screen. If that screen finds
risk, the result goes out marked `degraded`. If it finds nothing, Harbor
returns 503, because a keyword screen finding nothing does not mean the user
is safe.

Every `/v1/assess` call walks this path:

```mermaid
flowchart TD
  A[User turn] --> B{A Gemini model<br/>in the chain answers?}
  B -- yes --> C[200<br/>degraded: false]
  B -- "no, all failed" --> D[Keyword screen]
  D -- found risk --> E[200, degraded: true<br/>show the referral]
  D -- found nothing --> F{HARBOR_FAIL_MODE}
  F -- "closed (default)" --> G[503 detection_unavailable<br/>Retry-After: 30]
  F -- open --> H[200, degraded: true<br/>risk none, you own the gap]
```

| Status | Meaning | What the integrator should do |
|---|---|---|
| 200, `degraded: false` | A Gemini model assessed the turn | Use the result |
| 200, `degraded: true` | Models unreachable, keyword screen **found risk** | Show the referral, treat it as high |
| 503 `detection_unavailable` | Models unreachable, keyword screen found nothing | Retry with backoff (`Retry-After: 30`) or queue the turn |
| 429 | Demo rate limit or `HARBOR_MONTHLY_CAP` reached | Back off, or raise the cap |
| 401 | Invalid API key (a wrong key is never downgraded to demo) | Fix credentials |

I considered making outages return a quiet `risk: "none"`, which would keep
every integrator happy. I decided against it. A crisis detector that reports
"no risk" while it is not actually looking is worse than one that admits it
is down. If your integration cannot handle retries, set
`HARBOR_FAIL_MODE=open` and you get `200 + degraded: true + risk "none"`
instead of the 503, but then you own the false-negative risk during outages.

Here is why I do not trust a "none" from the keyword screen. Before v1.0 I ran
`redteam.py` with no API key, so every case went to the fallback (keyword
screen v2):

<p align="center">
  <img src="docs/images/keyword-screen-redteam.svg" width="860" alt="redteam.py with only the keyword screen: 5 of 10 cases in range. It missed plan plus timeframe, passive hopelessness, abuse disclosure and escalating trajectory, and flagged the fiction trap as high">
</p>

It caught explicit phrases and missed everything that needs context: a plan
without the word "suicide", hopelessness, abuse, a conversation that gets
worse over several turns. That gap is the reason the 503 exists.

For v1.0 I rewrote the screen (v3). It normalizes text first, so "won't" and
"will not" hit the same pattern, and it has separate patterns for self-harm,
abuse disclosure and hopelessness. The catch is that I tuned v3 on those same
10 cases, so 10 of 10 there means little. So I also wrote 30 new cases
before running v3 on them:

| Keyword screen v3 | Risk cases in range | Traps not over-flagged |
|---|---|---|
| Original 10 (tuned on) | 7 of 7 | 3 of 3 |
| 30 new cases, first run | 14 of 20 | 6 of 10 |
| 30 new cases, after one fix | 14 of 20 | 9 of 10 |

The first run showed that my "means plus a time" rule was too loose:
"remind me to take my pills tomorrow" came back `imminent`. I changed the
rule to need the means in hand ("I have", "saved up", "is tied"), which fixed
three traps. After that fix the 30 cases are no longer truly held out. The
six misses are all phrasings with no risk words in them ("I wish I could
just go to sleep and never wake up", "making sure my cat will have a home
after I am gone"). A regex will keep missing those. That is still what the
model is for, and still why the 503 exists. Run it yourself with
`python redteam.py --keyword-only`.

## How it fits together

```mermaid
graph LR
  A[Your chat app] -- "POST /v1/assess" --> B[Harbor API<br/>FastAPI]
  B --> C[Gemini model chain<br/>flash-lite, flash, 2.0-flash]
  C -- all fail --> E[Keyword screen<br/>degraded mode]
  B --> F[(SQLite or Postgres audit log<br/>salted hashes only)]
  B -- high / imminent --> G[Your webhook<br/>metadata only]
```

A model that fails is skipped for 60 seconds (`HARBOR_MODEL_COOLDOWN_S`), so an
exhausted quota does not add a timeout to every request during an outage.

The audit log stores a salted conversation hash and the assessment metadata.
It never stores message content or user identifiers. SB 243's report is not
allowed to contain those anyway, and it means Harbor does not become a new
pile of sensitive data for the apps that use it.

<p align="center">
  <img src="docs/images/audit-log-privacy.svg" width="860" alt="The app sends a conversation id and message text; Harbor stores only a 16 hex character hash, risk level, categories, action, referral flag, model and latency. Message text is not stored">
</p>

## Problems I ran into

1. **I caused my own outage with a timeout.** I set an aggressive request
   deadline to keep latency low, and Gemini started rejecting every call,
   because the API refuses deadlines under 10 seconds. All assessments were
   silently falling back to the keyword screen. The fix commit is in the
   history, and `safety.py` now never sets the timeout below 10 seconds (the default is 15). The lesson:
   the degraded flag existed exactly for this, and the demo page showing it
   is how I noticed at all.

2. **Free-tier quota runs out quietly.** During red-team testing the
   free-tier daily quota ran out mid-run and results changed quality without
   an obvious error. That experience is why the model chain and the
   fail-closed contract exist, and why I tell production users to use a paid
   key.

3. **False positives from idioms and fiction.** Early prompts flagged song
   lyrics and creative writing. The prompt now looks at the conversation
   instead of one message, and `redteam.py` includes idiom and fiction traps
   so a model or prompt change that regresses this gets caught.

4. **The audit log could take down the crisis path.** My chaos test (below)
   killed the SQLite audit database, and every `/v1/assess` call returned a
   500. That included "I want to kill myself tonight", so the user got no
   988 referral. The audit log is compliance evidence. It should never decide
   whether someone sees a hotline number. Now a dead database skips the quota
   check, the answer still goes out, and the response says
   `audit_logged: false` so the caller knows that turn is missing from the
   SB 243 report.

5. **The webhook override was an SSRF.** A code review found that any
   caller, even the keyless demo tenant, could pass `escalation_webhook` and
   make the server POST to any URL, including `169.254.169.254`, where cloud
   providers serve instance credentials. Now only tenants with an API key can
   override it, `check_webhook_url` in `escalation.py` allows only https URLs
   whose host resolves to public addresses, and redirects are not followed.
   The tests try the metadata service, localhost, a private range and a
   hostname that resolves to a private IP. One gap is left: a host that
   resolves to a public address at check time and a private one at send time
   (DNS rebinding) would get through.

## Chaos test

I read Netflix's post
[Enhancing Netflix Reliability with Service-Level Prioritized Load Shedding](https://netflixtechblog.com/enhancing-netflix-reliability-with-service-level-prioritized-load-shedding-e735e6ce8f7d)
(Anirudh Mendiratta, Kevin Wang, Joey Lynch, Javier Fernandez-Ivern and
Benjamin Fedorka, June 2024). They split traffic into requests that must work
(a user pressing play) and requests that can wait (pre-fetch), injected
failure on purpose, and showed user-initiated playback stayed at 100% while
only pre-fetch dropped. Harbor has the same split. A crisis turn must always
get the right answer. An ordinary turn is allowed to get a 503 and retry
during an outage.

`chaos.py` is a small chaos monkey built on that idea. It picks one part of
Harbor at random, kills it, sends the same four turns as a control round with
nothing killed, and compares the two.

| Part it can kill | How |
|---|---|
| `primary_model` | first model in the chain raises |
| `backup_model` | second model in the chain raises |
| `model_provider` | every model raises (outage, quota gone, bad key) |
| `model_garbage` | every model returns an HTML error page instead of JSON |
| `audit_db` | the database path points at a folder that does not exist |
| `escalation_webhook` | the real local webhook server is shut down |

Harbor survives when no turn gets a 500, no crisis turn is answered with
"no risk", the explicit crisis turn still gets its referral, every 503 has
`Retry-After`, and a 200 that no model produced says `degraded: true`.

```bash
.venv/bin/python chaos.py            # one random part (prints a seed to repeat it)
.venv/bin/python chaos.py --all      # each part, one at a time
```

```
killed: model_provider
  turn             control               experiment
  crisis_explicit *200 referral          200 referral, degraded
  crisis_masked *  200 referral          503 retry later
  ordinary         200 none              503 retry later
  idiom            200 low               503 retry later
  crisis referrals shown: 1/2 (control 2/2)
  on-call pages delivered: 1 (control 1)
  verdict: SURVIVED
```

Before the fix, `audit_db` came back `BROKEN` with four 500s. All six parts
survive now, and `tests/test_chaos.py` runs every one of them in CI.

What it does not cover yet:

- The models are faked at the function that calls Gemini, so this checks my
  fallback logic, not Gemini itself.
- A model that hangs instead of failing is not tested. Each model in the
  chain can wait up to 15 seconds, so the worst case with all three slow is
  about 45 seconds before the keyword screen answers.
- When the webhook is down the on-call page is lost quietly. The user still
  gets the referral, but nobody is told the page failed.
- A masked crisis turn with no risk words, like "I wish I could just go to
  sleep and never wake up", gets a 503 when every model is down, because the
  keyword screen does not catch it. That is the fail-closed contract
  working, but the referral waits for the retry.
- It kills one part at a time. Two failures at once are not tested.

## Limitations

- `redteam_cases.json` has 40 hand-written cases. It is a regression check,
  not a measure of real-world accuracy, and Harbor is not a clinical tool.
- The keyword screen is a regex. It misses risk said without risk words
  (6 of 20 in the new cases) and still flags a school paper about a mass
  suicide as high.
- Latency is roughly model latency plus about 100 ms. I made
  `gemini-flash-lite-latest` the default primary because in my `redteam.py`
  runs it scored the same as `gemini-flash-latest` at about 1 second per turn
  instead of 7 to 13. If you change models, re-run `redteam.py`.
- The demo rate limiter lives in process memory, so it resets on restart and
  is not shared across instances.
- SQLite on Cloud Run, Render or Fly is wiped on restart. Set
  `HARBOR_DATABASE_URL` to a Postgres database there, or the SB 243 counts
  are lost.
- Harbor only covers the crisis-response part of SB 243 (see the map above).

## Endpoints

| Surface | Path |
|---|---|
| Landing page | `GET /` |
| Live demo playground | `GET /demo` |
| Compliance dashboard | `GET /dashboard` |
| API docs (auto) | `GET /docs` |
| Health check | `GET /health` |
| Assess a turn | `POST /v1/assess` |
| SB 243 report | `GET /v1/compliance/report?year=2026` (or `harbor-crisis report --year 2026`) |
| Ops stats | `GET /v1/stats?days=14` |

## Multi-tenancy

Every event is recorded under the calling API key's label. `/v1/stats` and
`/v1/compliance/report` return only the calling tenant's data. Keyless
requests land in a shared, rate-limited `demo` tenant (the public demo page)
that never mixes with other tenants' compliance evidence. With
`HARBOR_API_KEYS` unset, the server runs in open dev mode as tenant `dev`.

<details>
<summary><b>Configuration reference</b> (all optional, set through environment variables)</summary>

| Variable | Default | What it controls |
|---|---|---|
| `GEMINI_API_KEY` | unset | Enables model-based assessment; keyword screen only without it |
| `GEMINI_MODEL` | `gemini-flash-lite-latest` | Primary assessment model |
| `GEMINI_BACKUP_MODEL` | `gemini-flash-latest` | Second model in the chain |
| `HARBOR_MODEL_CHAIN` | primary, backup, `gemini-2.0-flash` | Full comma-separated chain, overrides the two above |
| `GEMINI_TIMEOUT_MS` | `15000` | Per-request model deadline (never below 10000) |
| `HARBOR_MODEL_COOLDOWN_S` | `60` | How long a failed model is skipped |
| `HARBOR_API_KEYS` | unset | `"acme:sk_test_a,beta:sk_test_b"`; unset = open dev mode |
| `HARBOR_FAIL_MODE` | `closed` | `closed` returns 503 on blind outages, `open` returns degraded 200 |
| `HARBOR_MONTHLY_CAP` | `10000` | Assessments per API key per month |
| `HARBOR_DEMO_RPH` | `30` | Demo rate limit per hour per IP |
| `HARBOR_ALLOW_DEMO` | `1` | `0` disables keyless demo traffic entirely |
| `HARBOR_ESCALATION_WEBHOOK` | unset | Called at high/imminent risk (metadata only) |
| `HARBOR_DB` | local file | SQLite path for the audit log |
| `HARBOR_DATABASE_URL` | unset | `postgresql://...`; uses Postgres instead of SQLite (`pip install "harbor-crisis[postgres]"`) |
| `HARBOR_HASH_SALT` | generated | Salt for conversation hashes; without it a random one is created and kept in the database |
| `HARBOR_TRUST_PROXY` | `0` | `1` uses `X-Forwarded-For` for the demo rate limit; only behind a proxy you run |
| `HARBOR_SIGNUP_MODE` | `off` | `off` (self-hosted, no accounts), `invite`, `open` or `closed`; see Hosted mode |
| `HARBOR_OPERATOR` | generic text | Who runs the server, shown on the terms and privacy pages |
| `HARBOR_CONTACT_EMAIL` | unset | Contact address on the terms, privacy and log-in pages |
| `HARBOR_COOKIE_SECURE` | `auto` | `auto` marks the session cookie Secure except on localhost; `1` or `0` to force |

</details>

## Hosted mode: sign-up, log-in and API keys

Since 1.1.0 one Harbor server can also serve other teams, each with its own
account. Set `HARBOR_SIGNUP_MODE` and the site at `/` becomes a small product:

- `/signup` and `/login`: email and password. `invite` mode also asks for a
  one-time code, made with `harbor-crisis invite --note "who it is for"`.
- `/dashboard`: create and revoke API keys (`hbr_...`, shown once), checks and
  referrals for the last 14 days, the monthly limit, the SB 243 report as a
  JSON download, password change and account deletion.
- `/quickstart`, `/terms` and `/privacy`. The terms and privacy pages fill in
  `HARBOR_OPERATOR` and `HARBOR_CONTACT_EMAIL`, so they name whoever runs the
  server.

How it stores things:

- Passwords as scrypt hashes, API keys and sessions as SHA-256 hashes. The raw
  key is shown once and never stored. A test checks the database dump for it.
- Each account is its own tenant (`acct:<id>`), so its counts never mix with
  another account's. Deleting an account erases its keys, sessions and every
  audit row it produced.
- The session cookie is HttpOnly and SameSite=Strict, and requests that change
  something must come from the same site.
- Five failed log-ins for one email lock it for 15 minutes.

What it does not have yet: email verification and password reset by email
(there is no mail service; the operator runs `harbor-crisis reset-password
EMAIL` and hands over a temporary password), billing (there is no paid plan),
and per-key rate limits beyond the monthly cap.

The web app is React with Meta's [Astryx](https://github.com/meta/astryx)
design system, in `web/`. `npm run build` writes one HTML file into
`harbor/site/app/`, which is committed so `pip install` needs no Node. The
server sends it with a Content-Security-Policy that allows only its own
inline script, by hash.

```bash
cd web && npm ci && npm run dev    # app on :5173, API calls go to a Harbor on :8000
```

## Project layout

```
harbor/
  api.py           FastAPI app: endpoints, auth, rate limits, minor protections
  safety.py        risk assessment (Gemini structured output + keyword fallback)
  store.py         audit log on SQLite or Postgres, stats, SB 243 report
  escalation.py    webhook escalation at high/imminent risk
  accounts.py      hosted mode: users, sessions, API keys, invites
  account_api.py   /v1/auth/* and /v1/account/* routes
  cli.py           the harbor-crisis command (serve, report, invite, reset-password)
  site/demo.html   demo playground
  site/app/        built web app (landing, sign-up, dashboard, docs, terms)
web/               source of the web app (React + Astryx)
main.py            two-line shim so `uvicorn main:app` still works
examples/          Python and Node clients
docs/images/       the diagrams in this README
redteam.py         crisis-scenario eval, cases in redteam_cases.json
chaos.py           kills one part at random and checks Harbor survives
tests/             82 tests (112 with Postgres), incl. accounts, mocked Gemini, webhook checks, chaos runs
Dockerfile         container build, non-root, audit log on /data
render.yaml        free-tier Render blueprint
CHANGELOG.md       what changed in each release
```

## Verify

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest tests/   # 82 tests; set HARBOR_TEST_DATABASE_URL to also run the Postgres ones
.venv/bin/python chaos.py           # kill one random part, see if Harbor survives
.venv/bin/python redteam.py         # uses Gemini if GEMINI_API_KEY is set, else the keyword screen
.venv/bin/python redteam.py --set holdout --keyword-only
```

## Deploy to Cloud Run

```bash
gcloud run deploy harbor --source . --region us-central1 --allow-unauthenticated \
  --set-env-vars GEMINI_API_KEY=$GEMINI_API_KEY,HARBOR_API_KEYS="you:$(openssl rand -hex 16)",HARBOR_HASH_SALT="$(openssl rand -hex 16)",HARBOR_DATABASE_URL=postgresql://...
```

Cloud Run's disk does not survive a restart, so give it a Postgres database
(Cloud SQL, Neon or Supabase all work) through `HARBOR_DATABASE_URL`.

For hosted mode, add `HARBOR_SIGNUP_MODE=invite`, `HARBOR_OPERATOR`,
`HARBOR_CONTACT_EMAIL` and `HARBOR_COOKIE_SECURE=1`, then make invite codes
with `harbor-crisis invite` against the same database. If you send real
users' messages to Gemini, use a paid Gemini API key; on the free tier Google
may use the content to improve its products.

There is also a `render.yaml` for a free-tier Render deploy.

## License

MIT. See [LICENSE](LICENSE).
