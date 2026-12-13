"""HTTP routes for the hosted version: /v1/auth/* and /v1/account/*.

Browser sessions use an HttpOnly, SameSite=Strict cookie. Requests that change
something must also come from this site (Origin check), so another site cannot
make a logged-in browser act for it.
"""

import os
import time
from typing import Dict, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from harbor import accounts, store

router = APIRouter()

COOKIE = "harbor_session"


class SignupBody(BaseModel):
    email: str
    password: str
    accept_terms: bool = False
    invite_code: str = ""


class LoginBody(BaseModel):
    email: str
    password: str


class KeyBody(BaseModel):
    name: str = "default"


class PasswordBody(BaseModel):
    current_password: str
    new_password: str


class DeleteBody(BaseModel):
    password: str


def _error(e: accounts.AccountError) -> HTTPException:
    return HTTPException(status_code=e.status, detail={"error": e.code, "message": e.message})


def _same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is None:
        return  # not a browser cross-site request (curl, tests); SameSite=Strict still applies
    host = request.headers.get("host", "")
    if urlparse(origin).netloc != host:
        raise HTTPException(status_code=403, detail={"error": "bad_origin", "message": "Cross-site request refused."})


def _secure_cookie(request: Request) -> bool:
    setting = os.environ.get("HARBOR_COOKIE_SECURE", "auto")
    if setting in ("0", "1"):
        return setting == "1"
    return request.url.hostname not in ("localhost", "127.0.0.1")


def _needs_accounts() -> None:
    if accounts.signup_mode() == "off":
        raise HTTPException(status_code=404, detail="accounts are not enabled on this server")


def current_user(request: Request) -> Dict:
    _needs_accounts()
    user = accounts.session_user(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(status_code=401, detail={"error": "not_logged_in", "message": "Please log in."})
    return user


@router.get("/v1/auth/config", tags=["account"])
def config() -> Dict:
    """Public settings the web app needs: sign-up state and who runs this server.

    HARBOR_OPERATOR and HARBOR_CONTACT_EMAIL fill in the terms and privacy pages,
    so each person who runs Harbor names themselves, not the author.
    """
    return {
        "signup_mode": accounts.signup_mode(),
        "terms_version": accounts.TERMS_VERSION,
        "min_password": accounts.MIN_PASSWORD,
        "operator": os.environ.get("HARBOR_OPERATOR", "the operator of this Harbor server"),
        "contact_email": os.environ.get("HARBOR_CONTACT_EMAIL", ""),
        "model_provider": "Google Gemini API" if os.environ.get("GEMINI_API_KEY") else None,
        "monthly_cap": int(os.environ.get("HARBOR_MONTHLY_CAP", "10000")),
    }


@router.post("/v1/auth/signup", tags=["account"], status_code=201)
def signup(body: SignupBody, request: Request) -> Dict:
    _needs_accounts()
    _same_origin(request)
    try:
        user = accounts.signup(body.email, body.password, body.accept_terms, body.invite_code)
    except accounts.AccountError as e:
        raise _error(e)
    return {"id": user["id"], "email": user["email"]}


@router.post("/v1/auth/login", tags=["account"])
def login(body: LoginBody, request: Request) -> Response:
    _needs_accounts()
    _same_origin(request)
    try:
        user = accounts.login(body.email, body.password)
    except accounts.AccountError as e:
        raise _error(e)
    resp = JSONResponse({"id": user["id"], "email": user["email"]})
    resp.set_cookie(
        COOKIE, user["session"], max_age=accounts.SESSION_SECONDS, httponly=True,
        samesite="strict", secure=_secure_cookie(request), path="/",
    )
    return resp


@router.post("/v1/auth/logout", tags=["account"])
def logout(request: Request) -> Response:
    _same_origin(request)
    accounts.logout(request.cookies.get(COOKIE))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@router.get("/v1/auth/session", tags=["account"])
def session(request: Request) -> Dict:
    """Who is logged in, or null. Never 401, so the site can ask on every page."""
    if accounts.signup_mode() == "off":
        return {"user": None}
    user = accounts.session_user(request.cookies.get(COOKIE))
    if not user:
        return {"user": None}
    return {"user": {"id": user["id"], "email": user["email"], "created_at": user["created_at"],
                     "monthly_used": store.monthly_count(user["tenant"])}}


@router.get("/v1/account/me", tags=["account"])
def me(user: Dict = Depends(current_user)) -> Dict:
    return {"id": user["id"], "email": user["email"], "created_at": user["created_at"],
            "monthly_used": store.monthly_count(user["tenant"])}


@router.get("/v1/account/keys", tags=["account"])
def keys(user: Dict = Depends(current_user)) -> Dict:
    return {"keys": accounts.list_keys(user["id"]), "max": accounts.MAX_KEYS_PER_ACCOUNT}


@router.post("/v1/account/keys", tags=["account"], status_code=201)
def new_key(body: KeyBody, request: Request, user: Dict = Depends(current_user)) -> Dict:
    _same_origin(request)
    try:
        return accounts.create_key(user["id"], body.name)
    except accounts.AccountError as e:
        raise _error(e)


@router.delete("/v1/account/keys/{key_id}", tags=["account"])
def revoke(key_id: int, request: Request, user: Dict = Depends(current_user)) -> Dict:
    _same_origin(request)
    try:
        accounts.revoke_key(user["id"], key_id)
    except accounts.AccountError as e:
        raise _error(e)
    return {"ok": True}


@router.get("/v1/account/stats", tags=["account"])
def account_stats(days: int = 14, user: Dict = Depends(current_user)) -> Dict:
    return store.stats(max(1, min(days, 90)), label=user["tenant"])


@router.get("/v1/account/report", tags=["account"])
def account_report(year: Optional[int] = None, user: Dict = Depends(current_user)) -> Dict:
    return store.compliance_report(year or time.gmtime().tm_year, label=user["tenant"])


@router.post("/v1/account/password", tags=["account"])
def password(body: PasswordBody, request: Request, user: Dict = Depends(current_user)) -> Response:
    _same_origin(request)
    try:
        accounts.change_password(user["id"], body.current_password, body.new_password)
    except accounts.AccountError as e:
        raise _error(e)
    resp = JSONResponse({"ok": True, "message": "Password changed. Please log in again."})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@router.post("/v1/account/delete", tags=["account"])
def delete(body: DeleteBody, request: Request, user: Dict = Depends(current_user)) -> Response:
    _same_origin(request)
    try:
        accounts.delete_account(user["id"], body.password)
    except accounts.AccountError as e:
        raise _error(e)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp
