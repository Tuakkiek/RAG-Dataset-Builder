"""Conversations, Messages, Chat, and Multimodal Chat endpoints per docs/api_contract.md."""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from pydantic import BaseModel, Field

from ..config import UPLOAD_DIR
from ..database import get_conn, utc_now_iso
from ..multimodal import analyze_image_with_vision, build_multimodal_retrieval_query
from ..rag_engine import rag_engine
from .auth import api_error, require_current_user

router = APIRouter(tags=["conversations-chat"])

ALLOWED_IMAGE_SIGNATURES = {
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/webp": [b"RIFF"],
}
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationUpdateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class ChatRequest(BaseModel):
    conversation_id: int | None = None
    message: str = Field(..., min_length=1, max_length=4000)


def _assert_conv_owner(conn: Any, conversation_id: int, user_id: int, request: Request) -> Any:
    row = conn.execute(
        "SELECT id, user_id, title, created_at, updated_at FROM conversations WHERE id = ? AND user_id = ?",
        (conversation_id, user_id),
    ).fetchone()
    if not row:
        raise api_error(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Không tìm thấy đoạn chat.", request)
    return row


def _detect_image_mime(raw_bytes: bytes) -> str | None:
    for mime, sigs in ALLOWED_IMAGE_SIGNATURES.items():
        for sig in sigs:
            if raw_bytes.startswith(sig):
                if mime == "image/webp" and raw_bytes[8:12] != b"WEBP":
                    continue
                return mime
    return None


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateRequest,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    now = utc_now_iso()
    title = (payload.title or "Đoạn chat mới").strip() or "Đoạn chat mới"
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO conversations (user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (current_user["id"], title, now, now),
        )
        cid = cur.lastrowid
    return {"id": cid, "title": title, "created_at": now, "updated_at": now}


@router.get("/conversations")
def list_conversations(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    offset = (page - 1) * limit
    with get_conn() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM conversations WHERE user_id = ?",
            (current_user["id"],),
        ).fetchone()[0]
        rows = conn.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (current_user["id"], limit, offset),
        ).fetchall()
    return {
        "items": [dict(r) for r in rows],
        "page": page,
        "limit": limit,
        "total": total,
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: int,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    with get_conn() as conn:
        row = _assert_conv_owner(conn, conversation_id, current_user["id"], request)
    return {
        "id": row["id"],
        "title": row["title"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@router.patch("/conversations/{conversation_id}")
def update_conversation(
    conversation_id: int,
    payload: ConversationUpdateRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    now = utc_now_iso()
    new_title = payload.title.strip()
    with get_conn() as conn:
        row = _assert_conv_owner(conn, conversation_id, current_user["id"], request)
        conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (new_title, now, conversation_id),
        )
        return {
            "id": row["id"],
            "title": new_title,
            "created_at": row["created_at"],
            "updated_at": now,
        }


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: int,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> Response:
    with get_conn() as conn:
        _assert_conv_owner(conn, conversation_id, current_user["id"], request)
        # Clean up uploaded local attachments before cascading delete
        att_rows = conn.execute(
            """
            SELECT ma.public_id
            FROM message_attachments ma
            JOIN messages m ON m.id = ma.message_id
            WHERE m.conversation_id = ?
            """,
            (conversation_id,),
        ).fetchall()
        for att in att_rows:
            p = UPLOAD_DIR / att["public_id"]
            if p.exists() and p.is_file():
                p.unlink(missing_ok=True)
        conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/conversations/{conversation_id}/messages")
def get_messages(
    conversation_id: int,
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    with get_conn() as conn:
        _assert_conv_owner(conn, conversation_id, current_user["id"], request)
        if before_id is not None:
            rows = conn.execute(
                """
                SELECT id, role, content, sources_json, created_at
                FROM messages
                WHERE conversation_id = ? AND id < ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (conversation_id, before_id, limit + 1),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, role, content, sources_json, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (conversation_id, limit + 1),
            ).fetchall()

        has_more = len(rows) > limit
        selected = list(reversed(rows[:limit]))
        items = []
        for r in selected:
            atts = conn.execute(
                "SELECT id, original_filename, mime_type, secure_url FROM message_attachments WHERE message_id = ?",
                (r["id"],),
            ).fetchall()
            msg_obj: dict[str, Any] = {
                "id": r["id"],
                "role": r["role"],
                "content": r["content"],
                "created_at": r["created_at"],
            }
            if r["role"] == "assistant":
                msg_obj["sources"] = json.loads(r["sources_json"] or "[]")
            if atts:
                msg_obj["attachments"] = [
                    {
                        "id": a["id"],
                        "type": "image",
                        "original_filename": a["original_filename"],
                        "mime_type": a["mime_type"],
                        "url": a["secure_url"],
                    }
                    for a in atts
                ]
            items.append(msg_obj)
    return {"items": items, "has_more": has_more}


@router.post("/chat")
async def chat_authenticated(
    payload: ChatRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    if not rag_engine.ready:
        raise api_error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "RAG_SERVICE_UNAVAILABLE",
            "Dịch vụ RAG hiện không khả dụng.",
            request,
        )

    now = utc_now_iso()
    conv_id = payload.conversation_id
    with get_conn() as conn:
        if conv_id is None:
            auto_title = payload.message.strip()[:80]
            cur = conn.execute(
                "INSERT INTO conversations (user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (current_user["id"], auto_title, now, now),
            )
            conv_id = cur.lastrowid
        else:
            _assert_conv_owner(conn, conv_id, current_user["id"], request)

    conv_reply = rag_engine.detect_conversational_reply(payload.message)
    if conv_reply:
        answer = conv_reply
        sources = []
    else:
        retrieval = rag_engine.retrieve(payload.message, top_k=5, use_parent_context=True)
        answer = await rag_engine.synthesize_answer(payload.message, retrieval["results"])
        sources = [
            {
                "document_name": item["documentTitle"],
                "page": item["pageNumber"],
                "content": item["content"],
            }
            for item in retrieval["results"]
        ]

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, 'user', ?, ?)",
            (conv_id, payload.message, now),
        )
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, sources_json, created_at) VALUES (?, 'assistant', ?, ?, ?)",
            (conv_id, answer, json.dumps(sources, ensure_ascii=False), utc_now_iso()),
        )
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (utc_now_iso(), conv_id))

    return {
        "request_id": getattr(request.state, "request_id", "req_chat"),
        "conversation_id": conv_id,
        "answer": answer,
        "sources": sources,
    }


@router.post("/chat/multimodal")
async def chat_multimodal(
    request: Request,
    message: str = Form(..., min_length=1, max_length=4000),
    conversation_id: int | None = Form(default=None),
    image: UploadFile = File(...),
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    raw_bytes = await image.read()
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise api_error(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "IMAGE_TOO_LARGE",
            "Kích thước ảnh vượt quá giới hạn 10 MB.",
            request,
        )

    detected_mime = _detect_image_mime(raw_bytes)
    if not detected_mime:
        raise api_error(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "UNSUPPORTED_MEDIA_TYPE",
            "Chỉ hỗ trợ ảnh JPEG, PNG và WebP.",
            request,
        )

    now = utc_now_iso()
    with get_conn() as conn:
        if conversation_id is None:
            cur = conn.execute(
                "INSERT INTO conversations (user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (current_user["id"], message.strip()[:80], now, now),
            )
            conversation_id = cur.lastrowid
        else:
            _assert_conv_owner(conn, conversation_id, current_user["id"], request)

        msg_cur = conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, 'user', ?, ?)",
            (conversation_id, message, now),
        )
        user_msg_id = msg_cur.lastrowid

        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[detected_mime]
        uid = secrets.token_hex(8)
        rel_key = f"conversations/{conversation_id}/messages/{user_msg_id}/{uid}{ext}"
        save_path = UPLOAD_DIR / rel_key
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_bytes(raw_bytes)
        secure_url = f"/api/v1/uploads/{rel_key}"

        att_cur = conn.execute(
            """
            INSERT INTO message_attachments
            (message_id, storage_provider, public_id, secure_url, original_filename, mime_type, file_size, created_at)
            VALUES (?, 'local', ?, ?, ?, ?, ?, ?)
            """,
            (
                user_msg_id,
                rel_key,
                secure_url,
                Path(image.filename or "upload" + ext).name,
                detected_mime,
                len(raw_bytes),
                now,
            ),
        )
        att_id = att_cur.lastrowid

    analyzed = await analyze_image_with_vision(raw_bytes, Path(image.filename or "upload" + ext).name, message)
    retrieval_query = build_multimodal_retrieval_query(message, [], [analyzed])
    retrieval = rag_engine.retrieve(retrieval_query, top_k=5, use_parent_context=True)
    answer = await rag_engine.synthesize_answer(
        message,
        retrieval["results"],
        extra_context=analyzed.get("visionSummary", ""),
        inline_images=[{"mimeType": analyzed["mimeType"], "base64Data": analyzed["base64Data"]}],
    )
    sources = [
        {
            "document_name": item["documentTitle"],
            "page": item["pageNumber"],
            "content": item["content"],
        }
        for item in retrieval["results"]
    ]

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, sources_json, created_at) VALUES (?, 'assistant', ?, ?, ?)",
            (conversation_id, answer, json.dumps(sources, ensure_ascii=False), utc_now_iso()),
        )
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (utc_now_iso(), conversation_id))

    return {
        "request_id": getattr(request.state, "request_id", "req_mm"),
        "conversation_id": conversation_id,
        "message_id": user_msg_id,
        "answer": answer,
        "sources": sources,
        "attachments": [
            {
                "id": att_id,
                "type": "image",
                "original_filename": Path(image.filename or "upload" + ext).name,
                "mime_type": detected_mime,
                "url": secure_url,
            }
        ],
    }
