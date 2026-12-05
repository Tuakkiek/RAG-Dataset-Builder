"""Central configuration and path registry for the RAG Dataset Builder Backend."""

from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass

ROOT_DIR = Path(__file__).resolve().parent.parent

# Data & storage paths
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "01_raw"
MINERU_DIR = DATA_DIR / "mineru"
CHUNKED_DIR = DATA_DIR / "chunked"
CHUNKS_PATH = CHUNKED_DIR / "chunks.jsonl"
PARENTS_PATH = CHUNKED_DIR / "parents.jsonl"
CHUNK_STATS_PATH = CHUNKED_DIR / "chunk_stats.json"
CHUNK_ERRORS_PATH = CHUNKED_DIR / "errors.jsonl"
GOLD_DIR = DATA_DIR / "evaluation" / "gold"

CHROMA_DIR = Path(os.getenv("CHROMA_DB_DIR", str(DATA_DIR / "chroma_db")))
APP_DB_PATH = Path(os.getenv("APP_DB_PATH", str(DATA_DIR / "app.db")))
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(DATA_DIR / "uploads")))

TEXT_COLLECTION = "rag_chunks_qwen3"
IMAGE_COLLECTION = "rag_image_semantic_qwen3"

# Embedding / LLM runtime options
QWEN_MODEL_ID = "Qwen/Qwen3-Embedding-0.6B"
QWEN_QUERY_INSTRUCTION = (
    "Instruct: Given a technical AI search query, retrieve relevant textbook or book passages that answer it.\nQuery: "
)
ENABLE_QWEN_ENCODER = os.getenv("RAG_ENABLE_QWEN_ENCODER", "auto").lower()  # auto | true | false

# Optional LLM Synthesis (auto-detected if key is set in env)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
ANTHROPIC_API_KEY = (os.getenv("ANTHROPIC_API_KEY", "") or os.getenv("ANTHROPIC_AUTH_TOKEN", "")).strip()
ANTHROPIC_BASE_URL = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest").strip()


def build_anthropic_messages_url(base_url: str) -> str:
    clean = (base_url or "https://api.anthropic.com").strip().rstrip("/")
    if clean.endswith("/v1/messages"):
        return clean
    if clean.endswith("/v1"):
        return f"{clean}/messages"
    return f"{clean}/v1/messages"


ANTHROPIC_MESSAGES_URL = build_anthropic_messages_url(ANTHROPIC_BASE_URL)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "").strip()
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip()

# Auth / Session settings
SESSION_COOKIE_NAME = "rag_session"
SESSION_TTL_HOURS = int(os.getenv("SESSION_TTL_HOURS", "168"))  # 7 days
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

# CORS allowed origins (Vite dev & preview)
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    ).split(",")
    if o.strip()
]

CATEGORY_MAP = {
    "01_sach": ("BK", "Sách tham khảo (Books)"),
    "02_giao-trinh": ("TX", "Giáo trình (Textbooks)"),
    "03_bai-bao-khoa-hoc": ("PP", "Bài báo KH (Papers)"),
    "04_luan-van-do-an": ("TH", "Luận văn / Đồ án (Theses)"),
    "05_bao-cao-ky-thuat": ("TR", "Báo cáo kỹ thuật (Reports)"),
    "06_slide-bai-giang": ("SL", "Slide bài giảng (Slides)"),
    "07_tai-lieu-hoc-tap-notes": ("LN", "Ghi chú học tập (Notes)"),
    "08_tai-lieu-huong-dan-guides": ("GD", "Hướng dẫn thực hành (Guides)"),
    "09_tai-lieu-dai-hoc-quoc-te": ("UM", "ĐH Quốc tế (Cornell, MIT, UCB, UMD)"),
}
