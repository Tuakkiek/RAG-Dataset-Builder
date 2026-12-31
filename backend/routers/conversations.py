"""Existing owner-scoped conversation routes on the shared application database."""
from typing import Literal
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, update

from .. import chat_service, history
from ..database import conversations, get_conn, messages, utc_now
from ..database import feedback
from .auth import api_error, require_current_user

router = APIRouter(tags=["conversations-chat"])


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="Chat mới", min_length=1, max_length=200)


class ConversationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    knowledgeScope: Literal["ALL", "VI_TEXTBOOKS", "INTL_UNIVERSITIES", "PAPERS"] | None = None
    tutorStyle: Literal["academic", "socratic"] | None = None
    isPinned: bool | None = None


class ChatRequest(BaseModel):
    conversation_id: int | None = Field(default=None, gt=0)
    message: str = Field(min_length=1, max_length=4000)


@router.post("/conversations", status_code=201)
def create_conversation(payload: ConversationCreateRequest, user=Depends(require_current_user)):
    with get_conn() as conn:
        return history.serialize_conversation(history.create(conn, user["id"], payload.title.strip() or "Chat mới"))


@router.get("/conversations")
def list_conversations(page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100),
                       user=Depends(require_current_user)):
    with get_conn() as conn:
        condition = conversations.c.user_id == user["id"]
        total = conn.execute(select(func.count()).select_from(conversations).where(condition)).scalar_one()
        rows = conn.execute(select(conversations).where(condition)
            .order_by(conversations.c.updated_at.desc(), conversations.c.id.desc())
            .offset((page-1)*limit).limit(limit)).mappings().all()
    return dict(items=[history.serialize_conversation(r) for r in rows], page=page, limit=limit, total=total)


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int, request: Request, user=Depends(require_current_user)):
    with get_conn() as conn:
        return history.serialize_conversation(history.owned(conn, conversation_id, user["id"], request))


@router.patch("/conversations/{conversation_id}")
def update_conversation(conversation_id: int, payload: ConversationUpdateRequest, request: Request,
                        user=Depends(require_current_user)):
    names = {"knowledgeScope":"knowledge_scope", "tutorStyle":"tutor_style", "isPinned":"is_pinned"}
    values = {names.get(k,k):v for k,v in payload.model_dump(exclude_none=True).items()}
    if "title" in values:
        values["title"] = values["title"].strip()
        if not values["title"]:
            raise api_error(422, "VALIDATION_ERROR", "Tên hội thoại không được để trống.", request)
    with get_conn() as conn:
        history.owned(conn, conversation_id, user["id"], request, lock=True)
        conn.execute(update(conversations).where(conversations.c.id == conversation_id).values(**values, updated_at=utc_now()))
        return history.serialize_conversation(history.owned(conn, conversation_id, user["id"], request))


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: int, request: Request, user=Depends(require_current_user)):
    with get_conn() as conn:
        history.owned(conn, conversation_id, user["id"], request, lock=True)
        conn.execute(delete(conversations).where(conversations.c.id == conversation_id))
    return Response(status_code=204)


@router.get("/conversations/{conversation_id}/messages")
def get_messages(conversation_id: int, request: Request, limit: int = Query(default=50, ge=1, le=100),
                 before_id: int | None = Query(default=None, ge=1), user=Depends(require_current_user)):
    with get_conn() as conn:
        history.owned(conn, conversation_id, user["id"], request)
        query = select(messages,feedback.c.reaction.label("feedback_reaction"),feedback.c.comment.label("feedback_comment"),
                       feedback.c.updated_at.label("feedback_updated")).select_from(messages.outerjoin(feedback,
                           messages.c.id==feedback.c.assistant_message_id)).where(messages.c.conversation_id == conversation_id)
        if before_id is not None:
            query = query.where(messages.c.id < before_id)
        rows = conn.execute(query.order_by(messages.c.id.desc()).limit(limit+1)).mappings().all()
    return dict(items=[history.serialize_message(r) for r in reversed(rows[:limit])], has_more=len(rows)>limit)


@router.post("/chat")
async def chat_authenticated(payload: ChatRequest, request: Request, user=Depends(require_current_user)):
    from .rag_portal import PortalChatRequest
    result = await chat_service.complete(PortalChatRequest(message=payload.message,
        conversationId=payload.conversation_id), user, request)
    legacy_sources = [dict(document_name=c["documentTitle"], page=c["pageNumber"], content=c["snippet"])
                      for c in result["citations"]]
    return dict(result, request_id=result["requestId"], conversation_id=result["conversationId"], sources=legacy_sources)


@router.post("/chat/multimodal", dependencies=[Depends(require_current_user)])
async def chat_multimodal(request: Request):
    # Existing portal extraction/vision code is retained, but upload storage is
    # deferred until its private-storage phase. No unowned files are written.
    raise api_error(503, "UPLOAD_DISABLED", "Tải tệp chưa được bật trong giai đoạn thử nghiệm này.", request)
