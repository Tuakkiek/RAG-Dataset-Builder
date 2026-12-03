"""FastAPI application entrypoint for RAG Dataset Builder Backend."""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import CORS_ORIGINS, MINERU_DIR, UPLOAD_DIR
from .database import init_db
from .rag_engine import rag_engine
from .routers import auth, conversations, health, rag_portal


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    rag_engine.initialize()
    yield


app = FastAPI(
    title="RAG Dataset Builder & AI Knowledge Assistant API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next: Any):
    request_id = f"req_{secrets.token_hex(4)}"
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "error" in exc.detail:
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": "HTTP_ERROR",
                "message": str(exc.detail),
                "request_id": getattr(request.state, "request_id", "req_unknown"),
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    details = {}
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", []) if x != "body")
        details[loc or "body"] = err.get("msg", "Dữ liệu không hợp lệ")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Dữ liệu request không vượt qua kiểm tra hợp lệ.",
                "request_id": getattr(request.state, "request_id", "req_unknown"),
                "details": details,
            }
        },
    )


# Register API v1 routes
app.include_router(health.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(conversations.router, prefix="/api/v1")
app.include_router(rag_portal.router, prefix="/api/v1")

# Static mount for uploaded multimodal images and MinerU extracted figures
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/api/v1/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
if MINERU_DIR.exists():
    app.mount("/api/v1/mineru-files", StaticFiles(directory=str(MINERU_DIR)), name="mineru_files")


@app.get("/")
def root() -> dict[str, Any]:
    return {
        "service": "RAG Dataset Builder Backend",
        "docs": "/docs",
        "health": "/api/v1/health/ready",
        "chroma_text_vectors": rag_engine.get_chroma_text_count(),
        "chroma_image_vectors": rag_engine.get_chroma_image_count(),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=False)
