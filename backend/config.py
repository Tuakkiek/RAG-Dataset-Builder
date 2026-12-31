"""Central configuration and path registry for the RAG Dataset Builder Backend."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
if not ENV_PATH.is_file():
    ENV_PATH = Path(__file__).resolve().parent / ".env"
if os.getenv("RAG_ENV_FILE"):
    ENV_PATH = Path(os.environ["RAG_ENV_FILE"])

try:
    from dotenv import load_dotenv

    load_dotenv(ENV_PATH, interpolate=False)
except Exception:
    pass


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
APP_DB_PATH = Path(os.getenv("APP_DB_PATH", str(ROOT_DIR / "tmp" / "pilot-dev.db")))
APP_ENV = os.getenv("APP_ENV", "development").lower()
DATABASE_BACKEND = os.getenv("DATABASE_BACKEND", "mysql").lower()
MYSQL_HOST = os.getenv("MYSQL_HOST", "")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "")
MYSQL_USER = os.getenv("MYSQL_USER", "")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_CA_PATH = os.getenv("MYSQL_CA_PATH", "") or os.getenv("MYSQL_SSL_CA", "")
if MYSQL_CA_PATH and not Path(MYSQL_CA_PATH).is_absolute():
    ca_from_root = ROOT_DIR / MYSQL_CA_PATH
    MYSQL_CA_PATH = str(ca_from_root if ca_from_root.is_file() else ENV_PATH.parent / MYSQL_CA_PATH)
MYSQL_TLS = os.getenv("MYSQL_TLS", "true").lower() == "true"
REGISTRATION_OPEN = os.getenv("REGISTRATION_OPEN", "true").lower() == "true"
REGISTRATION_ALLOWLIST_PATH = os.getenv("REGISTRATION_ALLOWLIST_PATH", "")
MAX_USERS = int(os.getenv("MAX_USERS", "100"))
AUTH_RATE_LIMIT = int(os.getenv("AUTH_RATE_LIMIT", "5"))
AUTH_RATE_WINDOW_SECONDS = int(os.getenv("AUTH_RATE_WINDOW_SECONDS", "300"))

# CH05 runtime; the legacy research engine is never initialized by the MVP.
RAG_RETRIEVAL_METHOD = os.getenv("RAG_RETRIEVAL_METHOD", "CH05")
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "cloudflare").lower()
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "@cf/qwen/qwen3-embedding-0.6b")
EMBEDDING_DIMENSION = int(os.getenv("EMBEDDING_DIMENSION", "1024"))
CF_ACCOUNT_ID = os.getenv("CF_ACCOUNT_ID", "")
CF_AI_API_TOKEN = os.getenv("CF_AI_API_TOKEN", "")
EMBEDDING_TIMEOUT_SECONDS = float(os.getenv("EMBEDDING_TIMEOUT_SECONDS", "30"))
EMBEDDING_MAX_RETRIES = int(os.getenv("EMBEDDING_MAX_RETRIES", "2"))
EMBEDDING_COMPATIBILITY_REPORT = os.getenv("EMBEDDING_COMPATIBILITY_REPORT", "")
EMBEDDING_COMPATIBILITY_SHA256 = os.getenv("EMBEDDING_COMPATIBILITY_SHA256", "")
EMBEDDING_MOCK_FIXTURE = os.getenv("EMBEDDING_MOCK_FIXTURE", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_UPSTREAM = os.getenv("OPENROUTER_UPSTREAM", "primeintellect/bf16")
OPENROUTER_PAID_ENABLED = os.getenv("OPENROUTER_PAID_ENABLED", "false").lower() == "true"
CHAT_USER_DAILY_LIMIT = int(os.getenv("CHAT_USER_DAILY_LIMIT", "5"))
CHAT_GLOBAL_DAILY_LIMIT = int(os.getenv("CHAT_GLOBAL_DAILY_LIMIT", "500"))
CHAT_USER_MAX_CONCURRENT = int(os.getenv("CHAT_USER_MAX_CONCURRENT", "1"))
CHAT_GLOBAL_MAX_CONCURRENT = int(os.getenv("CHAT_GLOBAL_MAX_CONCURRENT", "2"))
CHAT_RATE_LIMIT = int(os.getenv("CHAT_RATE_LIMIT", "5"))
CHAT_RATE_WINDOW_SECONDS = int(os.getenv("CHAT_RATE_WINDOW_SECONDS", "60"))
CHAT_REQUEST_TIMEOUT_SECONDS = float(os.getenv("CHAT_REQUEST_TIMEOUT_SECONDS", "180"))
CHAT_DAILY_BUDGET_USD = os.getenv("CHAT_DAILY_BUDGET_USD", "10")
CHAT_REQUEST_RESERVATION_USD = os.getenv("CHAT_REQUEST_RESERVATION_USD", "0.02")
CHAT_USAGE_NAMESPACE = os.getenv("CHAT_USAGE_NAMESPACE", "pilot")
PILOT_CHAT_ENABLED = os.getenv("PILOT_CHAT_ENABLED", "true").lower() == "true"
PILOT_START_AT = os.getenv("PILOT_START_AT", "")
PILOT_END_AT = os.getenv("PILOT_END_AT", "")
PILOT_CLOSED_FILE = os.getenv("PILOT_CLOSED_FILE", "")
GEMINI_LIVE_VALIDATION_REPORT = os.getenv("GEMINI_LIVE_VALIDATION_REPORT", "")
GEMINI_LIVE_VALIDATION_SHA256 = os.getenv("GEMINI_LIVE_VALIDATION_SHA256", "")
GEMINI_INPUT_USD_PER_MILLION = os.getenv("GEMINI_INPUT_USD_PER_MILLION", "")
GEMINI_OUTPUT_USD_PER_MILLION = os.getenv("GEMINI_OUTPUT_USD_PER_MILLION", "")
GEMINI_API_BASE_URL = os.getenv("GEMINI_API_BASE_URL", "https://generativelanguage.googleapis.com")
GEMINI_API_VERSION = os.getenv("GEMINI_API_VERSION", "v1beta")
GEMINI_ENDPOINT_VERIFIED = os.getenv("GEMINI_ENDPOINT_VERIFIED", "false").lower() == "true"
GEMINI_PAID_USE_APPROVED = os.getenv("GEMINI_PAID_USE_APPROVED", "false").lower() == "true"
RERANKER_ENABLED = os.getenv("RERANKER_ENABLED", "false").lower() == "true"
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock").lower()
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
LLM_MAX_OUTPUT_TOKENS = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "1024"))
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "1"))
GEMINI_FREE_TIER_CONFIRMED = os.getenv("GEMINI_FREE_TIER_CONFIRMED", "false").lower() == "true"
RAG_CONTEXT_MAX_CHUNKS = int(os.getenv("RAG_CONTEXT_MAX_CHUNKS", "5"))
RAG_CONTEXT_MAX_TEXT_TOKENS = int(os.getenv("RAG_CONTEXT_MAX_TEXT_TOKENS", "6000"))
RAG_CONTEXT_MAX_IMAGES = int(os.getenv("RAG_CONTEXT_MAX_IMAGES", "2"))
RAG_IMAGE_MAX_BYTES = int(os.getenv("RAG_IMAGE_MAX_BYTES", str(5*1024*1024)))
RAG_IMAGE_MAX_EDGE = int(os.getenv("RAG_IMAGE_MAX_EDGE", "2560"))
RAG_DATA_SOURCE = os.getenv("RAG_DATA_SOURCE", "local").lower()
RAG_IMAGE_SOURCE = os.getenv("RAG_IMAGE_SOURCE", "auto").lower()
RAG_DATASET_VERSION = os.getenv("RAG_DATASET_VERSION", "")
RAG_LOCAL_BUNDLE_DIR = os.getenv("RAG_LOCAL_BUNDLE_DIR", "")
RAG_CACHE_DIR = os.getenv("RAG_CACHE_DIR", str(ROOT_DIR / "tmp" / "rag-cache"))
RAG_MANIFEST_SHA256 = os.getenv("RAG_MANIFEST_SHA256", "")
R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID", "")
R2_ENDPOINT_URL = os.getenv("R2_ENDPOINT_URL", "")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY", "")
R2_UPLOAD_ACCESS_KEY_ID = os.getenv("R2_UPLOAD_ACCESS_KEY_ID", "")
R2_UPLOAD_SECRET_ACCESS_KEY = os.getenv("R2_UPLOAD_SECRET_ACCESS_KEY", "")
R2_ARTIFACT_BUCKET = os.getenv("R2_ARTIFACT_BUCKET", "rag-artifacts")
R2_IMAGE_BUCKET = os.getenv("R2_IMAGE_BUCKET", "rag-images")
R2_PRESIGNED_URL_TTL_SECONDS = int(os.getenv("R2_PRESIGNED_URL_TTL_SECONDS", "900"))


def image_source():
    return RAG_DATA_SOURCE if RAG_IMAGE_SOURCE == "auto" else RAG_IMAGE_SOURCE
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
