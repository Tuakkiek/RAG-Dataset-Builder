"""Query-only Workers AI REST adapter. No model weights or local inference."""
import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import re
from dataclasses import dataclass, field
from typing import Protocol

import httpx
import numpy as np

MODEL = "@cf/qwen/qwen3-embedding-0.6b"


@dataclass(frozen=True)
class EmbeddingOutput:
    vector: object
    raw_norm: float
    usage: dict = field(default_factory=dict)
    attempts: int | None = None


class RetrievalError(Exception):
    def __init__(self, code, message, status=503):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def normalized_vector(value, dimension=1024):
    try:
        raw = np.asarray(value)
        if raw.shape != (dimension,) or raw.dtype.kind not in "fiu":
            raise ValueError
        with np.errstate(over="ignore", invalid="ignore"):
            vector = np.asarray(raw, dtype=np.float32)
        norm = float(np.linalg.norm(vector.astype(np.float64)))
        if not np.isfinite(vector).all() or not np.isfinite(norm) or norm <= 0:
            raise ValueError
        return np.ascontiguousarray(vector.astype(np.float64) / norm, dtype=np.float32)
    except (ValueError, TypeError, OverflowError):
        raise RetrievalError("EMBEDDING_INVALID", "Vector truy vấn không hợp lệ.", 502) from None


def format_query(query, retrieval_config):
    if not isinstance(query, str) or not query.strip():
        raise RetrievalError("QUERY_EMPTY", "Câu hỏi không được để trống.", 422)
    # Research format_input is literal prefix + text: no strip, space or second prefix.
    prefix = retrieval_config["query_instruction"]
    text = prefix + query
    # Provider-specific conservative byte guards, not the offline tokenizer context.
    from .embedding_contract import QWEN4_HF
    limit = 32768 - 64 if retrieval_config.get("embedding_model") == QWEN4_HF else 8000
    if len(text.encode("utf-8")) > limit:
        raise RetrievalError("QUERY_TOO_LONG", "Câu hỏi vượt giới hạn embedding an toàn.", 422)
    return text


class EmbeddingProvider(Protocol):
    name: str
    async def embed(self, formatted_query: str): ...
    async def embed_with_details(self, formatted_query: str): ...
    async def close(self): ...


class CloudflareEmbeddingProvider:
    name = "cloudflare"
    model = MODEL
    dimension = 1024

    def __init__(self, account_id, token, model=MODEL, timeout=30, max_retries=2,
                 client=None, sleep=asyncio.sleep, max_retry_wait=30):
        if not re.fullmatch(r"[0-9a-fA-F]{32}", account_id or "") or not token or model != MODEL:
            raise RetrievalError("EMBEDDING_NOT_CONFIGURED", "Chưa cấu hình Workers AI hợp lệ.")
        if not 0 < timeout <= 60 or type(max_retries) is not int or not 0 <= max_retries <= 3:
            raise RetrievalError("EMBEDDING_NOT_CONFIGURED", "Cấu hình timeout/retry không hợp lệ.")
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{MODEL}"
        self._headers = {"Authorization": "Bearer " + token}
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(timeout),
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
            follow_redirects=False, trust_env=False)
        self._owns_client = client is None
        self.request_count = 0
        self.max_retries, self.sleep, self.max_retry_wait = max_retries, sleep, max_retry_wait

    @staticmethod
    def retry_after(value):
        if not value:
            return None
        try:
            seconds = float(value)
        except ValueError:
            try:
                seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
            except (ValueError, TypeError, OverflowError):
                return None
        return max(0.0, seconds) if np.isfinite(seconds) else None

    async def embed(self, formatted_query):
        return (await self.embed_with_details(formatted_query)).vector

    async def embed_with_details(self, formatted_query):
        if not isinstance(formatted_query, str) or not formatted_query.strip():
            raise RetrievalError("QUERY_EMPTY", "Câu hỏi không được để trống.", 422)
        for attempt in range(self.max_retries + 1):
            delay = min(2 ** attempt, 4)
            try:
                # `text` is the documented documents alias: submit our already
                # formatted input verbatim, avoiding the `queries` auto-instruction.
                self.request_count += 1
                response = await self.client.post(self.url, headers=self._headers,
                                                  json={"text": [formatted_query]})
            except (httpx.TimeoutException, httpx.TransportError):
                error = RetrievalError("EMBEDDING_UNAVAILABLE", "Không kết nối được dịch vụ embedding.")
            else:
                status = response.status_code
                if status in (401, 403):
                    raise RetrievalError("EMBEDDING_AUTH_FAILED", "Workers AI từ chối quyền truy cập.")
                try:
                    body = response.json()
                except ValueError:
                    body = None
                codes = {e.get("code") for e in body.get("errors", []) if isinstance(e, dict)} if isinstance(body, dict) and isinstance(body.get("errors", []), list) else set()
                if 3036 in codes:
                    raise RetrievalError("EMBEDDING_QUOTA_EXCEEDED", "Workers AI đã hết hạn mức.", 429)
                if status == 429 or status in (500, 502, 503, 504):
                    error = RetrievalError("EMBEDDING_RATE_LIMITED" if status == 429 else "EMBEDDING_UNAVAILABLE",
                        "Dịch vụ embedding đang giới hạn hoặc tạm thời bận.", 429 if status == 429 else 503)
                    requested = self.retry_after(response.headers.get("Retry-After"))
                    if requested is not None:
                        if requested > self.max_retry_wait:
                            raise error  # Never retry earlier than a long Retry-After.
                        delay = requested
                elif status != 200:
                    raise RetrievalError("EMBEDDING_REQUEST_FAILED", "Dịch vụ embedding từ chối yêu cầu.", 502)
                else:
                    result = body.get("result") if isinstance(body, dict) and body.get("success") is True else None
                    if not isinstance(result, dict) or result.get("shape") != [1, 1024] or not isinstance(result.get("data"), list) or len(result["data"]) != 1:
                        raise RetrievalError("EMBEDDING_RESPONSE_INVALID", "Phản hồi embedding không đúng schema.", 502)
                    vector = normalized_vector(result["data"][0])
                    raw_norm = float(np.linalg.norm(np.asarray(result["data"][0], dtype=np.float64)))
                    return EmbeddingOutput(vector, raw_norm)
            if attempt == self.max_retries:
                raise error from None
            await self.sleep(delay)

    async def close(self):
        if self._owns_client:
            await self.client.aclose()


class MockEmbeddingProvider:
    """Explicit exact-query fixture; an unknown query never gets a fabricated vector."""
    name = "mock"

    def __init__(self, vectors, dimension=1024):
        self.vectors = vectors
        self.dimension = dimension
        self.calls = 0

    async def embed(self, formatted_query):
        self.calls += 1
        if formatted_query not in self.vectors:
            raise RetrievalError("MOCK_QUERY_NOT_FOUND", "Câu hỏi chưa có trong fixture DEV.", 422)
        return normalized_vector(self.vectors[formatted_query], self.dimension)

    async def close(self):
        pass

    async def embed_with_details(self, formatted_query):
        vector = await self.embed(formatted_query)
        return EmbeddingOutput(vector, float(np.linalg.norm(np.asarray(self.vectors[formatted_query], dtype=np.float64))))
