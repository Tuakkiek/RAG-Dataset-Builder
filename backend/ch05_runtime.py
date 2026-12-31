"""MVP lifecycle and compatibility gate; never imports the research RAG engine."""
import asyncio
import hashlib
import json
import time

from . import config
from .artifact_loader import configured_bundle, rooted_path
from .embedding_provider import CloudflareEmbeddingProvider, MockEmbeddingProvider, MODEL, RetrievalError
from .pilot_bundle import json_text, sha256
from .retrieval_service import CH05RetrievalService
from .context_builder import ContextBuilder
from .corpus_images import CorpusImageLoader
from .llm_provider import MockLLMProvider, GeminiLLMProvider
from .embedding_contract import api_identity, validate_qwen4_gate
from .openrouter_embedding import OpenRouterEmbeddingProvider


def contract_sha256(retrieval):
    return hashlib.sha256(json_text(retrieval).encode()).hexdigest()


def validate_compatibility(report, bundle, manifest_hash):
    if api_identity(bundle.manifest["retrieval"])[0] == "openrouter":
        def require_gate(ok, message):
            if not ok:
                raise RetrievalError("EMBEDDING_COMPATIBILITY_REQUIRED", "Chưa xác minh compatibility 4B.")
        validate_qwen4_gate(report, bundle, manifest_hash,
                           contract_sha256(bundle.manifest["retrieval"]), require_gate)
        return
    if not (isinstance(report, dict) and report.get("schema") == "ch05_embedding_compatibility_v1"
        and report.get("live_api_tested") is True and report.get("preliminary_compatible") is True
        and report.get("provider") == "cloudflare" and report.get("model") == MODEL
        and report.get("manifest_sha256") == manifest_hash
        and report.get("contract_sha256") == contract_sha256(bundle.manifest["retrieval"])
        and report.get("sample_count", 0) >= 20
        and report.get("cosine_median", 0) >= .99 and report.get("top10_overlap_mean", 0) >= .90):
        raise RetrievalError("EMBEDDING_COMPATIBILITY_REQUIRED", "Chưa xác minh tương thích embedding với CH05.")


class CH05Runtime:
    def __init__(self):
        self.ready = False
        self.service = None
        self.provider = None
        self.llm = MockLLMProvider()
        self.error_code = "RETRIEVAL_NOT_INITIALIZED"
        self.startup_ms = 0
        self.compatibility = "unverified"

    async def initialize(self):
        start = time.perf_counter()
        self.ready = False
        self.error_code = "RETRIEVAL_NOT_CONFIGURED"
        try:
            if config.RAG_RETRIEVAL_METHOD != "CH05" or config.RERANKER_ENABLED or config.LLM_PROVIDER not in {"mock","gemini"}:
                raise RetrievalError("RETRIEVAL_CONFIG_INVALID", "Cấu hình CH05 hoặc LLM không hợp lệ.")
            bundle = await asyncio.to_thread(configured_bundle)
            if config.APP_ENV == "production":
                from .production import evidence
                await asyncio.to_thread(evidence, bundle)
            expected_provider, expected_model = api_identity(bundle.manifest["retrieval"])
            if config.EMBEDDING_DIMENSION != bundle.index.d or config.EMBEDDING_MODEL != expected_model:
                raise RetrievalError("EMBEDDING_CONFIG_INVALID", "Embedding config không khớp bundle.")
            if config.EMBEDDING_PROVIDER not in {expected_provider, "mock"}:
                raise RetrievalError("EMBEDDING_CONFIG_INVALID", "Embedding provider không khớp bundle.")
            if config.EMBEDDING_PROVIDER == "cloudflare":
                # Credential errors are distinct from missing compatibility evidence.
                self.provider = CloudflareEmbeddingProvider(config.CF_ACCOUNT_ID, config.CF_AI_API_TOKEN,
                    config.EMBEDDING_MODEL, config.EMBEDDING_TIMEOUT_SECONDS, config.EMBEDDING_MAX_RETRIES)
                if not config.EMBEDDING_COMPATIBILITY_REPORT or not config.EMBEDDING_COMPATIBILITY_SHA256:
                    raise RetrievalError("EMBEDDING_COMPATIBILITY_REQUIRED", "Chưa xác minh tương thích embedding với CH05.")
                path = rooted_path(config.EMBEDDING_COMPATIBILITY_REPORT)
                if sha256(path) != config.EMBEDDING_COMPATIBILITY_SHA256:
                    raise RetrievalError("EMBEDDING_COMPATIBILITY_REQUIRED", "Báo cáo compatibility không đúng checksum.")
                report = json.loads(path.read_text(encoding="utf-8"))
                validate_compatibility(report, bundle, sha256(bundle.directory / "manifest.json"))
                self.compatibility = "preliminary_live_validated"
            elif config.EMBEDDING_PROVIDER == "openrouter":
                if bundle.manifest.get("fixture") or bundle.manifest.get("embedding_provenance", {}).get("execution_mode") != "live":
                    raise RetrievalError("EMBEDDING_COMPATIBILITY_REQUIRED", "Fixture không mở khóa live runtime.")
                # Check the NEW gate before constructing a paid client. Baseline reports never qualify.
                if not config.EMBEDDING_COMPATIBILITY_REPORT or not config.EMBEDDING_COMPATIBILITY_SHA256:
                    raise RetrievalError("EMBEDDING_COMPATIBILITY_REQUIRED", "Chưa xác minh compatibility 4B.")
                path = rooted_path(config.EMBEDDING_COMPATIBILITY_REPORT)
                if sha256(path) != config.EMBEDDING_COMPATIBILITY_SHA256:
                    raise RetrievalError("EMBEDDING_COMPATIBILITY_REQUIRED", "Báo cáo compatibility sai checksum.")
                validate_compatibility(json.loads(path.read_text(encoding="utf-8")), bundle, sha256(bundle.directory / "manifest.json"))
                if not config.OPENROUTER_PAID_ENABLED or config.OPENROUTER_UPSTREAM != bundle.manifest["retrieval"]["upstream"]:
                    raise RetrievalError("EMBEDDING_PAID_APPROVAL_REQUIRED", "Chưa phê duyệt OpenRouter runtime.")
                self.provider = OpenRouterEmbeddingProvider(config.OPENROUTER_API_KEY, config.EMBEDDING_MODEL,
                    config.OPENROUTER_UPSTREAM, config.OPENROUTER_BASE_URL, config.EMBEDDING_TIMEOUT_SECONDS,
                    config.EMBEDDING_MAX_RETRIES, paid_enabled=True)
                self.compatibility = "qwen3_4b_live_validated"
            elif config.EMBEDDING_PROVIDER == "mock" and config.APP_ENV in {"test", "development"}:
                path = rooted_path(config.EMBEDDING_MOCK_FIXTURE)
                fixture = json.loads(path.read_text(encoding="utf-8"))
                if fixture.get("manifest_sha256") != sha256(bundle.directory / "manifest.json") or fixture.get("contract_sha256") != contract_sha256(bundle.manifest["retrieval"]):
                    raise RetrievalError("MOCK_FIXTURE_INVALID", "Fixture không khớp bundle.")
                self.provider = MockEmbeddingProvider({r["formatted_query"]:r["vector"] for r in fixture["queries"]}, bundle.index.d)
                self.compatibility = "mock_only"
            else:
                raise RetrievalError("EMBEDDING_CONFIG_INVALID", "Embedding provider không hợp lệ.")
            self.service = await asyncio.to_thread(CH05RetrievalService, bundle, self.provider)
            if not 512<=config.RAG_IMAGE_MAX_EDGE<=4096 or not 0<config.RAG_IMAGE_MAX_BYTES<=10*1024*1024:
                raise RetrievalError("VISION_CONFIG_INVALID", "Giới hạn ảnh không hợp lệ.")
            builder=await asyncio.to_thread(ContextBuilder,config.RAG_CONTEXT_MAX_CHUNKS,
                config.RAG_CONTEXT_MAX_TEXT_TOKENS,config.RAG_CONTEXT_MAX_IMAGES,CorpusImageLoader(bundle))
            if config.LLM_PROVIDER=="gemini":
                self.llm=GeminiLLMProvider(config.GEMINI_API_KEY,config.LLM_MODEL,config.LLM_TIMEOUT_SECONDS,
                    config.LLM_MAX_OUTPUT_TOKENS,config.LLM_MAX_RETRIES,config.GEMINI_FREE_TIER_CONFIRMED,builder,
                    base_url=config.GEMINI_API_BASE_URL,api_version=config.GEMINI_API_VERSION,
                    endpoint_verified=config.GEMINI_ENDPOINT_VERIFIED,paid_use_approved=config.GEMINI_PAID_USE_APPROVED)
            else:
                self.llm=MockLLMProvider(builder)
            self.ready, self.error_code = True, None
        except RetrievalError as exc:
            self.error_code = exc.code
        except Exception:
            self.error_code = "ARTIFACT_OR_CONFIG_INVALID"
        finally:
            self.startup_ms = (time.perf_counter()-start)*1000
            if not self.ready and self.provider is not None:
                await self.provider.close()
                self.provider = None

    async def close(self):
        if self.provider is not None:
            await self.provider.close()
        await self.llm.close()
        self.provider, self.service, self.ready = None, None, False

    async def retrieve(self, query, top_k=None, knowledge_scope="ALL"):
        if not self.ready or self.service is None:
            raise RetrievalError(self.error_code or "RETRIEVAL_UNAVAILABLE", "Dịch vụ CH05 chưa sẵn sàng; kiểm tra cấu hình và compatibility.")
        return await self.service.retrieve(query, top_k, knowledge_scope)

    async def synthesize_answer(self, query, retrieved_items, conversation_history, persona, context=None):
        if context is None:
            context = await asyncio.to_thread(self.llm.prepare,query,retrieved_items,conversation_history,persona)
        return await self.llm.answer(context)

    async def stream_synthesize_answer(self, **kwargs):
        from contextlib import aclosing
        context=kwargs.pop('context',None)
        if context is None:
            context=await asyncio.to_thread(self.llm.prepare,kwargs['query'],kwargs['retrieved_items'],
                kwargs['conversation_history'],kwargs['persona'])
        async with aclosing(self.llm.stream(context)) as stream:
            async for event in stream:
                yield event


runtime = CH05Runtime()
