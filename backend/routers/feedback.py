"""Message feedback belongs to the authenticated conversation owner."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, update

from .. import database as db, history, research
from .auth import api_error, require_current_user

router=APIRouter(tags=["feedback-usage"])


class FeedbackRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    reaction: Literal["like","dislike"] | None = None
    comment: str = Field(default="",max_length=2000)


def owner(conn,message_id,user,request,lock=False):
    row=conn.execute(select(db.messages).where(db.messages.c.id==message_id)).mappings().first()
    if row is None:raise api_error(404,"RESOURCE_NOT_FOUND","Không tìm thấy tin nhắn.",request)
    history.owned(conn,row["conversation_id"],user["id"],request,lock=lock)
    if row["role"]!="assistant" or json.loads(row["metadata_json"]).get("retrievalMeta",{}).get("status")!="complete":
        raise api_error(422,"FEEDBACK_NOT_AVAILABLE","Chỉ đánh giá câu trả lời đã hoàn thành.",request)
    return row


def serialize(row):
    return dict(reaction=row["reaction"],comment=row["comment"],updated_at=db.iso(row["updated_at"])) if row else None


@router.get("/messages/{message_id}/feedback")
def get_feedback(message_id:int,request:Request,user=Depends(require_current_user)):
    with db.get_conn() as conn:
        owner(conn,message_id,user,request)
        return serialize(conn.execute(select(db.feedback).where(db.feedback.c.assistant_message_id==message_id)).mappings().first())


@router.put("/messages/{message_id}/feedback")
def put_feedback(message_id:int,payload:FeedbackRequest,request:Request,user=Depends(require_current_user)):
    with db.get_conn() as conn:
        owner(conn,message_id,user,request,lock=True)
        existing=conn.execute(select(db.feedback).where(db.feedback.c.assistant_message_id==message_id).with_for_update()).mappings().first()
        values=dict(reaction=payload.reaction,comment=payload.comment.strip(),updated_at=db.utc_now())
        if existing:conn.execute(update(db.feedback).where(db.feedback.c.assistant_message_id==message_id).values(**values))
        else:conn.execute(insert(db.feedback).values(assistant_message_id=message_id,user_id=user["id"],created_at=db.utc_now(),**values))
        return serialize(conn.execute(select(db.feedback).where(db.feedback.c.assistant_message_id==message_id)).mappings().one())


@router.delete("/messages/{message_id}/feedback",status_code=204)
def delete_feedback(message_id:int,request:Request,user=Depends(require_current_user)):
    with db.get_conn() as conn:
        owner(conn,message_id,user,request,lock=True)
        conn.execute(delete(db.feedback).where(db.feedback.c.assistant_message_id==message_id,db.feedback.c.user_id==user["id"]))
    return Response(status_code=204)


@router.get("/usage")
def usage(user=Depends(require_current_user)):
    return research.overview(user["id"])
