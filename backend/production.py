"""Fail-closed production checks. These checks never call an AI provider."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from . import config, pilot_window
from .embedding_provider import RetrievalError

LIMITS = ("MAX_USERS", "CHAT_USER_DAILY_LIMIT", "CHAT_GLOBAL_DAILY_LIMIT",
          "CHAT_USER_MAX_CONCURRENT", "CHAT_GLOBAL_MAX_CONCURRENT", "CHAT_RATE_LIMIT",
          "CHAT_RATE_WINDOW_SECONDS", "CHAT_REQUEST_TIMEOUT_SECONDS", "CHAT_DAILY_BUDGET_USD",
          "CHAT_REQUEST_RESERVATION_USD", "CHAT_USAGE_NAMESPACE", "PILOT_START_AT", "PILOT_END_AT",
          "PILOT_CHAT_ENABLED")


def require(ok, code):
    if not ok:
        raise RetrievalError(code, "Production chưa vượt kiểm tra cấu hình an toàn.", 503)


def configuration():
    if config.APP_ENV != "production":
        return
    require(config.DATABASE_BACKEND == "mysql" and config.MYSQL_TLS and
            all((config.MYSQL_HOST, config.MYSQL_USER, config.MYSQL_PASSWORD, config.MYSQL_DATABASE)) and
            Path(config.MYSQL_CA_PATH).is_file(), "PRODUCTION_MYSQL_TLS_REQUIRED")
    require(config.RAG_RETRIEVAL_METHOD == "CH05" and config.EMBEDDING_PROVIDER == "openrouter" and
            config.EMBEDDING_MODEL == "qwen/qwen3-embedding-4b" and config.EMBEDDING_DIMENSION == 2560 and
            config.OPENROUTER_UPSTREAM == "primeintellect/bf16" and config.OPENROUTER_PAID_ENABLED and
            bool(config.OPENROUTER_API_KEY) and config.LLM_PROVIDER == "gemini" and bool(config.GEMINI_API_KEY),
            "PRODUCTION_LIVE_PROVIDERS_REQUIRED")
    require(config.OPENROUTER_BASE_URL.rstrip('/') == "https://openrouter.ai/api/v1" and
            config.GEMINI_ENDPOINT_VERIFIED and bool(config.LLM_MODEL) and
            (config.GEMINI_FREE_TIER_CONFIRMED or config.GEMINI_PAID_USE_APPROVED), "PRODUCTION_PROVIDER_UNVERIFIED")
    require(config.RAG_DATA_SOURCE == "local" and config.image_source() == "r2" and
            bool(config.RAG_MANIFEST_SHA256) and bool(config.RAG_LOCAL_BUNDLE_DIR) and
            bool(config.R2_ACCESS_KEY_ID) and bool(config.R2_SECRET_ACCESS_KEY) and
            bool(config.R2_ACCOUNT_ID or config.R2_ENDPOINT_URL) and
            not config.R2_UPLOAD_ACCESS_KEY_ID and not config.R2_UPLOAD_SECRET_ACCESS_KEY,
            "PRODUCTION_STORAGE_REQUIRED")
    require(all(os.environ.get(k, "").strip() for k in LIMITS), "PRODUCTION_EXPLICIT_LIMITS_REQUIRED")
    from .research import money
    require(0 < config.MAX_USERS <= 100 and 0 < config.CHAT_USER_DAILY_LIMIT <= 5 and
            0 < config.CHAT_GLOBAL_DAILY_LIMIT <= 500 and config.CHAT_USER_MAX_CONCURRENT == 1 and
            0 < config.CHAT_GLOBAL_MAX_CONCURRENT <= 2 and 0 < config.CHAT_RATE_LIMIT <= 5 and
            config.CHAT_RATE_WINDOW_SECONDS >= 60 and 0 < config.CHAT_REQUEST_TIMEOUT_SECONDS <= 180 and
            0 < money(config.CHAT_REQUEST_RESERVATION_USD) <= money(config.CHAT_DAILY_BUDGET_USD) <= 10 and
            0 < config.RAG_CONTEXT_MAX_IMAGES <= 2 and 0 < config.LLM_MAX_OUTPUT_TOKENS <= 1024 and
            0 < config.RAG_CONTEXT_MAX_TEXT_TOKENS <= 6000 and 0 < config.RAG_CONTEXT_MAX_CHUNKS <= 5,
            "PRODUCTION_LIMITS_INVALID")
    try:
        pilot_window.bounds()
    except ValueError:
        require(False, "PRODUCTION_PILOT_WINDOW_INVALID")
    require(bool(config.CORS_ORIGINS) and all(
        urlsplit(o).scheme == "https" and bool(urlsplit(o).hostname) and
        urlsplit(o).hostname not in {"localhost", "127.0.0.1"} and
        urlsplit(o).path == "" and not urlsplit(o).query and not urlsplit(o).fragment and
        not urlsplit(o).username and "*" not in o for o in config.CORS_ORIGINS), "PRODUCTION_CORS_INVALID")


def evidence(bundle):
    """Validate offline evidence against this exact immutable bundle and provider config."""
    from .pilot_bundle import sha256
    from .artifact_loader import rooted_path
    from .ch05_runtime import validate_compatibility
    require(not bundle.manifest.get("fixture") and
            bundle.manifest.get("embedding_provenance", {}).get("execution_mode") == "live",
            "PRODUCTION_FIXTURE_REJECTED")
    for path, pin in ((config.EMBEDDING_COMPATIBILITY_REPORT, config.EMBEDDING_COMPATIBILITY_SHA256),
                      (config.GEMINI_LIVE_VALIDATION_REPORT, config.GEMINI_LIVE_VALIDATION_SHA256)):
        require(bool(path) and len(pin) == 64 and sha256(rooted_path(path)) == pin,
                "PRODUCTION_EVIDENCE_REQUIRED")
    validate_compatibility(json.loads(rooted_path(config.EMBEDDING_COMPATIBILITY_REPORT).read_text(encoding="utf-8")),
                           bundle, sha256(bundle.directory / "manifest.json"))
    report = json.loads(rooted_path(config.GEMINI_LIVE_VALIDATION_REPORT).read_text(encoding="utf-8"))
    expected = dict(model=config.LLM_MODEL, base_url=config.GEMINI_API_BASE_URL,
                    api_version=config.GEMINI_API_VERSION, manifest_sha256=config.RAG_MANIFEST_SHA256,
                    compatibility_sha256=config.EMBEDDING_COMPATIBILITY_SHA256)
    require(report.get("schema") == "phase5_smoke_v1" and report.get("status") == "pass" and
            report.get("end_to_end_live_validated") is True and report.get("live_ai_tested") is True and
            report.get("vision_requests", 0) > 0 and report.get("production_binding") == expected,
            "PRODUCTION_GEMINI_UNVERIFIED")


def serving(runtime):
    if config.APP_ENV != "production":
        return
    configuration()
    require(runtime.ready and runtime.provider is not None and runtime.provider.name == "openrouter" and
            runtime.llm.name == "gemini" and runtime.compatibility == "qwen3_4b_live_validated" and
            runtime.service is not None and runtime.service.bundle.index.d == 2560,
            "PRODUCTION_RUNTIME_UNVERIFIED")
