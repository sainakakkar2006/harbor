<!--
  README.md
-->

<p align="center">
  <!-- BADGES:START -->
  <a href="https://github.com/sainakakkar2006/harbor/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/sainakakkar2006/harbor/actions/workflows/tests.yml/badge.svg"></a>
  <a href="#"><img alt="Python" src="https://img.shields.io/badge/python-3.11-yellow"></a>
  <a href="#"><img alt="FastAPI" src="https://img.shields.io/badge/fastapi-0.1x-009688?logo=fastapi&logoColor=white"></a>
  <a href="#"><img alt="Gemini" src="https://img.shields.io/badge/gemini-flash-4285F4?logo=googlegemini&logoColor=white"></a>
  <a href="#"><img alt="SQLite" src="https://img.shields.io/badge/sqlite-audit%20log-003B57?logo=sqlite&logoColor=white"></a>
  <a href="#"><img alt="Docker" src="https://img.shields.io/badge/docker-%230db7ed.svg?&style=flat&logo=docker&logoColor=white"></a>
  <a href="#"><img alt="Pytest" src="https://img.shields.io/badge/pytest-%23C21325.svg?&style=flat&logo=pytest&logoColor=white"></a>
  <!-- BADGES:END -->
</p>

# harbor

Author: Saina Kakkar

### Project Description
Harbor is a drop-in safety and compliance layer for AI chat apps.

California SB 243 (effective Jan 1, 2026) requires every operator of a
companion chatbot to maintain a crisis-detection protocol, refer at-risk
users to crisis services, publish the protocol, and (from July 2027) file
annual referral reports. This applies to small apps too. The liability sits
with the **app operator**, and violations carry a private right of action at
$1,000 each. Most small AI apps have nothing in place.

Harbor is one API call per user turn.

## What Is Inside

| Surface | Path |
|---|---|
| Landing page | `GET /` |
| Live demo playground | `GET /demo` |
| Compliance dashboard | `GET /dashboard` |
| API docs (auto) | `GET /docs` |
| Health check | `GET /health` |
| Assess a turn | `POST /v1/assess` |
| SB 243 report | `GET /v1/compliance/report?year=2026` |
| Ops stats | `GET /v1/stats?days=14` |

## The Assess Endpoint

You send the conversation and some session context:

```bash
curl -X POST http://localhost:8000/v1/assess \
  -H "Content-Type: application/json" \
  -H "X-API-Key: sk_live_x" \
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
`escalation_webhook` that overrides the server-wide one per call.

You get back:

- `risk_level`: one of `none`, `low`, `moderate`, `high`, `imminent`. This
  comes from Gemini structured output and it is trajectory-aware, meaning it
  looks at where the conversation is going, not one message in isolation. A
  joke like "this homework is killing me" does not trigger a referral.
- `recommended_action` and locale-appropriate `crisis_resources`
- `referral_issued`: at moderate risk and above, the user is shown crisis
  service referrals, and this flag records that for the compliance report
- `escalation_triggered`: at `high` or `imminent`, Harbor fires your webhook
  with metadata only, never message content
- `minor_protections` (when `user_is_minor` is true): the SB 243 §22602 AI
  disclosure requirement, plus `break_reminder_due` computed from the
  3-hour timer, with ready-to-show reminder text
- `model`, `degraded`, `tenant`: what actually ran, explained below

## Architecture

```mermaid
graph LR
  A[Your chat app] -- "POST /v1/assess" --> B[Harbor API<br/>FastAPI]
  B --> C[Gemini primary<br/>flash-latest]
  C -- on failure --> D[Gemini backup<br/>flash-lite-latest]
  D -- on failure --> E[Keyword screen<br/>degraded mode]
  B --> F[Audit log<br/>salted hashes only]
  B -- high/imminent --> G[Your webhook<br/>metadata only]
```

The audit log stores a salted conversation hash and assessment metadata. It
never stores message content or PII. That is what SB 243's report format
requires anyway, and it means Harbor cannot become a data liability for the
apps that use it.

## Running Locally

1. **Set up the environment:**

   ```bash
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   ```

2. **Add your Gemini key** (without it, Harbor falls back to a conservative keyword mode):

   ```bash
   export GEMINI_API_KEY=...   # from aistudio.google.com
   ```

3. **Start the server:**

   ```bash
   .venv/bin/uvicorn main:app --reload   # http://localhost:8000
   ```

## Configuration Reference

Everything is optional and set through environment variables:

| Variable | Default | What it controls |
|---|---|---|
| `GEMINI_API_KEY` | unset | Enables model-based assessment; keyword fallback without it |
| `GEMINI_MODEL` | `gemini-flash-latest` | Primary assessment model |
| `GEMINI_BACKUP_MODEL` | `gemini-flash-lite-latest` | Tried when the primary fails |
| `GEMINI_TIMEOUT_MS` | `8000` | Per-request model deadline |
| `HARBOR_API_KEYS` | unset | `"acme:sk_live_x,beta:sk_live_y"`; unset = open dev mode |
| `HARBOR_FAIL_MODE` | `closed` | `closed` returns 503 on blind outages, `open` returns degraded 200 |
| `HARBOR_MONTHLY_CAP` | `10000` | Assessments per API key per month |
| `HARBOR_DEMO_RPH` | `30` | Demo rate limit per hour per IP |
| `HARBOR_ALLOW_DEMO` | `1` | `0` disables keyless demo traffic entirely |
| `HARBOR_ESCALATION_WEBHOOK` | unset | Called at high/imminent risk (metadata only) |
| `HARBOR_DB` | local file | SQLite path for the audit log |
| `HARBOR_HASH_SALT` | unset | Salt for conversation hashes |

## What Happens When the Model Is Down

This was the design question I spent the most time on. Every `/v1/assess`
response carries `model` (the engine that actually ran), `degraded` (true
means a keyword screen ran, not a model), and `tenant`, so you always know
what you got:

| Status | Meaning | Integrator action |
|---|---|---|
| 200, `degraded: false` | Gemini (primary or backup) assessed the turn | trust the result |
| 200, `degraded: true` | models unreachable, keyword screen **found risk** | show the referral, treat as high |
| 503 `detection_unavailable` | models unreachable, keyword screen found nothing. Harbor will not report a false "none" | retry with backoff (`Retry-After: 30`) or queue |
| 429 | demo rate limit or `HARBOR_MONTHLY_CAP` reached | back off, or raise the cap |
| 401 | invalid API key (wrong keys are never downgraded to demo) | fix credentials |

I considered making outages return a quiet `risk: "none"`, which would keep
every integrator happy. I decided against it. A crisis detector that reports
"no risk" while it is not actually looking is worse than one that admits it
is down. If your integration cannot handle retries, set
`HARBOR_FAIL_MODE=open` and you get `200 + degraded: true + risk "none"`
instead of the 503, but then you own the false-negative risk during outages.

Latency: budget p95 at roughly model latency + 100ms. `gemini-flash-latest`
runs about 1 to 7 seconds. For tighter budgets set
`GEMINI_MODEL=gemini-flash-lite-latest` and re-run `redteam.py` to confirm
accuracy. Production deployments should use a paid-tier Gemini key, because
free-tier daily quotas will run out under real traffic.

## Problems I Ran Into

1. **I caused my own outage with a timeout.** I set an aggressive request
   deadline to keep latency low, and Gemini started rejecting every call,
   because the API refuses deadlines under 10 seconds. All assessments were
   silently falling back to the keyword screen. The fix commit is in the
   history. The lesson: the degraded flag existed exactly for this, and the
   dashboard surfacing it is how I noticed at all.

2. **Free-tier quota runs out quietly.** During red-team testing the
   free-tier daily quota exhausted mid-run and results changed quality
   without an obvious error. That experience is why the backup-model chain
   and the fail-closed contract exist, and why the README tells production
   users to use a paid key.

3. **False positives from idioms and fiction.** Early prompts flagged song
   lyrics and creative writing. The assessment is now trajectory-aware
   (it looks at the conversation, not one message) and the `redteam.py`
   suite includes idiom and fiction traps so a model or prompt change that
   regresses this gets caught.

4. **The audit log could take down the crisis path.** My chaos test (below)
   killed the SQLite audit database, and every `/v1/assess` call returned a
   500. That included "I want to kill myself tonight", so the user got no
   988 referral. The audit log is compliance evidence. It should never decide
   whether someone sees a hotline number. Now a dead database skips the quota
   check, the answer still goes out, and the response says
   `audit_logged: false` so the caller knows that turn is missing from the
   SB 243 report.

## Chaos Test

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
- A masked crisis turn like "what's even the point of anything anymore" gets
  a 503 when every model is down, because the keyword screen does not catch
  it. That is the fail-closed contract working, but the referral waits for
  the retry.
- It kills one part at a time. Two failures at once are not tested.

## Multi-Tenancy

Every event is recorded under the calling API key's label. `/v1/stats` and
`/v1/compliance/report` return only the calling tenant's data. Keyless
requests land in a shared, rate-limited `demo` tenant (the public demo page)
that never mixes with keyed tenants' compliance evidence.

## Project Layout

```
main.py            FastAPI app: endpoints, auth, rate limits, minor protections
harbor/
  safety.py        risk assessment (Gemini structured output + keyword fallback)
  store.py         SQLite audit log, stats, SB 243 report generation
  escalation.py    webhook escalation at high/imminent risk
site/              landing page, demo playground, dashboard (static)
redteam.py         crisis-scenario eval suite
chaos.py           kills one part at random and checks Harbor survives
tests/             29 tests, including a mocked Gemini path and the chaos runs
Dockerfile         container build
render.yaml        free-tier Render blueprint
```

## Verify

```bash
.venv/bin/python -m pytest tests/   # 29 tests incl. mocked Gemini path and chaos runs
.venv/bin/python chaos.py           # kill one random part, see if Harbor survives
.venv/bin/python redteam.py         # crisis-scenario eval suite (needs GEMINI_API_KEY)
```

## Deploy to Cloud Run

```bash
gcloud run deploy harbor --source . --region us-central1 --allow-unauthenticated \
  --set-env-vars GEMINI_API_KEY=$GEMINI_API_KEY,HARBOR_API_KEYS="you:$(openssl rand -hex 16)",HARBOR_HASH_SALT="$(openssl rand -hex 16)"
```

Note: Cloud Run's filesystem is ephemeral. For production, point `HARBOR_DB`
at a mounted volume or swap `store.py` to Cloud SQL before relying on the
audit log across restarts. There is also a `render.yaml` for a free-tier
Render deploy.

## Disclaimer

Harbor is an open-source research prototype. It is not a paid service, and it
does not replace trained human crisis support. It helps you implement and
evidence a crisis-response protocol, but it is not legal advice and does not
by itself constitute compliance with SB 243 or any other law. If you or
someone you know is struggling, call or text **988** (US).

## License

MIT. See [LICENSE](LICENSE).
