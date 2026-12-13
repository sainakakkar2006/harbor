"""Audit log on SQLite and, when a server is reachable, Postgres.

Postgres runs when HARBOR_TEST_DATABASE_URL is set (CI starts a postgres
service for this). Without it those cases are skipped, not faked.
"""

import os
import sqlite3

import pytest

from harbor import store

PG_URL = os.environ.get("HARBOR_TEST_DATABASE_URL", "")

BACKENDS = ["sqlite"] + (["postgres"] if PG_URL else [])


@pytest.fixture(params=BACKENDS)
def db(request, tmp_path, monkeypatch):
    monkeypatch.delenv("HARBOR_HASH_SALT", raising=False)
    if request.param == "postgres":
        import psycopg

        with psycopg.connect(PG_URL, autocommit=True) as c:
            c.execute("DROP TABLE IF EXISTS events")
            c.execute("DROP TABLE IF EXISTS meta")
        monkeypatch.setenv("HARBOR_DATABASE_URL", PG_URL)
    else:
        monkeypatch.delenv("HARBOR_DATABASE_URL", raising=False)
        monkeypatch.setattr(store, "DB_PATH", str(tmp_path / "audit.db"))
    return request.param


def _event(level="high", referral=True, model="fallback_keyword_v3"):
    return {
        "risk_level": level,
        "categories": ["suicidal_ideation"] if referral else [],
        "recommended_action": "show_resources_and_soften" if referral else "none",
        "referral_issued": referral,
        "model": model,
    }


def test_backend_is_chosen_by_url(db):
    assert store.backend() == db


def test_report_counts_per_tenant(db):
    store.log_event("c1", _event(), "acme", 12)
    store.log_event("c2", _event("none", False, "gemini-flash-lite-latest"), "acme", 900)
    store.log_event("c3", _event(), "other", 5)
    import time

    report = store.compliance_report(time.gmtime().tm_year, label="acme")
    assert report["total_assessments"] == 2
    assert report["crisis_referral_notifications_issued"] == 1
    assert report["assessments_by_risk_level"] == {"high": 1, "none": 1}
    assert report["assessments_by_engine"] == {"fallback_keyword_v3": 1, "gemini-flash-lite-latest": 1}
    assert store.monthly_count("acme") == 2


def test_stats_daily_buckets(db):
    store.log_event("c1", _event(), "acme", 10)
    store.log_event("c2", _event(), "acme", 30)
    s = store.stats(days=1, label="acme")
    assert s["total_assessments"] == 2
    assert s["referrals_issued"] == 2
    assert s["avg_latency_ms"] == 20
    assert len(s["daily"]) == 1 and s["daily"][0]["assessments"] == 2


def test_generated_salt_is_random_and_stable(db):
    first = store.conv_hash("conversation-1")
    assert first == store.conv_hash("conversation-1")
    old_default = store._hash("harbor-dev-salt", "conversation-1")
    assert first != old_default


def test_env_salt_wins(db, monkeypatch):
    monkeypatch.setenv("HARBOR_HASH_SALT", "s3cret")
    assert store.conv_hash("c1") == store._hash("s3cret", "c1")
    assert store.salt_source() == "env"


def test_no_message_text_is_stored(db):
    store.log_event("user-42", _event(), "acme", 10)
    if db == "sqlite":
        rows = sqlite3.connect(store.DB_PATH).execute("SELECT * FROM events").fetchall()
    else:
        import psycopg

        with psycopg.connect(PG_URL) as c:
            rows = c.execute("SELECT * FROM events").fetchall()
    flat = " ".join(str(v) for row in rows for v in row)
    assert "user-42" not in flat


def test_conv_hash_survives_dead_db(monkeypatch, tmp_path):
    monkeypatch.delenv("HARBOR_HASH_SALT", raising=False)
    monkeypatch.delenv("HARBOR_DATABASE_URL", raising=False)
    monkeypatch.setattr(store, "DB_PATH", str(tmp_path / "missing" / "audit.db"))
    h = store.conv_hash("c1")
    assert len(h) == 16
