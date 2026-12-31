"""Health check endpoints matching docs/api_contract.md."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ..database import get_conn
from ..ch05_runtime import runtime
from .. import config

router = APIRouter(tags=["health"])


@router.get("/health")
@router.get("/health/live")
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
            conn.execute(text("SELECT 1")).fetchone()
            db_ok = True
    except Exception:
        db_ok = False

    rag_ok = runtime.ready
    if config.APP_ENV == "production":
        try:
            from ..production import serving
            serving(runtime)
        except Exception:
            rag_ok = False
        return JSONResponse(status_code=200 if db_ok and rag_ok else 503,
                            content={"status": "ready" if db_ok and rag_ok else "unavailable"})

    payload = {
        "status": "ready" if (db_ok and rag_ok) else "degraded",
        "database": "ok" if db_ok else "offline",
        "rag_service": "ok" if rag_ok else "offline",
        "retrieval_mode": "CH05",
        "text_vector_count": runtime.service.bundle.index.ntotal if runtime.service else 0,
        "image_vector_count": 0,
        "qwen_encoder": "disabled",
        "compatibility": runtime.compatibility,
        "retrieval_error": runtime.error_code,
        "answer_provider": config.LLM_PROVIDER,
        "llm_model": config.LLM_MODEL if config.LLM_PROVIDER=='gemini' else 'mock',
        "startup_ms": runtime.startup_ms,
    }
    status_code = 200 if (db_ok and rag_ok) else 503
    return JSONResponse(status_code=status_code, content=payload)
