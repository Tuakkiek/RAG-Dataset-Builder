"""Persistent admission, reservations and research metadata; no secrets or prompt copies."""
from contextlib import nullcontext
from datetime import timedelta
from decimal import Decimal
import json
import threading

from sqlalchemy import delete, func, insert, select, update

from . import config, database as db, pilot_window
from .embedding_provider import RetrievalError

_sqlite_lock = threading.RLock()


def guard():
    return _sqlite_lock if db.get_engine().dialect.name == "sqlite" else nullcontext()


def money(value):
    result = Decimal(str(value))
    if not result.is_finite() or result < 0:
        raise RetrievalError("USAGE_CONFIG_INVALID", "Cấu hình ngân sách không hợp lệ.")
    return result.quantize(Decimal("0.00000001"))


def daily(conn, namespace, day, subject):
    table = db.usage_daily
    values = dict(namespace=namespace, usage_day=day, subject=subject, request_count=0,
                  accounted_usd=Decimal(0), updated_at=db.utc_now())
    if conn.dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert as upsert
        statement=upsert(table).values(**values)
        conn.execute(statement.on_duplicate_key_update(subject=statement.inserted.subject))
    else:
        from sqlalchemy.dialects.sqlite import insert as upsert
        conn.execute(upsert(table).values(**values).on_conflict_do_nothing())
    return conn.execute(select(table).where(table.c.namespace==namespace, table.c.usage_day==day,
        table.c.subject==subject).with_for_update()).mappings().one()


def identity(runtime):
    bundle = runtime.service.bundle if runtime.service else None
    manifest = bundle.manifest if bundle else {}
    cfg = manifest.get("retrieval", {})
    embedding = runtime.provider.name if runtime.provider else "mock"
    return dict(dataset_version=manifest.get("dataset_version", "fixture"), embedding_provider=embedding,
        embedding_model=getattr(runtime.provider,"model",None) or cfg.get("embedding_model","mock"),
        embedding_dimension=cfg.get("dimension"),faiss_artifact_version=manifest.get("dataset_version"),
        faiss_sha256=manifest.get("files",{}).get("text.index",{}).get("sha256"),
        llm_provider=runtime.llm.name,llm_model=runtime.llm.model,
        is_mock=embedding=="mock" or runtime.llm.name=="mock")


def reserve(user_id, conversation_id, request_id, serving):
    limits=[config.CHAT_USER_DAILY_LIMIT,config.CHAT_GLOBAL_DAILY_LIMIT,config.CHAT_USER_MAX_CONCURRENT,
            config.CHAT_GLOBAL_MAX_CONCURRENT,config.CHAT_RATE_LIMIT,config.CHAT_RATE_WINDOW_SECONDS]
    if any(type(v) is not int or v < 1 for v in limits) or not 1 <= config.CHAT_REQUEST_TIMEOUT_SECONDS <= 600:
        raise RetrievalError("USAGE_CONFIG_INVALID", "Cấu hình giới hạn chưa hợp lệ.")
    now=db.utc_now();pilot_window.require_open(now)
    day=pilot_window.accounting_day(now);namespace=config.CHAT_USAGE_NAMESPACE
    all_mock=serving["embedding_provider"]=="mock" and serving["llm_provider"]=="mock"
    amount=Decimal(0) if all_mock else money(config.CHAT_REQUEST_RESERVATION_USD)
    with guard(),db.get_conn() as conn:
        # Keep lock ordering consistent with atomic message/log finalization.
        found=conn.execute(select(db.conversations.c.id).where(db.conversations.c.id==conversation_id,
            db.conversations.c.user_id==user_id).with_for_update()).first()
        if not found:raise RetrievalError("RESOURCE_NOT_FOUND","Không tìm thấy hội thoại.",404)
        global_row=daily(conn,namespace,day,"global");user_row=daily(conn,namespace,day,f"user:{user_id}")
        expired=select(db.chat_leases.c.request_id).where(db.chat_leases.c.namespace==namespace,db.chat_leases.c.expires_at<=now)
        conn.execute(update(db.retrieval_logs).where(db.retrieval_logs.c.request_id.in_(expired),
            db.retrieval_logs.c.status=="active").values(status="interrupted",error_code="CHAT_LEASE_EXPIRED",updated_at=now))
        conn.execute(delete(db.chat_leases).where(db.chat_leases.c.namespace==namespace,db.chat_leases.c.expires_at<=now))
        checks=[(user_row["request_count"]>=config.CHAT_USER_DAILY_LIMIT,"USER_DAILY_LIMIT","Bạn đã dùng hết số câu hỏi được cấp cho đợt thử nghiệm."),
                (global_row["request_count"]>=config.CHAT_GLOBAL_DAILY_LIMIT,"GLOBAL_DAILY_LIMIT","Hệ thống đã dùng hết số câu hỏi được cấp cho đợt thử nghiệm.")]
        leases=select(func.count()).select_from(db.chat_leases).where(db.chat_leases.c.namespace==namespace)
        checks += [(conn.execute(leases.where(db.chat_leases.c.user_id==user_id)).scalar_one()>=config.CHAT_USER_MAX_CONCURRENT,
                    "USER_CONCURRENCY_LIMIT","Bạn đang có một câu hỏi được xử lý."),
                   (conn.execute(leases).scalar_one()>=config.CHAT_GLOBAL_MAX_CONCURRENT,
                    "GLOBAL_CONCURRENCY_LIMIT","Hệ thống đang bận. Vui lòng thử lại sau.")]
        recent=conn.execute(select(func.count()).select_from(db.retrieval_logs).where(db.retrieval_logs.c.namespace==namespace,
            db.retrieval_logs.c.user_id==user_id,db.retrieval_logs.c.created_at>=now-timedelta(seconds=config.CHAT_RATE_WINDOW_SECONDS))).scalar_one()
        checks += [(recent>=config.CHAT_RATE_LIMIT,"CHAT_RATE_LIMIT","Bạn gửi câu hỏi quá nhanh. Vui lòng chờ rồi thử lại."),
                   (global_row["accounted_usd"]+amount>money(config.CHAT_DAILY_BUDGET_USD),"CHAT_BUDGET_EXHAUSTED","Ngân sách đợt thử nghiệm đã được giữ chỗ hoặc sử dụng hết.")]
        for denied,code,message in checks:
            if denied:raise RetrievalError(code,message,429)
        for row in [global_row,user_row]:
            conn.execute(update(db.usage_daily).where(db.usage_daily.c.namespace==namespace,db.usage_daily.c.usage_day==day,
                db.usage_daily.c.subject==row["subject"]).values(request_count=row["request_count"]+1,
                    accounted_usd=row["accounted_usd"]+amount,updated_at=now))
        conn.execute(insert(db.retrieval_logs).values(request_id=request_id,user_id=user_id,conversation_id=conversation_id,
            namespace=namespace,usage_day=day,**serving,status="active",metadata_json="{}",reserved_usd=amount,
            accounted_usd=amount,created_at=now,updated_at=now))
        conn.execute(insert(db.chat_leases).values(request_id=request_id,user_id=user_id,namespace=namespace,
            expires_at=now+timedelta(seconds=config.CHAT_REQUEST_TIMEOUT_SECONDS+30)))
    return request_id


def details(result):
    if not result:return {}
    meta=result.get("retrievalMeta",{});context=meta.get("context",{})
    return dict(retrieved_chunk_ids=context.get("retrieved_chunk_ids",[]),
        retrieval_ranks_scores=meta.get("rankedChunks",[]),context_chunk_ids=context.get("context_chunk_ids",[]),
        related_image_ids=[i.get("imageId") for i in result.get("relatedImages",[])],
        vision_image_ids=context.get("images_sent_to_llm",[]),timings=meta.get("timings",{}),
        usage=meta.get("usage",{}),upstream=meta.get("embeddingUpstream"),
        embedding_usage=meta.get("embeddingUsage",{}),embedding_attempts=meta.get("embeddingAttempts"),
        llm_attempts=meta.get("llmAttempts"),request_total_ms=meta.get("requestTotalMs"))


def usage_cost(meta):
    usage=meta.get("usage",{})
    if not config.GEMINI_INPUT_USD_PER_MILLION or not config.GEMINI_OUTPUT_USD_PER_MILLION:return None
    prompt,output=usage.get("prompt_token_count"),usage.get("candidates_token_count")
    if type(prompt) is not int or type(output) is not int:return None
    return money((Decimal(prompt)*money(config.GEMINI_INPUT_USD_PER_MILLION)+
                  Decimal(output+usage.get("thoughts_token_count",0))*money(config.GEMINI_OUTPUT_USD_PER_MILLION))/Decimal(1000000))


def finish_on_connection(conn,request_id,status,result=None,error_code=None,message_ids=None):
    row=conn.execute(select(db.retrieval_logs).where(db.retrieval_logs.c.request_id==request_id).with_for_update()).mappings().first()
    if row is None or row["status"]!="active":return
    global_row=daily(conn,row["namespace"],row["usage_day"],"global")
    user_row=daily(conn,row["namespace"],row["usage_day"],f"user:{row['user_id']}")
    meta=(result or {}).get("retrievalMeta",{})
    cost=usage_cost(meta) if row["llm_provider"]=="gemini" else None
    # Unknown usage, retries and failures retain the reservation; internal estimates are not provider hard caps.
    accounted=row["reserved_usd"]
    if cost is not None and status=="complete" and meta.get("llmAttempts")==1:
        accounted=cost if row["embedding_provider"]=="mock" else max(cost,row["reserved_usd"])
    for daily_row in [global_row,user_row]:
        conn.execute(update(db.usage_daily).where(db.usage_daily.c.namespace==row["namespace"],
            db.usage_daily.c.usage_day==row["usage_day"],db.usage_daily.c.subject==daily_row["subject"]).values(
                accounted_usd=daily_row["accounted_usd"]-row["reserved_usd"]+accounted,updated_at=db.utc_now()))
    ids=message_ids or {}
    conn.execute(update(db.retrieval_logs).where(db.retrieval_logs.c.request_id==request_id).values(status=status,
        error_code=error_code,metadata_json=json.dumps(details(result),ensure_ascii=False,allow_nan=False),
        user_message_id=ids.get("userMessageId"),assistant_message_id=ids.get("assistantMessageId"),
        usage_cost_usd=cost,accounted_usd=accounted,updated_at=db.utc_now()))
    conn.execute(delete(db.chat_leases).where(db.chat_leases.c.request_id==request_id))


def finish(request_id,status,result=None,error_code=None):
    with guard(),db.get_conn() as conn:finish_on_connection(conn,request_id,status,result,error_code)


def completion_timing(request_id,result):
    # Capture server elapsed time through the atomic message/log commit, excluding this metric write and HTTP delivery.
    with db.get_conn() as conn:
        conn.execute(update(db.retrieval_logs).where(db.retrieval_logs.c.request_id==request_id,
            db.retrieval_logs.c.status=="complete").values(metadata_json=json.dumps(details(result),ensure_ascii=False,allow_nan=False)))


def overview(user_id):
    now=db.utc_now()
    day=pilot_window.accounting_day(now)
    with guard(),db.get_conn() as conn:
        row=conn.execute(select(db.usage_daily).where(db.usage_daily.c.namespace==config.CHAT_USAGE_NAMESPACE,
            db.usage_daily.c.usage_day==day,db.usage_daily.c.subject==f"user:{user_id}")).mappings().first()
    used=row["request_count"] if row else 0
    window=pilot_window.bounds()
    return dict(usageDay=day.isoformat(),used=used,limit=config.CHAT_USER_DAILY_LIMIT,
                remaining=max(0,config.CHAT_USER_DAILY_LIMIT-used),
                resetsAt=window[1].isoformat() if window else "00:00 UTC")
