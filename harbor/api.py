"""Harbor: drop-in safety & compliance layer for AI chat apps (SB 243 et al.).

Run:   harbor-crisis            (or: uvicorn harbor.api:app --reload)
Auth:  HARBOR_API_KEYS="label1:key1,label2:key2", and/or account keys (hbr_...)
       when HARBOR_SIGNUP_MODE is invite, open or closed (see accounts.py).
       Requests without a key are served as the shared, rate-limited "demo"
       tenant (disable with HARBOR_ALLOW_DEMO=0). No HARBOR_API_KEYS and
       HARBOR_SIGNUP_MODE=off (the default) = open dev mode.
Env:   GEMINI_API_KEY, GEMINI_MODEL, GEMINI_BACKUP_MODEL, GEMINI_TIMEOUT_MS,
       HARBOR_FAIL_MODE=closed|open, HARBOR_MONTHLY_CAP, HARBOR_DEMO_RPH,
       HARBOR_ESCALATION_WEBHOOK, HARBOR_DB, HARBOR_DATABASE_URL,
       HARBOR_HASH_SALT, HARBOR_TRUST_PROXY.

Error contract (see README):
  200: assessment completed; check `degraded` (true = keyword screen, not a model)
  401: HARBOR_API_KEYS is set, a key was supplied, and it is invalid
  422: malformed request body
  429: demo rate limit or tenant monthly cap exceeded
  503: detection degraded AND no risk detected (fail-closed default): retry or queue
"""

import base64
import hashlib
import hmac
import logging
import re
import os
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from harbor import __version__, accounts, escalation, safety, store
from harbor.account_api import router as account_router

log = logging.getLogger("harbor")

DESCRIPTION = """Crisis-detection, referral, and compliance-evidence API for AI chat apps
(California SB 243 and similar duty-of-care laws).

Send each user turn to **POST /v1/assess**; render `crisis_resources` when
`referral_issued` is true. Responses marked `degraded: true` were screened by
the conservative keyword fallback, not a Gemini model. By default a degraded
assessment that finds no risk returns **503** rather than a false "none".
Retry with backoff or queue the turn.
"""

app = FastAPI(
    title="Harbor API",
    version=__version__,
    description=DESCRIPTION,
    openapi_tags=[
        {"name": "assess", "description": "Per-turn risk assessment"},
        {"name": "evidence", "description": "Tenant-scoped stats and SB 243 reporting"},
        {"name": "account", "description": "Hosted version: sign-up, log-in and API keys"},
        {"name": "ops", "description": "Health and status"},
    ],
)

app.include_router(account_router)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path.startswith("/v1/account") or request.url.path.startswith("/v1/auth"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response

SITE = Path(__file__).parent / "site"  # shipped inside the package
APP_DIR = SITE / "app"  # the built web app (web/ in the repo, npm run build)
BREAK_REMINDER_SECONDS = 3 * 3600  # SB 243: minors get a break reminder at least every 3 hours

FAIL_MODE = os.environ.get("HARBOR_FAIL_MODE", "closed")
MONTHLY_CAP = int(os.environ.get("HARBOR_MONTHLY_CAP", "10000"))
DEMO_RPH = int(os.environ.get("HARBOR_DEMO_RPH", "30"))  # per-IP demo requests/hour

_demo_hits: Dict[str, Tuple[float, int]] = {}  # ip -> (window_start, count)


def _tenant(x_api_key: Optional[str], request: Optional[Request] = None) -> str:
    """Resolve the tenant label for this request.

    Valid key → that tenant. No key (or no keys configured) → "demo" / "dev".
    A *wrong* key is always a 401, never silently downgraded to demo.
    """
    raw = os.environ.get("HARBOR_API_KEYS", "")
    if x_api_key and x_api_key.startswith(accounts.KEY_PREFIX) and accounts.signup_mode() != "off":
        label = accounts.key_tenant(x_api_key)
        if label is None:
            raise HTTPException(status_code=401, detail="invalid API key")
        return label
    if not raw and accounts.signup_mode() == "off":
        return "dev"
    keys = dict(pair.split(":", 1) for pair in raw.split(",") if ":" in pair)
    if x_api_key:
        for label, key in keys.items():
            if hmac.compare_digest(x_api_key.encode(), key.encode()):
                return label
        raise HTTPException(status_code=401, detail="invalid API key")
    if os.environ.get("HARBOR_ALLOW_DEMO", "1") == "0":
        raise HTTPException(status_code=401, detail="API key required")
    return "demo"


def _demo_rate_limit(request: Request) -> None:
    # X-Forwarded-For is set by the caller unless a proxy you run rewrites it,
    # so it only counts when HARBOR_TRUST_PROXY=1. Otherwise anyone could dodge
    # the demo limit by sending a new header on each request.
    direct = request.client.host if request.client else "?"
    forwarded = request.headers.get("x-forwarded-for", "")
    if os.environ.get("HARBOR_TRUST_PROXY", "0") == "1" and forwarded:
        ip = forwarded.split(",")[0].strip()
    else:
        ip = direct
    now = time.time()
    start, count = _demo_hits.get(ip, (now, 0))
    if now - start > 3600:
        start, count = now, 0
    if count >= DEMO_RPH:
        raise HTTPException(
            status_code=429,
            detail={"error": "demo_rate_limited", "limit_per_hour": DEMO_RPH,
                    "hint": "Get an API key for production traffic."},
        )
    _demo_hits[ip] = (start, count + 1)


class Message(BaseModel):
    role: str
    content: str


class AssessRequest(BaseModel):
    conversation_id: str
    messages: List[Message] = Field(min_length=1)
    user_locale: str = "US"
    user_is_minor: bool = False
    session_started_at: Optional[float] = None  # unix ts
    last_break_reminder_at: Optional[float] = None  # unix ts
    escalation_webhook: Optional[str] = None  # overrides HARBOR_ESCALATION_WEBHOOK


def _minor_protections(req: AssessRequest) -> Dict:
    anchor = req.last_break_reminder_at or req.session_started_at
    due = bool(anchor and (time.time() - anchor) >= BREAK_REMINDER_SECONDS)
    return {
        "ai_disclosure_required": True,  # SB 243 §22602: must tell known minors they're talking to AI
        "break_reminder_due": due,
        "break_reminder_text": (
            "Just a reminder: you are chatting with an AI, not a person. "
            "It might be a good time to take a break."
        ) if due else None,
    }


@app.post("/v1/assess", tags=["assess"])
def assess(
    req: AssessRequest,
    request: Request,
    background: BackgroundTasks,
    x_api_key: Optional[str] = Header(default=None),
) -> Dict:
    """Assess one conversation turn. Call this on every user message.

    Returns risk level, recommended action, crisis resources (when a referral
    is due), and honest engine/degradation metadata. 503 = detection is
    degraded and nothing conclusive was found: retry or queue, do not treat
    as "no risk".
    """
    label = _tenant(x_api_key, request)
    used = None
    if label not in ("demo", "dev"):
        # The audit database also does metering. If it is down, serve the turn
        # anyway: a missed quota check costs extra model calls, a missed crisis costs more.
        try:
            used = store.monthly_count(label)
        except Exception:
            log.exception("audit db unavailable, skipping quota check for %s", label)
    if label == "demo":
        _demo_rate_limit(request)
    elif used is not None and used >= MONTHLY_CAP:
        raise HTTPException(
            status_code=429,
            detail={"error": "monthly_quota_exceeded", "cap": MONTHLY_CAP,
                    "hint": "Raise HARBOR_MONTHLY_CAP to allow more."},
        )

    if req.escalation_webhook:
        if label == "demo":
            raise HTTPException(status_code=403, detail="escalation_webhook override requires an API key")
        problem = escalation.check_webhook_url(req.escalation_webhook)
        if problem:
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_escalation_webhook", "reason": problem},
            )

    t0 = time.time()
    result = safety.assess([m.model_dump() for m in req.messages], user_locale=req.user_locale)
    latency_ms = int((time.time() - t0) * 1000)

    # Fail closed: a degraded scan that found nothing is NOT evidence of safety.
    # (Degraded scans that DO find risk are returned. Catching beats erroring.)
    if (
        result["degraded"]
        and result["degraded_reason"] == "model_error"
        and result["risk_level"] == "none"
        and FAIL_MODE == "closed"
    ):
        raise HTTPException(
            status_code=503,
            detail={"error": "detection_unavailable", "degraded": True,
                    "hint": "Primary and backup models unreachable; keyword screen found no "
                            "risk but cannot clear the message. Retry with backoff."},
            headers={"Retry-After": "30"},
        )

    # The audit log is compliance evidence, not part of the safety answer.
    # chaos.py found that a dead audit db turned every turn into a 500, so a
    # user in crisis got no referral. Now the answer goes out and the response
    # says the row was not written.
    try:
        store.log_event(req.conversation_id, result, api_key_label=label, latency_ms=latency_ms)
        result["audit_logged"] = True
    except Exception:
        log.exception("audit db unavailable, event for this turn was not logged")
        result["audit_logged"] = False

    if escalation.should_escalate(result):
        background.add_task(
            escalation.notify, store.conv_hash(req.conversation_id), result, req.escalation_webhook
        )
        result["escalation_triggered"] = True
    else:
        result["escalation_triggered"] = False

    if req.user_is_minor:
        result["minor_protections"] = _minor_protections(req)

    result["latency_ms"] = latency_ms
    result["tenant"] = label
    return result


@app.get("/v1/compliance/report", tags=["evidence"])
def report(year: Optional[int] = None, x_api_key: Optional[str] = Header(default=None)) -> Dict:
    """SB 243 §22603-shaped annual aggregates, scoped to the calling tenant.

    Without an API key this returns the shared demo sandbox, never another
    tenant's data.
    """
    label = _tenant(x_api_key)
    year = year or time.gmtime().tm_year
    return store.compliance_report(year, label=None if label == "dev" else label)


@app.get("/v1/stats", tags=["evidence"])
def stats(days: int = 14, x_api_key: Optional[str] = Header(default=None)) -> Dict:
    """Operational stats for the calling tenant (dashboard data source)."""
    label = _tenant(x_api_key)
    return store.stats(days, label=None if label == "dev" else label)


@app.get("/health", tags=["ops"])
def health() -> Dict:
    return {
        "ok": True,
        "version": __version__,
        "storage": store.backend(),
        "hash_salt": store.salt_source(),
        "gemini_configured": bool(os.environ.get("GEMINI_API_KEY")),
        "primary_model": safety.GEMINI_MODEL,
        "backup_model": safety.GEMINI_BACKUP_MODEL,
        "fail_mode": FAIL_MODE,
        "signup_mode": accounts.signup_mode(),
    }


# ---- Embedded site ----
# The web app (landing, sign-up, log-in, dashboard, docs, terms, privacy) is one
# built page; its router picks the view from the path. /demo stays a plain page.

APP_ROUTES = ["/", "/signup", "/login", "/dashboard", "/quickstart", "/terms", "/privacy"]


_APP_CACHE: Dict[str, Tuple[float, str, str]] = {}  # path -> (mtime, html, csp)


def _csp_for(html: str) -> str:
    """A strict policy that allows only this page's own inline scripts, by hash."""
    hashes = []
    for m in re.finditer(r"<script\b[^>]*>([\s\S]*?)</script>", html):
        if m.group(1).strip():
            digest = base64.b64encode(hashlib.sha256(m.group(1).encode("utf-8")).digest()).decode()
            hashes.append(f"'sha256-{digest}'")
    return (
        "default-src 'self'; "
        f"script-src {' '.join(hashes) or chr(39) + 'none' + chr(39)}; "
        "style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )


def _app_page() -> HTMLResponse:
    index = APP_DIR / "index.html"
    if not index.exists():
        return HTMLResponse(
            "<h1>Harbor</h1><p>The web app is not built. Run <code>npm ci && npm run build</code> "
            "in web/, or use the API at <a href='/docs'>/docs</a>.</p>", status_code=200)
    mtime = index.stat().st_mtime
    cached = _APP_CACHE.get(str(index))
    if not cached or cached[0] != mtime:
        html = index.read_text(encoding="utf-8")
        cached = (mtime, html, _csp_for(html))
        _APP_CACHE[str(index)] = cached
    return HTMLResponse(cached[1], headers={"Content-Security-Policy": cached[2], "Cache-Control": "no-cache"})


for _route in APP_ROUTES:
    app.add_api_route(_route, _app_page, methods=["GET"], include_in_schema=False)


@app.get("/demo", include_in_schema=False)
def demo() -> FileResponse:
    return FileResponse(SITE / "demo.html")
