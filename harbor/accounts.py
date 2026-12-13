"""Accounts for the hosted version: sign-up, log-in sessions and per-account API keys.

Nothing here is needed to self-host Harbor. With HARBOR_SIGNUP_MODE=off (the
default) these tables stay empty and the API behaves as in v1.0.

What is stored, and how:
- Email and a scrypt password hash (stdlib hashlib.scrypt, random salt per user).
- Sessions and API keys only as SHA-256 hashes. The raw value is shown once
  (the key at creation, the session in an HttpOnly cookie) and never stored.
- Invite codes, also hashed, each good for one account.

Every API key of one account maps to the tenant label "acct:<user id>". Labels
from HARBOR_API_KEYS can never contain ":", so the two cannot collide.
"""

import hashlib
import hmac
import os
import re
import secrets
import time
from typing import Dict, List, Optional

from harbor import store

TERMS_VERSION = "2026-12-13"
SESSION_SECONDS = 14 * 86400
MAX_KEYS_PER_ACCOUNT = 5
MIN_PASSWORD = 10
KEY_PREFIX = "hbr_"

_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$")
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


class AccountError(Exception):
    """A problem the person can fix. `code` goes into the API error body."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def signup_mode() -> str:
    """off: no accounts (self-hosting). invite: needs a code. open: anyone. closed: page up, no new accounts."""
    mode = os.environ.get("HARBOR_SIGNUP_MODE", "off").strip().lower()
    return mode if mode in ("off", "invite", "open", "closed") else "off"


def tenant_label(user_id: int) -> str:
    return f"acct:{user_id}"


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# ---- passwords ----

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), digest)


# A real hash to check against when the email is unknown, so a wrong email and
# a wrong password take the same time.
_DUMMY_HASH = hash_password(secrets.token_hex(16))


def _clean_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not _EMAIL_RE.match(email):
        raise AccountError("invalid_email", "Enter a valid email address.")
    return email


def _check_new_password(password: str, email: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AccountError("weak_password", f"Use at least {MIN_PASSWORD} characters.")
    if len(password) > 256:
        raise AccountError("weak_password", "Use at most 256 characters.")
    if password.lower() == email or password.lower() == email.split("@")[0]:
        raise AccountError("weak_password", "Do not use your email as the password.")


# ---- invites ----

def create_invite(note: str = "") -> str:
    code = "inv_" + secrets.token_urlsafe(12)
    with store._Conn() as conn:
        conn.write("INSERT INTO invites (code_hash, note, created_at) VALUES (?,?,?)", (_sha(code), note, time.time()))
    return code


def list_invites() -> List[Dict]:
    with store._Conn() as conn:
        rows = conn.all("SELECT note, created_at, used_by, used_at FROM invites ORDER BY created_at")
    return [{"note": n, "created_at": c, "used": u is not None, "used_at": ua} for n, c, u, ua in rows]


# ---- sign-up and log-in ----

def signup(email: str, password: str, accept_terms: bool, invite_code: str = "") -> Dict:
    mode = signup_mode()
    if mode in ("off", "closed"):
        raise AccountError("signups_closed", "Sign-ups are closed right now.", 403)
    if not accept_terms:
        raise AccountError("terms_required", "Please read and accept the terms to create an account.")
    email = _clean_email(email)
    _check_new_password(password, email)
    now = time.time()
    with store._Conn() as conn:
        if mode == "invite":
            row = conn.one("SELECT used_by FROM invites WHERE code_hash = ?", (_sha((invite_code or "").strip()),))
            if not row or row[0] is not None:
                raise AccountError("invalid_invite", "That invite code is not valid or was already used.", 403)
        if conn.one("SELECT id FROM users WHERE email = ?", (email,)):
            raise AccountError("email_taken", "An account with this email already exists. Log in instead.", 409)
        user = conn.one(
            "INSERT INTO users (email, pw_hash, terms_version, created_at) VALUES (?,?,?,?) RETURNING id",
            (email, hash_password(password), TERMS_VERSION, now),
        )
        user_id = int(user[0])
        if mode == "invite":
            conn.write(
                "UPDATE invites SET used_by = ?, used_at = ? WHERE code_hash = ? AND used_by IS NULL",
                (user_id, now, _sha(invite_code.strip())),
            )
        conn.raw.commit()
    return {"id": user_id, "email": email}


_failures: Dict[str, List[float]] = {}  # email -> recent failed log-in times
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60


def _too_many_failures(email: str) -> bool:
    now = time.time()
    recent = [t for t in _failures.get(email, []) if now - t < FAILURE_WINDOW]
    _failures[email] = recent
    return len(recent) >= MAX_FAILURES


def login(email: str, password: str) -> Dict:
    email = (email or "").strip().lower()
    if _too_many_failures(email):
        raise AccountError("too_many_attempts", "Too many failed attempts. Wait 15 minutes and try again.", 429)
    with store._Conn() as conn:
        row = conn.one("SELECT id, pw_hash FROM users WHERE email = ?", (email,))
        ok = check_password(password or "", row[1] if row else _DUMMY_HASH) and row is not None
        if not ok:
            _failures.setdefault(email, []).append(time.time())
            raise AccountError("bad_credentials", "Email or password is wrong.", 401)
        _failures.pop(email, None)
        user_id = int(row[0])
        token = secrets.token_urlsafe(32)
        now = time.time()
        conn.write(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
            (_sha(token), user_id, now, now + SESSION_SECONDS),
        )
        conn.write("UPDATE users SET last_login_at = ? WHERE id = ?", (now, user_id))
        conn.write("DELETE FROM sessions WHERE expires_at < ?", (now,))
    return {"id": user_id, "email": email, "session": token}


def session_user(token: Optional[str]) -> Optional[Dict]:
    if not token:
        return None
    with store._Conn() as conn:
        row = conn.one(
            "SELECT u.id, u.email, u.created_at FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ? AND s.expires_at > ?",
            (_sha(token), time.time()),
        )
    if not row:
        return None
    return {"id": int(row[0]), "email": row[1], "created_at": row[2], "tenant": tenant_label(int(row[0]))}


def logout(token: Optional[str]) -> None:
    if token:
        with store._Conn() as conn:
            conn.write("DELETE FROM sessions WHERE token_hash = ?", (_sha(token),))


def change_password(user_id: int, current: str, new: str) -> None:
    with store._Conn() as conn:
        row = conn.one("SELECT email, pw_hash FROM users WHERE id = ?", (user_id,))
        if not row or not check_password(current or "", row[1]):
            raise AccountError("bad_credentials", "Your current password is wrong.", 401)
        _check_new_password(new, row[0])
        conn.write("UPDATE users SET pw_hash = ? WHERE id = ?", (hash_password(new), user_id))
        conn.write("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def admin_reset_password(email: str) -> str:
    """For the operator (CLI only): there is no email service, so a reset is done by hand."""
    temp = secrets.token_urlsafe(12)
    with store._Conn() as conn:
        row = conn.one("SELECT id FROM users WHERE email = ?", (email.strip().lower(),))
        if not row:
            raise AccountError("no_such_user", "No account with that email.", 404)
        conn.write("UPDATE users SET pw_hash = ? WHERE id = ?", (hash_password(temp), row[0]))
        conn.write("DELETE FROM sessions WHERE user_id = ?", (row[0],))
    return temp


def delete_account(user_id: int, password: str) -> None:
    """Removes the account, its sessions, its keys and every audit row of its tenant."""
    with store._Conn() as conn:
        row = conn.one("SELECT pw_hash FROM users WHERE id = ?", (user_id,))
        if not row or not check_password(password or "", row[0]):
            raise AccountError("bad_credentials", "Your password is wrong.", 401)
        conn.write("DELETE FROM events WHERE api_key_label = ?", (tenant_label(user_id),))
        conn.write("DELETE FROM api_keys WHERE user_id = ?", (user_id,))
        conn.write("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.write("DELETE FROM users WHERE id = ?", (user_id,))


# ---- API keys ----

def create_key(user_id: int, name: str) -> Dict:
    name = (name or "").strip()[:60] or "default"
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    with store._Conn() as conn:
        (active,) = conn.one("SELECT COUNT(*) FROM api_keys WHERE user_id = ? AND revoked_at IS NULL", (user_id,))
        if int(active) >= MAX_KEYS_PER_ACCOUNT:
            raise AccountError("too_many_keys", f"An account can have {MAX_KEYS_PER_ACCOUNT} active keys. Revoke one first.")
        row = conn.one(
            "INSERT INTO api_keys (user_id, name, prefix, key_hash, created_at) VALUES (?,?,?,?,?) RETURNING id",
            (user_id, name, key[:12], _sha(key), time.time()),
        )
        conn.raw.commit()
    return {"id": int(row[0]), "name": name, "prefix": key[:12], "key": key}


def list_keys(user_id: int) -> List[Dict]:
    with store._Conn() as conn:
        rows = conn.all(
            "SELECT id, name, prefix, created_at, last_used_at, revoked_at FROM api_keys "
            "WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        )
    return [
        {"id": int(i), "name": n, "prefix": p, "created_at": c, "last_used_at": lu, "revoked": r is not None}
        for i, n, p, c, lu, r in rows
    ]


def revoke_key(user_id: int, key_id: int) -> None:
    with store._Conn() as conn:
        row = conn.one("SELECT id FROM api_keys WHERE id = ? AND user_id = ? AND revoked_at IS NULL", (key_id, user_id))
        if not row:
            raise AccountError("no_such_key", "That key does not exist or is already revoked.", 404)
        conn.write("UPDATE api_keys SET revoked_at = ? WHERE id = ?", (time.time(), key_id))


def key_tenant(key: str) -> Optional[str]:
    """Tenant label for a live account key, or None. Lookup is by hash, so no secret is compared directly."""
    with store._Conn() as conn:
        row = conn.one("SELECT id, user_id FROM api_keys WHERE key_hash = ? AND revoked_at IS NULL", (_sha(key),))
        if not row:
            return None
        conn.write("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (time.time(), row[0]))
    return tenant_label(int(row[1]))
