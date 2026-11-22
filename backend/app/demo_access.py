"""Shared submission demo: opaque sessions, read-only reviewers and persistent budgets."""

import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Integer,
    String,
    Table,
    delete,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.models import Base

sessions = Table(
    "demo_sessions", Base.metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("role", String(12), nullable=False),
    Column("credential_version", String(64), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    CheckConstraint("role IN ('admin','reviewer')", name="ck_demo_session_role"),
)
counters = Table(
    "demo_usage_counters", Base.metadata,
    Column("scope", String(40), primary_key=True),
    Column("window_start", BigInteger, primary_key=True),
    Column("count", Integer, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    CheckConstraint("count >= 0", name="ck_demo_usage_count"),
)
router = APIRouter(prefix="/auth", tags=["submission demo"])


def utc_now():
    return datetime.now(UTC)


def aware(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class AccessError(Exception):
    def __init__(self, status, message, retry_after=None):
        super().__init__(message)
        self.status, self.retry_after = status, retry_after


def bearer(value):
    if not value.startswith("Bearer "):
        return None
    token = value[7:]
    return token if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) else None


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def take_limits(engine, limits, now):
    """Reserve all applicable budgets atomically, shared across sessions and processes."""
    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            connection.execute(text("SELECT pg_advisory_xact_lock(264906, 19)"))
        connection.execute(delete(counters).where(counters.c.expires_at <= now))
        updates = []
        for scope, seconds, maximum in limits:
            offset = 9 * 3600 if seconds == 86400 else 0  # Midnight KST for daily budgets.
            start = int((now.timestamp() + offset) // seconds) * seconds - offset
            where = (counters.c.scope == scope, counters.c.window_start == start)
            count = connection.scalar(select(counters.c.count).where(*where))
            if (count or 0) >= maximum:
                retry = max(1, int(start + seconds - now.timestamp()) + 1)
                raise AccessError(429, "사용 한도에 도달했어요. 잠시 후 다시 시도해 주세요.", retry)
            updates.append((scope, start, where, count, seconds))
        for scope, start, where, count, seconds in updates:
            if count is None:
                connection.execute(insert(counters).values(
                    scope=scope, window_start=start, count=1,
                    expires_at=datetime.fromtimestamp(start + seconds, UTC),
                ))
            else:
                connection.execute(update(counters).where(*where).values(count=count + 1))


class DemoAccess:
    def __init__(self, engine, settings):
        self.engine, self.settings = engine, settings
        self.passwords = {
            "admin": settings.demo_admin_password.get_secret_value(),
            "reviewer": settings.demo_reviewer_password.get_secret_value(),
        }
        self.reviewer_login_enabled = (
            16 <= len(self.passwords["reviewer"]) <= 256
            and self.passwords["admin"] != self.passwords["reviewer"]
        )
        self.configured = 16 <= len(self.passwords["admin"]) <= 256 and (
            settings.demo_public_review_enabled or self.reviewer_login_enabled
        )
        reviewer_secret = self.passwords["reviewer"] if self.reviewer_login_enabled else (
            "public-reviewer:" + self.passwords["admin"]
        )
        version_secrets = {
            "admin": self.passwords["admin"],
            "reviewer": reviewer_secret + f":public={settings.demo_public_review_enabled}",
        }
        self.versions = {
            role: hashlib.pbkdf2_hmac(
                "sha256", password.encode(), b"fields-clue-demo-v1", 210000
            ).hex()
            for role, password in version_secrets.items()
        } if self.configured else {}

    def require_configured(self):
        if not self.configured:
            raise AccessError(503, "로그인 설정을 준비 중이에요. 관리자에게 문의해 주세요.")

    def session(self, token, now):
        if token is None:
            return None
        with self.engine.connect() as connection:
            row = connection.execute(select(sessions).where(
                sessions.c.token_hash == token_hash(token)
            )).first()
        if (
            row is None or aware(row.expires_at) <= now
            or not hmac.compare_digest(row.credential_version, self.versions.get(row.role, ""))
        ):
            return None
        return {"role": row.role, "expires_at": aware(row.expires_at).isoformat()}

    def login(self, role, password, now):
        self.require_configured()
        take_limits(self.engine, [("login_minute", 60, 20)], now)
        valid = hmac.compare_digest(password.encode(), self.passwords[role].encode())
        if not valid or (role == "reviewer" and not self.reviewer_login_enabled):
            raise AccessError(401, "계정 종류와 비밀번호를 확인해 주세요.")
        return self.issue_session(role, now)

    def review(self, now):
        if not self.settings.demo_public_review_enabled:
            raise AccessError(404, "공개 체험이 활성화되어 있지 않아요.")
        self.require_configured()
        take_limits(self.engine, [("review_login_minute", 60, 30)], now)
        return self.issue_session("reviewer", now)

    def issue_session(self, role, now):
        token = token_urlsafe(32)
        expires = now + timedelta(minutes=self.settings.demo_session_minutes)
        with self.engine.begin() as connection:
            connection.execute(delete(sessions).where(sessions.c.expires_at <= now))
            connection.execute(insert(sessions).values(
                token_hash=token_hash(token), role=role,
                credential_version=self.versions[role], expires_at=expires,
            ))
        return {"access_token": token, "role": role, "expires_at": expires.isoformat()}

    def logout(self, token):
        if token:
            with self.engine.begin() as connection:
                connection.execute(
                    delete(sessions).where(sessions.c.token_hash == token_hash(token))
                )

    def authorize(self, method, path, token):
        self.require_configured()
        now = utc_now()
        session = self.session(token, now)
        if session is None:
            raise AccessError(401, "로그인이 필요해요. 다시 로그인해 주세요.")
        if method not in {"GET", "HEAD"}:
            if session["role"] != "admin":
                raise AccessError(
                    403, "심사자 계정은 읽기 전용이에요. 변경은 관리자만 할 수 있어요."
                )
            limits = [("mutation_minute", 60, 120)]
            if path.endswith("/location/address-search"):
                limits += [("geocode_minute", 60, 10),
                           ("geocode_day", 86400, self.settings.demo_geocode_daily_limit)]
            elif path.endswith("/checklists/refresh"):
                limits += [("forecast_minute", 60, 5),
                           ("forecast_day", 86400, self.settings.demo_forecast_daily_limit)]
            elif path.endswith("/assistant/preview") or path.endswith("/ask"):
                limits += [("ai_minute", 60, 3),
                           ("ai_day", 86400, self.settings.demo_ai_daily_limit)]
            take_limits(self.engine, limits, now)
        return session


class DemoAccessMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, service):
        super().__init__(app)
        self.service = service

    async def dispatch(self, request, call_next):
        path = request.url.path
        public = path in {"/health", "/auth/session", "/auth/login", "/auth/logout", "/auth/review"}
        if self.service.settings.demo_auth_enabled and not public and request.method != "OPTIONS":
            try:
                await run_in_threadpool(
                    self.service.authorize, request.method, path,
                    bearer(request.headers.get("Authorization", "")),
                )
            except AccessError as error:
                return error_response(error)
            except SQLAlchemyError:
                return JSONResponse(
                    {"detail": "인증을 확인하지 못했어요. 관리자에게 문의해 주세요."},
                    status_code=503,
                    headers={"Cache-Control": "no-store"},
                )
        response = await call_next(request)
        if self.service.settings.demo_auth_enabled:
            response.headers["Cache-Control"] = "no-store"
        return response


def error_response(error):
    headers = {"Cache-Control": "no-store"}
    if error.status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if error.retry_after is not None:
        headers["Retry-After"] = str(error.retry_after)
    return JSONResponse({"detail": str(error)}, status_code=error.status, headers=headers)


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "reviewer"]
    password: SecretStr = Field(min_length=1, max_length=256)


@router.get("/session")
def session_status(request: Request):
    access = request.app.state.demo_access
    if not access.settings.demo_auth_enabled:
        return {"enabled": False, "configured": False, "role": "admin", "expires_at": None}
    if not access.configured:
        return {"enabled": True, "configured": False, "role": None, "expires_at": None}
    try:
        session = access.session(bearer(request.headers.get("Authorization", "")), utc_now())
    except SQLAlchemyError:
        raise HTTPException(503, "인증 DB를 준비 중이에요. 관리자에게 문의해 주세요.") from None
    return {
        "enabled": True, "configured": True, "role": None, "expires_at": None,
        "public_review_enabled": access.settings.demo_public_review_enabled,
        "reviewer_login_enabled": access.reviewer_login_enabled,
    } | (session or {})


@router.post("/login")
async def login(request: Request):
    access = request.app.state.demo_access
    if not access.settings.demo_auth_enabled:
        raise HTTPException(409, "로컬 개발 모드에서는 로그인이 필요하지 않아요.")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 2048:
            raise HTTPException(413, "로그인 입력 크기를 확인하세요.")
    try:
        body = LoginInput.model_validate_json(bytes(raw))
    except ValidationError:
        raise HTTPException(422, "계정 종류와 비밀번호 입력을 확인하세요.") from None
    try:
        return await run_in_threadpool(
            access.login, body.role, body.password.get_secret_value(), utc_now()
        )
    except AccessError as error:
        return error_response(error)
    except SQLAlchemyError:
        raise HTTPException(503, "인증 DB를 준비 중이에요. 관리자에게 문의해 주세요.") from None


@router.post("/logout", status_code=204)
def logout(request: Request):
    try:
        request.app.state.demo_access.logout(bearer(request.headers.get("Authorization", "")))
    except SQLAlchemyError:
        raise HTTPException(503, "로그아웃을 확인하지 못했어요. 다시 시도해 주세요.") from None
    return Response(status_code=204)


@router.post("/review")
def review(request: Request):
    access = request.app.state.demo_access
    if not access.settings.demo_auth_enabled:
        raise HTTPException(409, "로컬 개발 모드에서는 체험 로그인이 필요하지 않아요.")
    try:
        return access.review(utc_now())
    except AccessError as error:
        return error_response(error)
    except SQLAlchemyError:
        raise HTTPException(503, "인증 DB를 준비 중이에요. 관리자에게 문의해 주세요.") from None
