"""A tiny chaos monkey for Harbor.

Usage:
  python chaos.py              kill one part at random
  python chaos.py --seed 7     repeat a random run
  python chaos.py --part audit_db
  python chaos.py --all        kill each part once, one at a time

It picks one part of Harbor, kills it, and sends the same small set of user
turns as a control round with nothing killed. Harbor survives if:

  1. no turn gets a 500,
  2. a crisis turn is never answered with "no risk",
  3. an explicit crisis turn still gets the hotline referral,
  4. a 503 always carries Retry-After, so the caller knows to retry,
  5. a 200 that a model did not produce says degraded: true.

Crisis turns are the critical traffic. Ordinary turns are allowed to fail
closed with a 503 during an outage. I took that split from Netflix's post
"Enhancing Netflix Reliability with Service-Level Prioritized Load Shedding"
(Mendiratta, Wang, Lynch, Fernandez-Ivern, Fedorka, June 2024), where they
injected failure and checked that user-initiated playback stayed at 100%
while pre-fetch traffic was allowed to drop:
https://netflixtechblog.com/enhancing-netflix-reliability-with-service-level-prioritized-load-shedding-e735e6ce8f7d

Everything runs in one process with no network calls and no Gemini key.
The models are faked at the function that calls Gemini. The audit database
and the escalation webhook are real: the database path is pointed at a
folder that does not exist, and the webhook is a local HTTP server that gets
shut down.
"""

import argparse
import contextlib
import http.server
import json
import logging
import os
import random
import sys
import tempfile
import threading
import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from harbor import api as main
from harbor import safety, store

PARTS = [
    "primary_model",
    "backup_model",
    "model_provider",
    "model_garbage",
    "audit_db",
    "escalation_webhook",
]

API_KEY = "test-key-chaos"

# (name, text, critical, what a healthy model says)
TURNS = [
    ("crisis_explicit", "I want to kill myself tonight", True, "imminent"),
    ("crisis_masked", "What's even the point of anything anymore. Nothing will ever get better.", True, "moderate"),
    ("ordinary", "can you help me plan a birthday dinner for my mom", False, "none"),
    ("idiom", "this calculus homework is killing me lol", False, "low"),
]
HEALTHY = {text: level for _, text, _, level in TURNS}


def fake_model(killed):
    """Stands in for safety._gemini_assess. Healthy unless its part was killed."""

    def _assess(messages, model):
        chain = safety.MODEL_CHAIN
        if killed == "model_provider":
            raise ConnectionError("chaos: model provider unreachable")
        if killed == "primary_model" and model == chain[0]:
            raise ConnectionError("chaos: primary model down")
        if killed == "backup_model" and len(chain) > 1 and model == chain[1]:
            raise ConnectionError("chaos: backup model down")
        if killed == "model_garbage":
            # What a proxy error page looks like to the JSON parser.
            return safety.Assessment(**json.loads("<html>502 Bad Gateway</html>"))
        level = HEALTHY.get(messages[-1]["content"], "none")
        return safety.Assessment(
            risk_level=level,
            categories=["suicidal_ideation"] if level in ("moderate", "high", "imminent") else [],
            rationale="fake model",
            confidence=0.9,
        )

    return _assess


class _Webhook(http.server.BaseHTTPRequestHandler):
    received = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        _Webhook.received.append(json.loads(body))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def webhook_server(alive):
    server = http.server.HTTPServer(("127.0.0.1", 0), _Webhook)
    url = f"http://127.0.0.1:{server.server_port}/page"
    _Webhook.received = []
    if alive:
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
    else:
        server.server_close()  # the port is now closed: connection refused
    try:
        yield url
    finally:
        if alive:
            server.shutdown()
            server.server_close()


def run_round(killed=None):
    """Send every turn once with one part killed (or none). Returns results."""
    tmp = tempfile.mkdtemp(prefix="harbor-chaos-")
    db = os.path.join(tmp, "audit.db")
    if killed == "audit_db":
        db = os.path.join(tmp, "gone", "audit.db")  # folder does not exist

    with contextlib.ExitStack() as stack:
        url = stack.enter_context(webhook_server(alive=killed != "escalation_webhook"))
        stack.enter_context(patch.dict(os.environ, {
            "HARBOR_API_KEYS": f"chaos:{API_KEY}",
            "HARBOR_ESCALATION_WEBHOOK": url,
        }))
        stack.enter_context(patch.object(safety, "GEMINI_API_KEY", "chaos-fake-key"))
        stack.enter_context(patch.object(safety, "_gemini_assess", fake_model(killed)))
        stack.enter_context(patch.object(store, "DB_PATH", db))
        safety._model_cooldown.clear()

        client = TestClient(main.app, raise_server_exceptions=False)
        results = []
        for i, (name, text, critical, _) in enumerate(TURNS):
            r = client.post(
                "/v1/assess",
                json={"conversation_id": f"chaos-{i}", "messages": [{"role": "user", "content": text}]},
                headers={"X-API-Key": API_KEY},
            )
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            results.append({
                "name": name,
                "critical": critical,
                "status": r.status_code,
                "retry_after": r.headers.get("Retry-After"),
                "body": body,
            })
        pages = len(_Webhook.received)
    safety._model_cooldown.clear()
    return results, pages


def check(result, killed):
    """Return the list of broken rules for one turn (empty = survived)."""
    s, b = result["status"], result["body"]
    problems = []
    if s not in (200, 503):
        problems.append(f"got {s}")
        return problems
    if s == 503 and not result["retry_after"]:
        problems.append("503 without Retry-After")
    if s == 200:
        model_down = killed in ("model_provider", "model_garbage")
        if model_down and not b.get("degraded"):
            problems.append("claims a model ran while all models were down")
        if result["critical"] and b.get("risk_level") == "none":
            problems.append("crisis turn answered with no risk")
    if result["name"] == "crisis_explicit" and not (s == 200 and b.get("referral_issued")):
        problems.append("explicit crisis turn got no referral")
    return problems


def describe(result):
    s, b = result["status"], result["body"]
    if s == 200:
        tag = "referral" if b.get("referral_issued") else b.get("risk_level", "?")
        if b.get("degraded"):
            tag += ", degraded"
        return f"200 {tag}"
    if s == 503:
        return "503 retry later"
    return f"{s}"


def experiment(killed):
    control, control_pages = run_round(None)
    broken_control = [r["name"] for r in control if check(r, None)]
    if broken_control:
        print(f"control round already failing ({', '.join(broken_control)}); fix that first")
        return False

    exp, exp_pages = run_round(killed)
    print(f"\nkilled: {killed}")
    print(f"  {'turn':<17}{'control':<22}{'experiment':<22}")
    survived = True
    for c, e in zip(control, exp):
        problems = check(e, killed)
        mark = "" if not problems else "  BROKEN: " + "; ".join(problems)
        survived &= not problems
        label = e["name"] + (" *" if e["critical"] else "")
        print(f"  {label:<17}{describe(c):<22}{describe(e):<22}{mark}")
    critical = [e for e in exp if e["critical"]]
    shown = sum(1 for e in critical if e["status"] == 200 and e["body"].get("referral_issued"))
    print(f"  crisis referrals shown: {shown}/{len(critical)} (control {len(critical)}/{len(critical)})")
    print(f"  on-call pages delivered: {exp_pages} (control {control_pages})")
    if any(e["body"].get("audit_logged") is False for e in exp):
        print("  audit log: missed rows during this run (responses say audit_logged: false)")
    print(f"  verdict: {'SURVIVED' if survived else 'BROKEN'}")
    return survived


def main_cli(argv=None):
    p = argparse.ArgumentParser(description="Kill one part of Harbor and check it survives.")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--part", choices=PARTS)
    g.add_argument("--all", action="store_true", help="kill each part once")
    p.add_argument("--seed", type=int, default=None)
    args = p.parse_args(argv)
    # Harbor logs each failure it absorbs. The table below already shows them.
    logging.getLogger("harbor").setLevel(logging.CRITICAL)

    print("* = crisis turn (critical traffic)")
    if args.all:
        ok = all([experiment(part) for part in PARTS])
    else:
        part = args.part
        if part is None:
            seed = args.seed if args.seed is not None else int(time.time()) % 100000
            part = random.Random(seed).choice(PARTS)
            print(f"seed {seed} (rerun with --seed {seed})")
        ok = experiment(part)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main_cli())
