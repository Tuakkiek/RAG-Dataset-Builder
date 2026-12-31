"""FastAPI application entrypoint for RAG Dataset Builder Backend."""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .config import CORS_ORIGINS, MINERU_DIR, UPLOAD_DIR
from .database import init_db
from .ch05_runtime import runtime
from . import config
from .routers.feedback import router as feedback_router
import asyncio
from .routers import auth, conversations, health, images, rag_portal


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .production import configuration
    configuration()
    await asyncio.to_thread(init_db)
    await runtime.initialize()
    try:
        yield
    finally:
        await runtime.close()


app = FastAPI(
    title="RAG Dataset Builder & AI Knowledge Assistant API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if config.APP_ENV == "production" else "/docs",
    redoc_url=None if config.APP_ENV == "production" else "/redoc",
    openapi_url=None if config.APP_ENV == "production" else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next: Any):
    request_id = f"req_{secrets.token_hex(16)}"
    request.state.request_id = request_id
    try:
        response = await call_next(request)
    except Exception:
        # Never log request bodies, auth headers or SQL/provider exception text.
        response = JSONResponse(status_code=500, content={"error": {
            "code":"INTERNAL_ERROR", "message":"Không thể xử lý yêu cầu. Vui lòng thử lại.", "request_id":request_id}})
    response.headers["X-Request-ID"] = request_id
    if request.url.path.startswith("/api/v1"):
        response.headers["Cache-Control"] = "no-store"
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
app.include_router(images.router, prefix="/api/v1")
app.include_router(feedback_router, prefix="/api/v1")

# Images are authenticated; never expose the entire MinerU directory as static files.
@app.get("/api/v1/mineru-files/{image_path:path}")
def corpus_image(image_path: str, request: Request, user=Depends(auth.require_current_user)):
    if config.RAG_RETRIEVAL_METHOD == "CH05":
        raise auth.api_error(410,"IMAGE_ID_REQUIRED","Hãy dùng image_id của corpus để lấy ảnh.",request)
    path = (MINERU_DIR / image_path).resolve()
    if not path.is_relative_to(MINERU_DIR.resolve()) or path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}:
        raise auth.api_error(404, "RESOURCE_NOT_FOUND", "Không tìm thấy ảnh.", request)
    if not path.is_file():
        raise auth.api_error(404, "RESOURCE_NOT_FOUND", "Không tìm thấy ảnh.", request)
    return FileResponse(path, headers={"X-Content-Type-Options":"nosniff"})


@app.get("/api/v1/uploads/{upload_path:path}", dependencies=[Depends(auth.require_current_user)])
def uploads_unavailable(request: Request):
    raise auth.api_error(503, "UPLOAD_DISABLED", "Tải tệp chưa được bật trong giai đoạn thử nghiệm này.", request)


@app.get("/")
def root() -> dict[str, Any]:
    if config.APP_ENV == "production":
        return {"service": "rag-pilot", "health": "/api/v1/health/ready"}
    return {
        "service": "RAG Dataset Builder Backend",
        "docs": "/docs",
        "health": "/api/v1/health/ready",
        "retrieval_mode": "CH05",
        "retrieval_ready": runtime.ready,
        "answer_provider": config.LLM_PROVIDER,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=False)
