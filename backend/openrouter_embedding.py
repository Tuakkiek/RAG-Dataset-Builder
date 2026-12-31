"""Pinned Qwen3 4B REST embeddings. No SDK, model weights or implicit fallback."""
import asyncio
from dataclasses import dataclass, replace
from decimal import Decimal

import httpx
import numpy as np

from .embedding_provider import (CloudflareEmbeddingProvider, EmbeddingOutput,
                                 RetrievalError, normalized_vector)

MODEL = "qwen/qwen3-embedding-4b"
HF_MODEL = "Qwen/Qwen3-Embedding-4B"
UPSTREAM = "primeintellect/bf16"
DIMENSION = 2560
BASE_URL = "https://openrouter.ai/api/v1"
PRICE_PER_MILLION = Decimal("0.02")


@dataclass(frozen=True)
class BatchEmbeddingOutput:
    vectors: object
    raw_norms: list
    prompt_tokens: int
    observed_provider: str | None
    attempts: int = 1


def routing(upstream=UPSTREAM):
    if upstream != UPSTREAM:
        raise RetrievalError("EMBEDDING_CONFIG_INVALID", "Upstream embedding chưa được xác minh.")
    return {"only": [upstream], "order": [upstream], "allow_fallbacks": False,
            "require_parameters": True, "data_collection": "deny", "zdr": True,
            "max_price": {"prompt": float(PRICE_PER_MILLION)}}


class OpenRouterEmbeddingProvider:
    name = "openrouter"
    model = MODEL
    dimension = DIMENSION

    def __init__(self, key, model=MODEL, upstream=UPSTREAM, base_url=BASE_URL,
                 timeout=30, max_retries=2, *, paid_enabled=False, client=None,
                 sleep=asyncio.sleep, before_attempt=None, max_retry_wait=30,
                 max_batch_size=16):
        if model != MODEL or base_url != BASE_URL or not key or upstream != UPSTREAM:
            raise RetrievalError("EMBEDDING_NOT_CONFIGURED", "Chưa cấu hình OpenRouter hợp lệ.")
        if not 0 < timeout <= 60 or type(max_retries) is not int or not 0 <= max_retries <= 3:
            raise RetrievalError("EMBEDDING_CONFIG_INVALID", "Cấu hình timeout/retry không hợp lệ.")
        if type(max_batch_size) is not int or not 1 <= max_batch_size <= 256:
            raise RetrievalError("EMBEDDING_CONFIG_INVALID", "Cấu hình kích thước batch không hợp lệ.")
        self.max_batch_size = max_batch_size
        self.upstream, self.paid_enabled = upstream, paid_enabled
        self._headers = {"Authorization": "Bearer " + key}
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(timeout),
            limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
            follow_redirects=False, trust_env=False)
        self._owns_client = client is None
        self.max_retries, self.sleep = max_retries, sleep
        self.before_attempt, self.max_retry_wait = before_attempt, max_retry_wait
        self.request_count = 0

    async def embed(self, formatted_query):
        return (await self.embed_with_details(formatted_query)).vector

    async def embed_with_details(self, formatted_query):
        result = await self.embed_batch([formatted_query])
        return EmbeddingOutput(result.vectors[0], result.raw_norms[0],
            dict(prompt_tokens=result.prompt_tokens,total_tokens=result.prompt_tokens),result.attempts)

    async def embed_batch(self, texts):
        if not self.paid_enabled:
            raise RetrievalError("EMBEDDING_PAID_APPROVAL_REQUIRED", "Chưa phê duyệt sử dụng API trả phí.")
        if not isinstance(texts, list) or not 1 <= len(texts) <= self.max_batch_size or any(
                not isinstance(t, str) or not t.strip() or len(t.encode("utf-8")) + 64 > 32768 for t in texts):
            raise RetrievalError("EMBEDDING_INPUT_INVALID", "Input embedding vượt giới hạn an toàn.", 422)
        payload = {"model": MODEL, "input": texts, "encoding_format": "float", "provider": routing(self.upstream)}
        # No dimensions/input_type/instruction: native dimension and literal inputs only.
        for attempt in range(self.max_retries + 1):
            if self.before_attempt is not None:
                self.before_attempt(texts)  # Persistent reservation BEFORE every possibly billed attempt.
            delay = min(2 ** attempt, 8)
            try:
                self.request_count += 1
                response = await self.client.post(BASE_URL + "/embeddings", headers=self._headers, json=payload)
            except (httpx.TimeoutException, httpx.TransportError):
                error = RetrievalError("EMBEDDING_UNAVAILABLE", "Không kết nối được dịch vụ embedding.")
            else:
                status = response.status_code
                if status in (401, 403, 402):
                    raise RetrievalError("EMBEDDING_CREDITS_REQUIRED" if status == 402 else "EMBEDDING_AUTH_FAILED",
                                         "OpenRouter từ chối quyền truy cập hoặc hạn mức.")
                if status == 429 or status in (500, 502, 503, 504, 529):
                    error = RetrievalError("EMBEDDING_RATE_LIMITED" if status == 429 else "EMBEDDING_UNAVAILABLE",
                                           "Dịch vụ embedding đang giới hạn hoặc tạm thời bận.", 429 if status == 429 else 503)
                    requested = CloudflareEmbeddingProvider.retry_after(response.headers.get("Retry-After"))
                    if requested is not None:
                        if requested > self.max_retry_wait:
                            raise error
                        delay = requested
                elif status != 200:
                    raise RetrievalError("EMBEDDING_REQUEST_FAILED", "Dịch vụ embedding từ chối yêu cầu.", 502)
                else:
                    try:
                        return replace(self._parse(response.json(), len(texts)),attempts=attempt+1)
                    except (ValueError, TypeError, KeyError, OverflowError):
                        raise RetrievalError("EMBEDDING_RESPONSE_INVALID", "Phản hồi embedding không đúng schema.", 502) from None
            if attempt == self.max_retries:
                raise error from None
            await self.sleep(delay)

    def _parse(self, body, count):
        if not isinstance(body, dict) or body.get("model") != MODEL:
            raise ValueError
        data, usage = body.get("data"), body.get("usage", {})
        if not isinstance(data, list) or len(data) != count or not isinstance(usage, dict):
            raise ValueError
        tokens = usage.get("prompt_tokens")
        if type(tokens) is not int or tokens <= 0 or usage.get("total_tokens", tokens) != tokens:
            raise ValueError
        observed = body.get("provider")
        # Public schema does not guarantee an upstream echo. Absence is not attestation.
        if observed is not None and observed not in {self.upstream, "PrimeIntellect"}:
            raise RetrievalError("EMBEDDING_PROVIDER_MISMATCH", "Upstream embedding không khớp.", 502)
        ordered, norms = [None] * count, [None] * count
        for item in data:
            if not isinstance(item, dict) or type(item.get("index")) is not int:
                raise ValueError
            i = item["index"]
            if not 0 <= i < count or ordered[i] is not None:
                raise ValueError
            ordered[i] = normalized_vector(item.get("embedding"), DIMENSION)
            norms[i] = float(np.linalg.norm(np.asarray(item["embedding"], dtype=np.float64)))
        return BatchEmbeddingOutput(np.stack(ordered), norms, tokens, observed)

    async def close(self):
        if self._owns_client:
            await self.client.aclose()
