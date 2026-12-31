"""MSSV/password authentication with server-side, hashed bearer sessions."""
from contextlib import contextmanager
import hashlib
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import IntegrityError

from .. import config
from ..database import get_conn, sessions, users, utc_now
from ..security import (auth_limiter, create_session, hash_password, needs_rehash,
                        normalize_username, token_hash, user_by_session, verify_password)

router = APIRouter(prefix="/auth", tags=["auth"])
registration_lock = Lock()
dummy_password_hash = hash_password("dummy-credential-for-timing")


def api_error(code_status, code, message, request=None):
    return HTTPException(code_status, {"error": {"code": code, "message": message,
        "request_id": getattr(getattr(request, "state", None), "request_id", "req_unknown")}})


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("user_name")
    @classmethod
    def username(cls, value):
        return normalize_username(value)


class RegisterRequest(LoginRequest):
    password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


def require_current_user(request: Request, authorization: Annotated[str | None, Header()] = None):
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 128:
        raise api_error(401, "UNAUTHORIZED", "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", request)
    with get_conn() as conn:
        user = user_by_session(conn, token)
    if not user:
        raise api_error(401, "UNAUTHORIZED", "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", request)
    request.state.session_token_hash = token_hash(token)
    return dict(user)


def require_technician(request: Request, user=Depends(require_current_user)):
    if user["role"] not in {"ADMIN", "TECH"}:
        raise api_error(403, "FORBIDDEN", "Tài khoản sinh viên không có quyền truy cập chức năng kỹ thuật.", request)
    return user


def rate_limit(request, action, username):
    peer = request.client.host if request.client else "unknown"
    if not auth_limiter.allow(action, peer, username):
        raise api_error(429, "AUTH_RATE_LIMIT", "Bạn đã thử quá nhiều lần. Vui lòng thử lại sau vài phút.", request)


@contextmanager
def serialized_registration(conn):
    """Serialize count+insert across MySQL connections without another app table."""
    with registration_lock:
        name = "rag-register-" + hashlib.sha256(str(conn.engine.url.database).encode()).hexdigest()[:32]
        mysql = conn.dialect.name == "mysql"
        if mysql and conn.execute(text("SELECT GET_LOCK(:name, 10)"), {"name": name}).scalar() != 1:
            raise api_error(503, "REGISTRATION_BUSY", "Đăng ký đang bận. Vui lòng thử lại.")
        try:
            yield
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if mysql:
                conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": name})


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, request: Request):
    rate_limit(request, "register", payload.user_name)
    if not config.REGISTRATION_OPEN:
        raise api_error(403, "REGISTRATION_CLOSED", "Đăng ký hiện đã đóng.", request)
    if config.REGISTRATION_ALLOWLIST_PATH:
        from pathlib import Path
        allowed = {line.strip().upper() for line in Path(config.REGISTRATION_ALLOWLIST_PATH).read_text(encoding="utf-8").splitlines()}
        if payload.user_name not in allowed:
            raise api_error(403, "REGISTRATION_CLOSED", "MSSV chưa nằm trong danh sách tham gia thử nghiệm.", request)
    hashed = hash_password(payload.password)
    try:
        with get_conn() as conn, serialized_registration(conn):
            if conn.execute(select(users.c.id).where(users.c.user_name == payload.user_name)).first():
                raise api_error(409, "USERNAME_ALREADY_EXISTS", "MSSV đã được đăng ký.", request)
            if conn.execute(select(func.count()).select_from(users)).scalar_one() >= config.MAX_USERS:
                raise api_error(403, "REGISTRATION_FULL", "Đã đủ số tài khoản tham gia thử nghiệm.", request)
            uid = conn.execute(insert(users).values(user_name=payload.user_name, password_hash=hashed,
                                role="USER", is_active=True, created_at=utc_now())).inserted_primary_key[0]
    except IntegrityError:
        raise api_error(409, "USERNAME_ALREADY_EXISTS", "MSSV đã được đăng ký.", request) from None
    return {"message":"Đăng ký thành công. Vui lòng đăng nhập.",
            "user":{"id":uid, "user_name":payload.user_name, "role":"USER"}}


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response):
    rate_limit(request, "login", payload.user_name)
    with get_conn() as conn:
        row = conn.execute(select(users).where(users.c.user_name == payload.user_name).with_for_update()).mappings().first()
        valid = verify_password(payload.password, row["password_hash"] if row else dummy_password_hash)
        if not row or not row["is_active"] or not valid:
            raise api_error(401, "INVALID_CREDENTIALS", "MSSV hoặc mật khẩu không đúng.", request)
        if needs_rehash(row["password_hash"]):
            conn.execute(update(users).where(users.c.id == row["id"]).values(password_hash=hash_password(payload.password)))
        conn.execute(delete(sessions).where(sessions.c.user_id == row["id"], sessions.c.expires_at <= utc_now()))
        token = create_session(conn, row["id"])
        user = {key:row[key] for key in ("id", "user_name", "role")}
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(config.SESSION_COOKIE_NAME)
    return {"access_token":token, "token_type":"Bearer", "expires_in":config.SESSION_TTL_HOURS*3600, "user":user}


@router.get("/me")
def me(response: Response, user=Depends(require_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return user


@router.post("/logout")
def logout(request: Request, response: Response, user=Depends(require_current_user)):
    with get_conn() as conn:
        conn.execute(delete(sessions).where(sessions.c.token_hash == request.state.session_token_hash))
    response.delete_cookie(config.SESSION_COOKIE_NAME)
    return {"message":"Đã đăng xuất."}


@router.patch("/password")
def change_password(payload: ChangePasswordRequest, request: Request, user=Depends(require_current_user)):
    rate_limit(request, "password", user["user_name"])
    if payload.new_password == payload.current_password:
        raise api_error(422, "VALIDATION_ERROR", "Mật khẩu mới phải khác mật khẩu hiện tại.", request)
    with get_conn() as conn:
        row = conn.execute(select(users).where(users.c.id == user["id"]).with_for_update()).mappings().one()
        if not conn.execute(select(sessions.c.token_hash).where(sessions.c.token_hash == request.state.session_token_hash)).first():
            raise api_error(401, "UNAUTHORIZED", "Phiên đăng nhập đã hết hạn.", request)
        if not verify_password(payload.current_password, row["password_hash"]):
            raise api_error(401, "INVALID_CURRENT_PASSWORD", "Mật khẩu hiện tại không đúng.", request)
        conn.execute(update(users).where(users.c.id == user["id"]).values(password_hash=hash_password(payload.new_password)))
        conn.execute(delete(sessions).where(sessions.c.user_id == user["id"]))
    return {"message":"Đã đổi mật khẩu. Vui lòng đăng nhập lại."}
