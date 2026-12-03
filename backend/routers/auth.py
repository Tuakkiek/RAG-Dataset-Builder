"""Authentication endpoints using HttpOnly Cookie sessions per docs/api_contract.md."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from ..config import COOKIE_SECURE, SESSION_COOKIE_NAME, SESSION_TTL_HOURS
from ..database import (
    create_session,
    get_conn,
    get_user_by_session,
    hash_password,
    utc_now_iso,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    user_name: str = Field(..., min_length=1, max_length=100)
    full_name: str = Field(..., min_length=1, max_length=200)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    user_name: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


def api_error(status_code: int, code: str, message: str, request: Request, details: dict | None = None) -> HTTPException:
    body: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
            "request_id": getattr(request.state, "request_id", "req_unknown"),
        }
    }
    if details:
        body["error"]["details"] = details
    return HTTPException(status_code=status_code, detail=body)


def require_current_user(
    request: Request,
    rag_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> dict[str, Any]:
    with get_conn() as conn:
        user = get_user_by_session(conn, rag_session)
    if not user:
        raise api_error(status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED", "Yêu cầu xác thực.", request)
    return user


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request) -> dict[str, Any]:
    uname = payload.user_name.strip()
    fname = payload.full_name.strip()
    if not uname or not fname:
        raise api_error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "VALIDATION_ERROR",
            "Dữ liệu request không vượt qua kiểm tra hợp lệ.",
            request,
        )

    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM users WHERE user_name = ?", (uname,)).fetchone()
        if existing:
            raise api_error(
                status.HTTP_409_CONFLICT,
                "USERNAME_ALREADY_EXISTS",
                "Tên người dùng đã tồn tại.",
                request,
            )
        cur = conn.execute(
            "INSERT INTO users (user_name, full_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (uname, fname, hash_password(payload.password), "USER", utc_now_iso()),
        )
        user_id = cur.lastrowid
        return {
            "message": "Đăng ký tài khoản thành công",
            "user": {
                "id": user_id,
                "user_name": uname,
                "full_name": fname,
                "role": "USER",
            },
        }


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, user_name, full_name, password_hash, role FROM users WHERE user_name = ?",
            (payload.user_name.strip(),),
        ).fetchone()
        if not row or not verify_password(payload.password, row["password_hash"]):
            raise api_error(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_CREDENTIALS",
                "Tên người dùng hoặc mật khẩu không đúng.",
                request,
            )
        token = create_session(conn, row["id"])

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=SESSION_TTL_HOURS * 3600,
    )
    return {
        "message": "Đăng nhập thành công",
        "user": {
            "id": row["id"],
            "user_name": row["user_name"],
            "full_name": row["full_name"],
            "role": row["role"],
        },
    }


@router.get("/me")
def me(current_user: dict[str, Any] = Depends(require_current_user)) -> dict[str, Any]:
    return current_user


@router.post("/logout")
def logout(
    response: Response,
    rag_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> dict[str, str]:
    if rag_session:
        with get_conn() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (rag_session,))
    response.delete_cookie(key=SESSION_COOKIE_NAME)
    return {"message": "Đăng xuất thành công"}


@router.patch("/password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, str]:
    if payload.new_password == payload.current_password:
        raise api_error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "VALIDATION_ERROR",
            "Dữ liệu request không vượt qua kiểm tra hợp lệ.",
            request,
            details={"new_password": "Mật khẩu mới phải khác mật khẩu hiện tại."},
        )

    with get_conn() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (current_user["id"],)).fetchone()
        if not row or not verify_password(payload.current_password, row["password_hash"]):
            raise api_error(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_CURRENT_PASSWORD",
                "Mật khẩu hiện tại không đúng.",
                request,
            )
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(payload.new_password), current_user["id"]),
        )
    return {"message": "Đổi mật khẩu thành công"}
