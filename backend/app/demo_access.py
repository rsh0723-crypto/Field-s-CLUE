"""Shared submission demo: opaque sessions, read-only reviewers and persistent budgets."""

import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    delete,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.models import Base, Farm

sessions = Table(
    "demo_sessions", Base.metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("role", String(12), nullable=False),
    Column("credential_version", String(64), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    Column("visitor_id", String(32)),
    Column("nickname", String(24)),
    CheckConstraint("role IN ('admin','reviewer','visitor')", name="ck_demo_session_role"),
    CheckConstraint("role <> 'visitor' OR visitor_id IS NOT NULL", name="ck_demo_session_visitor"),
)
# The fixed synthetic demo farm (same derivation as app.demo_fixture.FARM_ID; a test keeps
# them equal). When it exists, reviewers and visitors see only this shared farm; other shared
# farms stay admin-only.
FIXED_DEMO_FARM_ID = str(uuid5(NAMESPACE_URL, "fields-clue:submission-v1:farm"))


def fixed_demo_present(connection) -> bool:
    return connection.scalar(select(Farm.id).where(Farm.id == FIXED_DEMO_FARM_ID)) is not None


# A farm with a row here belongs to one visitor; farms without a row are shared demo farms.
visitor_farms = Table(
    "visitor_farms", Base.metadata,
    Column("farm_id", ForeignKey("farms.id"), primary_key=True),
    Column("visitor_id", String(32), nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
# A returning visitor: nickname + 4-digit number. `id` is the visitor id of their farms.
farmers = Table(
    "farmers", Base.metadata,
    Column("id", String(36), primary_key=True),
    Column("nickname", String(24), nullable=False),
    Column("nickname_key", String(48), nullable=False, unique=True),
    Column("pin_hash", String(200), nullable=False),
    Column("failed_count", Integer, nullable=False, server_default="0"),
    Column("locked_until", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
PIN_ROUNDS = 200_000
MAX_PIN_FAILURES = 5
PIN_LOCK = timedelta(minutes=10)


def nickname_key(nickname: str) -> str:
    """Case and spaces do not make a different farmer."""
    return re.sub(r"\s+", "", nickname).casefold()[:48]


def hash_pin(pin: str, salt: bytes | None = None) -> str:
    salt = salt or token_urlsafe(16).encode()
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, PIN_ROUNDS).hex()
    return f"pbkdf2_sha256${PIN_ROUNDS}${salt.decode()}${digest}"


def pin_matches(pin: str, stored: str) -> bool:
    try:
        _, rounds, salt, digest = stored.split("$")
        check = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), int(rounds)).hex()
    except ValueError:
        return False
    return hmac.compare_digest(check, digest)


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
            # Changing the admin password or turning visitors off ends every visitor session.
            "visitor": "visitor:" + self.passwords["admin"]
            + f":enabled={settings.demo_visitor_enabled}",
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
        return {
            "role": row.role, "expires_at": aware(row.expires_at).isoformat(),
            "visitor_id": row.visitor_id, "nickname": row.nickname,
        }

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

    def visit(self, nickname, pin, now):
        """New nickname: register it with the number. Known nickname: the number must match."""
        if not self.settings.demo_visitor_enabled:
            raise AccessError(404, "내 밭 체험이 활성화되어 있지 않아요.")
        self.require_configured()
        take_limits(self.engine, [("visit_login_minute", 60, 20)], now)
        key = nickname_key(nickname)
        refused = None
        with self.engine.begin() as connection:
            row = connection.execute(
                select(farmers).where(farmers.c.nickname_key == key)
            ).mappings().first()
            if row is None:
                farmer_id = token_urlsafe(16)
                connection.execute(insert(farmers).values(
                    id=farmer_id, nickname=nickname, nickname_key=key, pin_hash=hash_pin(pin),
                    failed_count=0, created_at=now,
                ))
                created, shown = True, nickname
            else:
                locked = row["locked_until"]
                if locked is not None and locked.tzinfo is None:
                    locked = locked.replace(tzinfo=UTC)
                if locked is not None and locked > now:
                    raise AccessError(
                        429, "숫자를 여러 번 틀려 잠시 막았어요. 10분 뒤 다시 시도해 주세요.")
                if not pin_matches(pin, row["pin_hash"]):
                    failures = row["failed_count"] + 1
                    connection.execute(update(farmers).where(farmers.c.id == row["id"]).values(
                        failed_count=0 if failures >= MAX_PIN_FAILURES else failures,
                        locked_until=now + PIN_LOCK if failures >= MAX_PIN_FAILURES else None,
                    ))
                    # Saved before refusing, so repeated wrong numbers add up and lock.
                    refused = AccessError(
                        401, "이미 있는 별명이에요. 처음 정한 숫자 4자리를 확인해 주세요.")
                else:
                    connection.execute(update(farmers).where(farmers.c.id == row["id"]).values(
                        failed_count=0, locked_until=None))
                    farmer_id, created, shown = row["id"], False, row["nickname"]
        if refused is not None:
            raise refused
        return self.issue_session("visitor", now, visitor_id=farmer_id, nickname=shown) | {
            "created": created}

    def issue_session(self, role, now, visitor_id=None, nickname=None):
        token = token_urlsafe(32)
        expires = now + timedelta(minutes=self.settings.demo_session_minutes)
        with self.engine.begin() as connection:
            connection.execute(delete(sessions).where(sessions.c.expires_at <= now))
            connection.execute(insert(sessions).values(
                token_hash=token_hash(token), role=role,
                credential_version=self.versions[role], expires_at=expires,
                visitor_id=visitor_id, nickname=nickname,
            ))
        return {
            "access_token": token, "role": role, "expires_at": expires.isoformat(),
            "nickname": nickname,
        }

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
        role, visitor = session["role"], session["visitor_id"]
        farm_id = farm_in_path(path)
        if farm_id is not None and role != "admin":
            self.check_farm(farm_id, role, visitor, method)
        if method in {"GET", "HEAD"}:
            return session
        if role == "reviewer" or (role == "visitor" and farm_id is None and path != "/farms"):
            raise AccessError(
                403, "읽기 전용이에요. 변경은 관리자나 ‘내 밭’에서만 할 수 있어요."
            )
        limits = [("mutation_minute", 60, 120)]
        if role == "visitor":
            limits += [(f"vmut:{visitor}", 60, 30)]
            if path == "/farms" and method == "POST":
                self.check_farm_quota(visitor)
            if path.endswith("/photos") or "/photos?" in path:
                limits += [(f"vph:{visitor}", 86400, self.settings.demo_visitor_photo_daily_limit)]
        if path.endswith("/location/address-search"):
            limits += [("geocode_minute", 60, 10),
                       ("geocode_day", 86400, self.settings.demo_geocode_daily_limit)]
        elif path.endswith("/fertilizer/parcel-search"):
            limits += [("geocode_minute", 60, 10),
                       ("geocode_day", 86400, self.settings.demo_geocode_daily_limit)]
        elif path.endswith("/fertilizer/soil-test"):
            # Official soil service calls: per farm owner and overall (docs/soil-fertilizer.md).
            limits += [("soil_minute", 60, 5),
                       ("soil_day", 86400, self.settings.demo_soil_daily_limit)]
            if role == "visitor":
                limits += [(f"vsoil:{visitor}", 86400, 5)]
        elif path.endswith("/checklists/refresh") or path.endswith("/alerts/pattern-check"):
            limits += [("forecast_minute", 60, 5),
                       ("forecast_day", 86400, self.settings.demo_forecast_daily_limit)]
        elif (path.endswith("/assistant/preview") or path.endswith("/ask")
              or path.endswith("/symptoms/suggest")):
            limits += [("ai_minute", 60, self.settings.demo_ai_minute_limit),
                       ("ai_day", 86400, self.settings.demo_ai_daily_limit)]
            if role == "visitor":
                limits += [(f"vai:{visitor}", 86400, self.settings.demo_visitor_ai_daily_limit)]
        take_limits(self.engine, limits, now)
        return session

    def check_farm(self, farm_id, role, visitor, method):
        with self.engine.connect() as connection:
            row = connection.execute(
                select(Farm.id, visitor_farms.c.visitor_id)
                .outerjoin(visitor_farms, visitor_farms.c.farm_id == Farm.id)
                .where(Farm.id == farm_id)
            ).first()
        if row is None:
            return  # the route answers 404 for a missing farm
        owner = row.visitor_id
        # Other visitors' farms are hidden, not merely locked.
        if owner is not None and (role != "visitor" or owner != visitor):
            raise AccessError(404, "밭을 찾을 수 없습니다.")
        if owner is None and farm_id != FIXED_DEMO_FARM_ID:
            with self.engine.connect() as connection:
                if fixed_demo_present(connection):
                    raise AccessError(404, "밭을 찾을 수 없습니다.")
        if owner is None and role == "visitor" and method not in {"GET", "HEAD"}:
            raise AccessError(
                403, "공용 데모 밭은 읽기 전용이에요. ‘내 밭’을 만들어 기록해 보세요."
            )

    def check_farm_quota(self, visitor):
        with self.engine.connect() as connection:
            owned = connection.scalar(
                select(func.count()).select_from(visitor_farms)
                .where(visitor_farms.c.visitor_id == visitor)
            )
        if owned >= self.settings.demo_visitor_farm_limit:
            raise AccessError(
                429, f"내 밭은 {self.settings.demo_visitor_farm_limit}개까지 만들 수 있어요."
            )


FARM_PATH = re.compile(r"^/farms/([0-9a-fA-F-]{36})(?:/|$)")


def farm_in_path(path):
    match = FARM_PATH.match(path)
    return match.group(1).lower() if match else None


class DemoAccessMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, service):
        super().__init__(app)
        self.service = service

    async def dispatch(self, request, call_next):
        path = request.url.path
        public = path in {
            "/health", "/auth/session", "/auth/login", "/auth/logout",
            "/auth/review", "/auth/visit",
            "/jobs/weather-pattern",  # checks its own X-Job-Token (PATTERN_JOB_TOKEN)
        }
        if self.service.settings.demo_auth_enabled and not public and request.method != "OPTIONS":
            try:
                request.state.demo_session = await run_in_threadpool(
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
        "visitor_enabled": access.settings.demo_visitor_enabled,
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


class VisitInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    # Free-form display name (2026-11-23 user decision); only control characters are refused.
    # It is shown as text and never sent to the model.
    nickname: str = Field(min_length=1, max_length=24, pattern=r"^[^\x00-\x1f\x7f]+$")
    pin: str = Field(pattern=r"^[0-9]{4}$")


@router.post("/visit")
def visit(body: VisitInput, request: Request):
    """Enter with a nickname and a 4-digit number; the same pair brings back the same farms."""
    access = request.app.state.demo_access
    if not access.settings.demo_auth_enabled:
        raise HTTPException(409, "로컬 개발 모드에서는 체험 로그인이 필요하지 않아요.")
    try:
        return access.visit(body.nickname, body.pin, utc_now())
    except AccessError as error:
        return error_response(error)
    except SQLAlchemyError:
        raise HTTPException(503, "인증 DB를 준비 중이에요. 관리자에게 문의해 주세요.") from None

