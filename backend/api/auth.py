"""
Опциональная защита приватного демо по единому паролю (BOOKWEAVER_ACCESS_PASSWORD)
с подписанной HttpOnly cookie на 90 дней.

Если BOOKWEAVER_ACCESS_PASSWORD не задан — авторизация полностью отключена.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

COOKIE_NAME = "bw_session"
SESSION_TTL_SECONDS = 90 * 24 * 60 * 60  # 90 дней

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


class LoginRequest(BaseModel):
    password: str


class AuthStatusResponse(BaseModel):
    auth_required: bool
    authenticated: bool


def get_access_password() -> str:
    return os.environ.get("BOOKWEAVER_ACCESS_PASSWORD", "").strip()


def is_auth_enabled() -> bool:
    return bool(get_access_password())


def _signing_key(password: str) -> bytes:
    extra = os.environ.get("BOOKWEAVER_SESSION_SECRET", "")
    return hashlib.sha256(f"bw-session-v1:{password}:{extra}".encode("utf-8")).digest()


def create_session_token(password: str, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    expires = int(time.time()) + ttl_seconds
    payload = f"bw_v1:{expires}"
    sig = hmac.new(_signing_key(password), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{expires}.{sig}"


def verify_session_token(token: Optional[str], password: str) -> bool:
    if not token or "." not in token:
        return False
    expires_str, sig = token.split(".", 1)
    if not expires_str.isdigit():
        return False
    expires = int(expires_str)
    if expires <= int(time.time()):
        return False
    payload = f"bw_v1:{expires}"
    expected = hmac.new(_signing_key(password), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def _is_https_request(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return forwarded_proto == "https" or request.url.scheme == "https"


@router.get("/status", response_model=AuthStatusResponse)
async def auth_status(request: Request) -> AuthStatusResponse:
    password = get_access_password()
    if not password:
        return AuthStatusResponse(auth_required=False, authenticated=True)
    token = request.cookies.get(COOKIE_NAME)
    return AuthStatusResponse(
        auth_required=True,
        authenticated=verify_session_token(token, password),
    )


@router.post("/login", response_model=AuthStatusResponse)
async def auth_login(req: LoginRequest, request: Request, response: Response) -> AuthStatusResponse:
    password = get_access_password()
    if not password:
        return AuthStatusResponse(auth_required=False, authenticated=True)

    if not hmac.compare_digest(req.password, password):
        await asyncio.sleep(0.4)
        raise HTTPException(status_code=401, detail="Invalid password.")

    token = create_session_token(password)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return AuthStatusResponse(auth_required=True, authenticated=True)


@router.post("/logout", response_model=AuthStatusResponse)
async def auth_logout(response: Response) -> AuthStatusResponse:
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return AuthStatusResponse(auth_required=is_auth_enabled(), authenticated=not is_auth_enabled())
