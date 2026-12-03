"""Health check endpoints matching docs/api_contract.md."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..database import get_conn
from ..rag_engine import rag_engine

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "rag-backend",
        "version": "1.0.0",
    }


@router.get("/health/ready")
def health_ready() -> JSONResponse:
    db_ok = False
    try:
        with get_conn() as conn:
            conn.execute("SELECT 1").fetchone()
            db_ok = True
    except Exception:
        db_ok = False

    rag_ok = rag_engine.ready and len(rag_engine.chunks_by_id) > 0
    chroma_text_count = rag_engine.get_chroma_text_count()
    chroma_img_count = rag_engine.get_chroma_image_count()

    payload = {
        "status": "ready" if (db_ok and rag_ok) else "degraded",
        "database": "ok" if db_ok else "offline",
        "rag_service": "ok" if rag_ok else "offline",
        "chroma_text_vectors": chroma_text_count,
        "chroma_image_vectors": chroma_img_count,
        "qwen_encoder": rag_engine.qwen_encoder_status,
    }
    status_code = 200 if (db_ok and rag_ok) else 503
    return JSONResponse(status_code=status_code, content=payload)
