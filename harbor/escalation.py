"""Webhook escalation for high/imminent risk events.

Sends metadata only (never message content), so a customer's Slack channel or
on-call system can wake a human without Harbor becoming a PII processor.
Configure with HARBOR_ESCALATION_WEBHOOK. Tenants with an API key can override it
per request with escalation_webhook, which must pass check_webhook_url first.
"""

import ipaddress
import json
import os
import socket
import urllib.parse
import urllib.request
from typing import Dict, Optional

from harbor import __version__

ESCALATE_LEVELS = ("high", "imminent")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could send the POST somewhere check_webhook_url never saw."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def check_webhook_url(url: str) -> Optional[str]:
    """Return why a per-request webhook URL is refused, or None if it is allowed.

    Without this, any caller could make Harbor POST to localhost, a private
    network or the cloud metadata service (169.254.169.254): an SSRF.
    """
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return "must be an https URL"
    # Check an IP written in the URL as is. On a DNS64 network, looking up
    # 10.0.0.5 can return a public IPv6 address that hides the private one.
    try:
        literal = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        literal = None
    if literal is not None:
        return None if literal.is_global else "host is a non-public address"
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, ValueError):
        return "host does not resolve"
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            return "host resolves to a non-public address"
    return None


def should_escalate(assessment: Dict) -> bool:
    return assessment["risk_level"] in ESCALATE_LEVELS


def notify(conversation_hash: str, assessment: Dict, webhook_url: Optional[str] = None) -> bool:
    url = webhook_url or os.environ.get("HARBOR_ESCALATION_WEBHOOK", "")
    if not url:
        return False
    payload = {
        "event": "harbor.risk_escalation",
        "conversation": conversation_hash,
        "risk_level": assessment["risk_level"],
        "categories": assessment["categories"],
        "recommended_action": assessment["recommended_action"],
        "referral_issued": assessment["referral_issued"],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": f"harbor/{__version__}"},
        method="POST",
    )
    try:
        with _opener.open(req, timeout=5) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False  # escalation is best-effort; the assess response already carries the referral
