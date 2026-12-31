"""Owner-scoped application history, independent of retrieval and provider storage."""
import json
from sqlalchemy import insert, select, update

from .database import conversations, get_conn, iso, messages, utc_now
from .routers.auth import api_error


def owned(conn, conversation_id, user_id, request=None, lock=False):
    query = select(conversations).where(conversations.c.id == conversation_id, conversations.c.user_id == user_id)
    if lock:
        query = query.with_for_update()
    row = conn.execute(query).mappings().first()
    if not row:
        raise api_error(404, "RESOURCE_NOT_FOUND", "Không tìm thấy hội thoại.", request)
    return row


def create(conn, user_id, title="Chat mới"):
    now = utc_now()
    cid = conn.execute(insert(conversations).values(user_id=user_id, title=title,
                      created_at=now, updated_at=now)).inserted_primary_key[0]
    return owned(conn, cid, user_id)


def serialize_conversation(row):
    return dict(id=row["id"], title=row["title"], created_at=iso(row["created_at"]),
                updated_at=iso(row["updated_at"]), knowledgeScope=row["knowledge_scope"],
                tutorStyle=row["tutor_style"], isPinned=row["is_pinned"])


def serialize_message(row):
    return dict(id=row["id"], role=row["role"], content=row["content"], created_at=iso(row["created_at"]),
                sources=json.loads(row["sources_json"]), **json.loads(row["metadata_json"]),
                feedback=dict(reaction=row["feedback_reaction"],comment=row["feedback_comment"],updated_at=iso(row["feedback_updated"]))
                    if row.get("feedback_updated") else None)


def prepare(user_id, conversation_id, prompt, request):
    with get_conn() as conn:
        conv = owned(conn, conversation_id, user_id, request) if conversation_id else create(conn, user_id, prompt[:80])
        rows = conn.execute(select(messages).where(messages.c.conversation_id == conv["id"])
                            .order_by(messages.c.id.desc()).limit(20)).mappings().all()
        return conv["id"], [{"sender":r["role"], "content":r["content"]} for r in reversed(rows)]


def save_exchange(user_id, conversation_id, prompt, answer, result, scope, persona, request, on_saved=None):
    """Store the pair and citation metadata atomically before SSE done."""
    with get_conn() as conn:
        conv = owned(conn, conversation_id, user_id, request, lock=True)
        now = utc_now()
        user_id_message = conn.execute(insert(messages).values(conversation_id=conversation_id,
            role="user", content=prompt, sources_json="[]", metadata_json="{}", created_at=now)).inserted_primary_key[0]
        meta = {k:result[k] for k in ("relatedImages", "suggestedFollowUps", "retrievalMeta") if k in result}
        assistant_id = conn.execute(insert(messages).values(conversation_id=conversation_id,
            role="assistant", content=answer, sources_json=json.dumps(result["citations"], ensure_ascii=False),
            metadata_json=json.dumps(meta, ensure_ascii=False), created_at=now)).inserted_primary_key[0]
        values = dict(updated_at=now, knowledge_scope=scope, tutor_style=persona)
        if conv["title"] in {"Chat mới", "Đoạn chat mới"}:
            values["title"] = prompt[:80]
        conn.execute(update(conversations).where(conversations.c.id == conversation_id).values(**values))
        if on_saved:
            on_saved(conn,{"userMessageId":user_id_message,"assistantMessageId":assistant_id})
    return {"userMessageId":user_id_message, "assistantMessageId":assistant_id}
