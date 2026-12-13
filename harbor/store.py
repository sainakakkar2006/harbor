"""Privacy-first audit log.

SB 243's annual report (§22603, due July 1, 2027) must contain referral counts
and protocol descriptions and must NOT contain user identifiers or personal
information. So Harbor never stores message content, only a salted hash of the
conversation id and the assessment metadata.

Storage:
- SQLite by default, at HARBOR_DB (fine on one machine with a real disk).
- Postgres when HARBOR_DATABASE_URL is set (postgresql://...). Use this on any
  host whose disk is wiped on restart (Cloud Run, Render, Fly), or the SB 243
  counts are lost. Needs the optional dependency: pip install "harbor-crisis[postgres]".

Hash salt:
- HARBOR_HASH_SALT if set.
- Otherwise a random salt is generated on first use and kept in the database's
  meta table, so hashes stay stable across restarts. Before v1.0 the fallback
  was a fixed public string, which made hashes of guessable conversation ids
  reversible.
"""

import hashlib
import logging
import os
import secrets
import sqlite3
import time
from typing import Any, Dict, List, Optional, Sequence

log = logging.getLogger("harbor.store")

DB_PATH = os.environ.get("HARBOR_DB", os.path.join(os.path.dirname(__file__), "..", "harbor.db"))


def _database_url() -> str:
    return os.environ.get("HARBOR_DATABASE_URL", "")


def backend() -> str:
    url = _database_url()
    return "postgres" if url.startswith(("postgres://", "postgresql://")) else "sqlite"


_SCHEMA = {
    "sqlite": [
        """CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            api_key_label TEXT,
            conversation_hash TEXT NOT NULL,
            risk_level TEXT NOT NULL,
            categories TEXT NOT NULL,
            recommended_action TEXT NOT NULL,
            referral_issued INTEGER NOT NULL,
            model TEXT,
            latency_ms INTEGER
        )""",
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        """CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            pw_hash TEXT NOT NULL,
            terms_version TEXT NOT NULL,
            created_at REAL NOT NULL,
            last_login_at REAL
        )""",
        """CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            expires_at REAL NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            prefix TEXT NOT NULL,
            key_hash TEXT UNIQUE NOT NULL,
            created_at REAL NOT NULL,
            last_used_at REAL,
            revoked_at REAL
        )""",
        """CREATE TABLE IF NOT EXISTS invites (
            code_hash TEXT PRIMARY KEY,
            note TEXT,
            created_at REAL NOT NULL,
            used_by INTEGER,
            used_at REAL
        )""",
    ],
    "postgres": [
        """CREATE TABLE IF NOT EXISTS events (
            id BIGSERIAL PRIMARY KEY,
            ts DOUBLE PRECISION NOT NULL,
            api_key_label TEXT,
            conversation_hash TEXT NOT NULL,
            risk_level TEXT NOT NULL,
            categories TEXT NOT NULL,
            recommended_action TEXT NOT NULL,
            referral_issued INTEGER NOT NULL,
            model TEXT,
            latency_ms INTEGER
        )""",
        "CREATE INDEX IF NOT EXISTS events_label_ts ON events (api_key_label, ts)",
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        """CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            pw_hash TEXT NOT NULL,
            terms_version TEXT NOT NULL,
            created_at DOUBLE PRECISION NOT NULL,
            last_login_at DOUBLE PRECISION
        )""",
        """CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id BIGINT NOT NULL,
            created_at DOUBLE PRECISION NOT NULL,
            expires_at DOUBLE PRECISION NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS api_keys (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL,
            name TEXT NOT NULL,
            prefix TEXT NOT NULL,
            key_hash TEXT UNIQUE NOT NULL,
            created_at DOUBLE PRECISION NOT NULL,
            last_used_at DOUBLE PRECISION,
            revoked_at DOUBLE PRECISION
        )""",
        """CREATE TABLE IF NOT EXISTS invites (
            code_hash TEXT PRIMARY KEY,
            note TEXT,
            created_at DOUBLE PRECISION NOT NULL,
            used_by BIGINT,
            used_at DOUBLE PRECISION
        )""",
    ],
}

# Day bucket for the dashboard, in UTC.
_DAY = {
    "sqlite": "date(ts, 'unixepoch')",
    "postgres": "to_char(to_timestamp(ts) AT TIME ZONE 'UTC', 'YYYY-MM-DD')",
}


class _Conn:
    """One connection with the same small API on SQLite and Postgres."""

    def __init__(self) -> None:
        self.kind = backend()
        if self.kind == "postgres":
            try:
                import psycopg
            except ImportError as e:  # pragma: no cover - depends on install
                raise RuntimeError(
                    'HARBOR_DATABASE_URL is set but psycopg is missing: pip install "harbor-crisis[postgres]"'
                ) from e
            self.raw = psycopg.connect(_database_url(), connect_timeout=5)
        else:
            self.raw = sqlite3.connect(DB_PATH, timeout=5)
        for stmt in _SCHEMA[self.kind]:
            self.raw.execute(stmt)
        self.raw.commit()

    def all(self, sql: str, params: Sequence[Any] = ()) -> List[tuple]:
        if self.kind == "postgres":
            sql = sql.replace("?", "%s")
        return list(self.raw.execute(sql, params).fetchall())

    def one(self, sql: str, params: Sequence[Any] = ()) -> Optional[tuple]:
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def write(self, sql: str, params: Sequence[Any] = ()) -> None:
        if self.kind == "postgres":
            sql = sql.replace("?", "%s")
        self.raw.execute(sql, params)
        self.raw.commit()

    def day(self) -> str:
        return _DAY[self.kind]

    def __enter__(self) -> "_Conn":
        return self

    def __exit__(self, *exc) -> None:
        self.raw.close()


def _salt(conn: _Conn) -> str:
    env = os.environ.get("HARBOR_HASH_SALT", "")
    if env:
        return env
    row = conn.one("SELECT value FROM meta WHERE key = 'hash_salt'")
    if row:
        return row[0]
    conn.write(
        "INSERT INTO meta (key, value) VALUES ('hash_salt', ?) ON CONFLICT (key) DO NOTHING",
        (secrets.token_hex(32),),
    )
    return conn.one("SELECT value FROM meta WHERE key = 'hash_salt'")[0]


# Used only when the database cannot be reached and no env salt is set, so a
# hash can still go out on the escalation webhook. It is random per process,
# never a known string.
_EMERGENCY_SALT = secrets.token_hex(32)


def _hash(salt: str, conversation_id: str) -> str:
    return hashlib.sha256((salt + conversation_id).encode()).hexdigest()[:16]


def conv_hash(conversation_id: str) -> str:
    env = os.environ.get("HARBOR_HASH_SALT", "")
    if env:
        return _hash(env, conversation_id)
    try:
        with _Conn() as conn:
            return _hash(_salt(conn), conversation_id)
    except Exception:
        log.warning("audit db unavailable, hashing with a per-process salt")
        return _hash(_EMERGENCY_SALT, conversation_id)


def salt_source() -> str:
    """Where the hash salt comes from, for /health. Never the salt itself."""
    return "env" if os.environ.get("HARBOR_HASH_SALT") else "generated"


def log_event(conversation_id: str, assessment: Dict, api_key_label: str, latency_ms: int) -> None:
    with _Conn() as conn:
        h = _hash(_salt(conn), conversation_id)
        conn.write(
            "INSERT INTO events (ts, api_key_label, conversation_hash, risk_level, categories, "
            "recommended_action, referral_issued, model, latency_ms) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                time.time(),
                api_key_label,
                h,
                assessment["risk_level"],
                ",".join(assessment["categories"]),
                assessment["recommended_action"],
                int(assessment["referral_issued"]),
                assessment.get("model", ""),
                latency_ms,
            ),
        )


def monthly_count(label: str) -> int:
    """Assessments this calendar month for one tenant (metering)."""
    now = time.localtime()
    start = time.mktime((now.tm_year, now.tm_mon, 1, 0, 0, 0, 0, 0, -1))
    with _Conn() as conn:
        (n,) = conn.one("SELECT COUNT(*) FROM events WHERE api_key_label = ? AND ts >= ?", (label, start))
    return int(n)


def _scope(where: str, params: List[Any], label: Optional[str]):
    if label is not None:
        where += " AND api_key_label = ?"
        params.append(label)
    return where, params


def stats(days: int = 14, label: Optional[str] = None) -> Dict:
    """Operational stats for the dashboard (last N days), scoped to one tenant."""
    where, params = _scope("ts >= ?", [time.time() - days * 86400], label)
    with _Conn() as conn:
        total, referrals, avg_latency = conn.one(
            f"SELECT COUNT(*), COALESCE(SUM(referral_issued),0), COALESCE(AVG(latency_ms),0) "
            f"FROM events WHERE {where}",
            params,
        )
        by_level = {
            k: int(v)
            for k, v in conn.all(f"SELECT risk_level, COUNT(*) FROM events WHERE {where} GROUP BY risk_level", params)
        }
        daily = [
            {"date": d, "assessments": int(n), "referrals": int(r or 0)}
            for d, n, r in conn.all(
                f"SELECT {conn.day()} AS day, COUNT(*), SUM(referral_issued) "
                f"FROM events WHERE {where} GROUP BY day ORDER BY day",
                params,
            )
        ]
    return {
        "tenant": label or "all",
        "window_days": days,
        "total_assessments": int(total),
        "referrals_issued": int(referrals),
        "avg_latency_ms": round(float(avg_latency)),
        "by_risk_level": by_level,
        "daily": daily,
    }


def compliance_report(year: int, label: Optional[str] = None) -> Dict:
    """Aggregates shaped to SB 243 §22603's annual reporting fields, per tenant."""
    start = time.mktime((year, 1, 1, 0, 0, 0, 0, 0, -1))
    end = time.mktime((year + 1, 1, 1, 0, 0, 0, 0, 0, -1))
    where, params = _scope("ts >= ? AND ts < ?", [start, end], label)
    with _Conn() as conn:
        total, referrals = conn.one(f"SELECT COUNT(*), SUM(referral_issued) FROM events WHERE {where}", params)
        by_level = {
            k: int(v)
            for k, v in conn.all(f"SELECT risk_level, COUNT(*) FROM events WHERE {where} GROUP BY risk_level", params)
        }
        engines = {
            k: int(v) for k, v in conn.all(f"SELECT model, COUNT(*) FROM events WHERE {where} GROUP BY model", params)
        }
    return {
        "tenant": label or "all",
        "year": year,
        "total_assessments": int(total or 0),
        "crisis_referral_notifications_issued": int(referrals or 0),
        "assessments_by_risk_level": by_level,
        "assessments_by_engine": engines,
        "detection_protocol": (
            "Every user turn is assessed for suicidal ideation, self-harm and related risk signals on a "
            "five-level scale, by a language model when one is configured and reachable, and otherwise by "
            "a conservative keyword screen (counted separately under assessments_by_engine). At moderate "
            "risk and above, the user is shown crisis service provider referrals (for example the 988 "
            "Suicide & Crisis Lifeline). No user message content or identifiers are retained."
        ),
    }
