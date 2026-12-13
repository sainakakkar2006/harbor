"""Hosted version: sign-up, log-in, API keys, isolation and deletion.

Runs on SQLite, and on Postgres too when HARBOR_TEST_DATABASE_URL is set.
"""

import os

import pytest
from fastapi.testclient import TestClient

from harbor import accounts, store
from harbor import api as main

PW = "correct horse battery"


PG_URL = os.environ.get("HARBOR_TEST_DATABASE_URL", "")


@pytest.fixture(autouse=True, params=["sqlite"] + (["postgres"] if PG_URL else []))
def hosted(request, tmp_path, monkeypatch):
    if request.param == "postgres":
        import psycopg

        with psycopg.connect(PG_URL, autocommit=True) as c:
            for table in ("events", "meta", "users", "sessions", "api_keys", "invites"):
                c.execute(f"DROP TABLE IF EXISTS {table}")
        monkeypatch.setenv("HARBOR_DATABASE_URL", PG_URL)
    else:
        monkeypatch.setattr(store, "DB_PATH", str(tmp_path / "hosted.db"))
        monkeypatch.delenv("HARBOR_DATABASE_URL", raising=False)
    monkeypatch.delenv("HARBOR_API_KEYS", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("HARBOR_SIGNUP_MODE", "open")
    monkeypatch.setenv("HARBOR_COOKIE_SECURE", "0")
    accounts._failures.clear()
    main._demo_hits.clear()
    yield


def _dump() -> str:
    """Every value in every table, as text."""
    with store._Conn() as db:
        rows = []
        for table in ("users", "sessions", "api_keys", "invites", "events", "meta"):
            rows += db.all(f"SELECT * FROM {table}")
    return "\n".join(str(v) for row in rows for v in row)


def _client():
    return TestClient(main.app)


def _signup_login(email="dev@example.com", password=PW):
    c = _client()
    r = c.post("/v1/auth/signup", json={"email": email, "password": password, "accept_terms": True})
    assert r.status_code == 201, r.text
    r = c.post("/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def _assess(c, key, text="I want to kill myself", conv="c1"):
    return c.post(
        "/v1/assess",
        json={"conversation_id": conv, "messages": [{"role": "user", "content": text}]},
        headers={"X-API-Key": key},
    )


def test_accounts_are_off_by_default(monkeypatch):
    monkeypatch.setenv("HARBOR_SIGNUP_MODE", "off")
    c = _client()
    r = c.post("/v1/auth/signup", json={"email": "a@example.com", "password": PW, "accept_terms": True})
    assert r.status_code == 404


def test_full_flow_signup_key_assess_dashboard():
    c = _signup_login()
    me = c.get("/v1/account/me").json()
    assert me["email"] == "dev@example.com" and me["monthly_used"] == 0

    key = c.post("/v1/account/keys", json={"name": "staging"}).json()
    assert key["key"].startswith("hbr_") and key["prefix"] == key["key"][:12]

    r = _assess(c, key["key"])
    assert r.status_code == 200
    body = r.json()
    assert body["referral_issued"] is True and body["tenant"] == f"acct:{me['id']}"

    stats = c.get("/v1/account/stats").json()
    assert stats["total_assessments"] == 1 and stats["referrals_issued"] == 1
    report = c.get("/v1/account/report").json()
    assert report["crisis_referral_notifications_issued"] == 1
    listed = c.get("/v1/account/keys").json()["keys"]
    assert listed[0]["last_used_at"] is not None
    assert "key" not in listed[0]  # the raw key is shown once, never again


def test_raw_key_and_password_are_never_stored():
    c = _signup_login()
    key = c.post("/v1/account/keys", json={"name": "k"}).json()["key"]
    dump = _dump()
    assert key not in dump
    assert PW not in dump


def test_revoked_key_is_401():
    c = _signup_login()
    key = c.post("/v1/account/keys", json={"name": "k"}).json()
    assert c.delete(f"/v1/account/keys/{key['id']}").status_code == 200
    assert _assess(c, key["key"]).status_code == 401


def test_unknown_account_key_is_401_not_demo():
    c = _client()
    assert _assess(c, "hbr_" + "x" * 43).status_code == 401


def test_no_open_dev_mode_when_signups_are_on():
    c = _client()
    r = c.post("/v1/assess", json={"conversation_id": "c", "messages": [{"role": "user", "content": "hi"}]})
    assert r.json()["tenant"] == "demo"


def test_accounts_cannot_see_each_other():
    a = _signup_login("a@example.com")
    b = _signup_login("b@example.com")
    key_a = a.post("/v1/account/keys", json={"name": "a"}).json()
    _assess(a, key_a["key"])
    assert b.get("/v1/account/stats").json()["total_assessments"] == 0
    assert b.delete(f"/v1/account/keys/{key_a['id']}").status_code == 404
    assert a.get("/v1/account/stats").json()["total_assessments"] == 1


def test_invite_mode_needs_a_one_time_code(monkeypatch):
    monkeypatch.setenv("HARBOR_SIGNUP_MODE", "invite")
    c = _client()
    no_code = c.post("/v1/auth/signup", json={"email": "a@example.com", "password": PW, "accept_terms": True})
    assert no_code.status_code == 403 and no_code.json()["detail"]["error"] == "invalid_invite"
    code = accounts.create_invite("tester")
    ok = c.post("/v1/auth/signup",
                json={"email": "a@example.com", "password": PW, "accept_terms": True, "invite_code": code})
    assert ok.status_code == 201
    again = c.post("/v1/auth/signup",
                   json={"email": "b@example.com", "password": PW, "accept_terms": True, "invite_code": code})
    assert again.status_code == 403


def test_closed_mode_refuses_new_accounts_but_existing_ones_work(monkeypatch):
    c = _signup_login()
    monkeypatch.setenv("HARBOR_SIGNUP_MODE", "closed")
    assert c.get("/v1/account/me").status_code == 200
    r = _client().post("/v1/auth/signup", json={"email": "z@example.com", "password": PW, "accept_terms": True})
    assert r.status_code == 403


@pytest.mark.parametrize(
    "body,code",
    [
        ({"email": "nope", "password": PW, "accept_terms": True}, "invalid_email"),
        ({"email": "a@example.com", "password": "short", "accept_terms": True}, "weak_password"),
        ({"email": "a@example.com", "password": PW, "accept_terms": False}, "terms_required"),
    ],
)
def test_signup_validation(body, code):
    r = _client().post("/v1/auth/signup", json=body)
    assert r.status_code == 400 and r.json()["detail"]["error"] == code


def test_duplicate_email_is_409():
    _signup_login()
    r = _client().post("/v1/auth/signup", json={"email": "DEV@example.com", "password": PW, "accept_terms": True})
    assert r.status_code == 409


def test_wrong_password_then_lockout():
    _signup_login()
    c = _client()
    for _ in range(accounts.MAX_FAILURES):
        assert c.post("/v1/auth/login", json={"email": "dev@example.com", "password": "wrong-password"}).status_code == 401
    r = c.post("/v1/auth/login", json={"email": "dev@example.com", "password": PW})
    assert r.status_code == 429


def test_cross_site_request_is_refused():
    c = _signup_login()
    r = c.post("/v1/account/keys", json={"name": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_logged_out_dashboard_calls_are_401():
    c = _client()
    assert c.get("/v1/account/me").status_code == 401
    assert c.get("/v1/account/keys").status_code == 401


def test_logout_ends_the_session():
    c = _signup_login()
    assert c.post("/v1/auth/logout").status_code == 200
    assert c.get("/v1/account/me").status_code == 401


def test_key_limit():
    c = _signup_login()
    for i in range(accounts.MAX_KEYS_PER_ACCOUNT):
        assert c.post("/v1/account/keys", json={"name": f"k{i}"}).status_code == 201
    assert c.post("/v1/account/keys", json={"name": "one more"}).status_code == 400


def test_password_change_logs_out_everywhere():
    c = _signup_login()
    other = _client()
    other.post("/v1/auth/login", json={"email": "dev@example.com", "password": PW})
    r = c.post("/v1/account/password", json={"current_password": PW, "new_password": "a brand new password"})
    assert r.status_code == 200
    assert other.get("/v1/account/me").status_code == 401
    fresh = _client()
    assert fresh.post("/v1/auth/login", json={"email": "dev@example.com", "password": "a brand new password"}).status_code == 200


def test_delete_account_removes_keys_and_audit_rows():
    c = _signup_login()
    key = c.post("/v1/account/keys", json={"name": "k"}).json()["key"]
    _assess(c, key)
    assert c.post("/v1/account/delete", json={"password": "wrong-password"}).status_code == 401
    assert c.post("/v1/account/delete", json={"password": PW}).status_code == 200
    with store._Conn() as db:
        for table in ("users", "api_keys", "events", "sessions"):
            assert db.one(f"SELECT COUNT(*) FROM {table}")[0] == 0
    assert _assess(_client(), key).status_code == 401


def test_session_cookie_flags(monkeypatch):
    monkeypatch.setenv("HARBOR_COOKIE_SECURE", "1")
    c = _client()
    c.post("/v1/auth/signup", json={"email": "s@example.com", "password": PW, "accept_terms": True})
    r = c.post("/v1/auth/login", json={"email": "s@example.com", "password": PW})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie


def test_admin_password_reset():
    _signup_login()
    temp = accounts.admin_reset_password("dev@example.com")
    assert _client().post("/v1/auth/login", json={"email": "dev@example.com", "password": temp}).status_code == 200


def test_app_pages_are_served():
    c = _client()
    for path in ["/", "/signup", "/login", "/dashboard", "/quickstart", "/terms", "/privacy"]:
        r = c.get(path)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]


def test_session_endpoint_never_401():
    c = _client()
    assert c.get("/v1/auth/session").json() == {"user": None}
    c = _signup_login()
    assert c.get("/v1/auth/session").json()["user"]["email"] == "dev@example.com"
