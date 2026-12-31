"""4.1A: transport mocks and temporary synthetic artifacts, never paid inference."""
import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from backend import config, artifact_loader
from backend.artifact_loader import load_bundle
from backend.ch05_runtime import CH05Runtime, contract_sha256, validate_compatibility
from backend.embedding_contract import QUERY_INSTRUCTION
from backend.embedding_provider import MockEmbeddingProvider, RetrievalError
from backend.openrouter_embedding import DIMENSION, MODEL, UPSTREAM, OpenRouterEmbeddingProvider
from backend.pilot_bundle import BundleError, sha256, validate_manifest
from backend.retrieval_service import CH05RetrievalService
from backend.tests.bundle_fixtures import fixture
import embed_qwen3_4b as pipeline
from embedding_io import atomic_json, read, sha, validate_artifact
from vector_indexing import validate_input


def vector(i=0, dimension=DIMENSION):
    value = np.zeros(dimension, dtype=np.float32); value[i] = 2
    return value.tolist()


def response(n=1, **changes):
    return dict(model=MODEL, data=[dict(index=i, embedding=vector(i)) for i in reversed(range(n))],
                usage=dict(prompt_tokens=n * 5, total_tokens=n * 5)) | changes


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, handler, texts=None, **kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = OpenRouterEmbeddingProvider("test-secret", client=client, paid_enabled=True,
                sleep=AsyncMock(), **kwargs)
            return await provider.embed_batch(texts or ["literal text"])

    async def test_pin_order_native_dim_no_auto_instruction(self):
        def handler(request):
            body = json.loads(request.content)
            self.assertEqual(body["model"], MODEL)
            self.assertEqual(body["input"], ["raw text", QUERY_INSTRUCTION + " VI query"])
            self.assertNotIn("dimensions", body); self.assertNotIn("input_type", body)
            self.assertEqual(body["provider"]["only"], [UPSTREAM])
            self.assertEqual(body["provider"]["order"], [UPSTREAM])
            self.assertIs(body["provider"]["allow_fallbacks"], False)
            self.assertEqual(body["provider"]["max_price"]["prompt"], .02)
            self.assertIs(body["provider"]["zdr"], True)
            self.assertEqual(request.url.scheme, "https")
            return httpx.Response(200, json=response(2))
        result = await self.call(handler, ["raw text", QUERY_INSTRUCTION + " VI query"])
        self.assertEqual(result.vectors.dtype, np.float32)
        self.assertEqual(result.vectors.shape, (2, 2560))
        self.assertEqual(np.argmax(result.vectors, axis=1).tolist(), [0, 1])
        np.testing.assert_allclose(np.linalg.norm(result.vectors, axis=1), 1)
        self.assertIsNone(result.observed_provider)

    async def test_paid_gate_blocks_even_with_key(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: self.fail("Unexpected HTTP"))) as client:
            provider = OpenRouterEmbeddingProvider("test-secret", client=client)
            with self.assertRaises(RetrievalError) as context: await provider.embed("hello")
            self.assertEqual(context.exception.code, "EMBEDDING_PAID_APPROVAL_REQUIRED")

    async def test_explicit_document_batch_envelope_preserves_legacy_default(self):
        texts = [f"literal {i}" for i in range(17)]
        with self.assertRaises(RetrievalError):
            await self.call(lambda _: self.fail("Default batch limit must stop before HTTP"), texts)
        result = await self.call(lambda _: httpx.Response(200, json=response(17)), texts, max_batch_size=128)
        self.assertEqual(result.vectors.shape, (17, 2560))
        with self.assertRaises(RetrievalError):
            await self.call(lambda _: self.fail("Explicit batch envelope must stop before HTTP"), ["x"] * 129,
                            max_batch_size=128)
        for value in (True, 0, 257):
            with self.assertRaises(RetrievalError):
                OpenRouterEmbeddingProvider("test-secret", max_batch_size=value)

    async def test_invalid_response_vectors_order_and_model(self):
        bad = [response(model="other/model"), response(data=[]), response(usage={}),
               response(data=[dict(index=True, embedding=vector())]),
               response(data=[dict(index=1, embedding=vector())]),
               response(data=[dict(index=0, embedding=vector(dimension=1024))]),
               response(data=[dict(index=0, embedding=[0] * 2560)]),
               response(data=[dict(index=0, embedding=[True] * 2560)]),
               response(provider="DeepInfra")]
        for value in bad:
            with self.subTest(value=str(value)[:50]), self.assertRaises(RetrievalError):
                await self.call(lambda _: httpx.Response(200, json=value))
        for number in [float("nan"), float("inf")]:
            body = response(); body["data"][0]["embedding"][0] = number
            with self.assertRaises(RetrievalError):
                await self.call(lambda _: httpx.Response(200, content=json.dumps(body)))
        duplicate = response(2); duplicate["data"][0]["index"] = 0
        with self.assertRaises(RetrievalError): await self.call(lambda _: httpx.Response(200, json=duplicate), ["a", "b"])

    async def test_malformed_json_and_redaction(self):
        with self.assertRaises(RetrievalError) as context:
            await self.call(lambda _: httpx.Response(200, content="test-secret corpus"))
        self.assertNotIn("test-secret", str(context.exception))

    async def test_auth_credit_never_retry(self):
        for status in [401, 403, 402, 400, 404, 307]:
            count = []
            def handler(request):
                count.append(request)
                return httpx.Response(status, json={"error": "test-secret corpus"})
            with self.assertRaises(RetrievalError) as context: await self.call(handler)
            self.assertEqual(len(count), 1)
            self.assertNotIn("test-secret", str(context.exception))

    async def test_429_5xx_timeout_bounded_same_pin(self):
        for status in [429, 500, 502, 503, 504, 529, "timeout"]:
            requests, reservations = [], []
            def handler(request):
                requests.append(json.loads(request.content))
                if len(requests) < 3:
                    if status == "timeout": raise httpx.ReadTimeout("test-secret", request=request)
                    return httpx.Response(status, headers={"Retry-After": "0"})
                return httpx.Response(200, json=response())
            await self.call(handler, before_attempt=lambda texts: reservations.append(len(texts)))
            self.assertEqual(len(requests), 3)
            self.assertEqual(reservations, [1, 1, 1])
            self.assertTrue(all(requests[0] == r for r in requests))
        requests = []
        def fail(request):
            requests.append(request); return httpx.Response(503)
        with self.assertRaises(RetrievalError): await self.call(fail, max_retries=1)
        self.assertEqual(len(requests), 2)

    async def test_long_retry_after_not_retried_early(self):
        count = []
        def handler(request):
            count.append(request); return httpx.Response(429, headers={"Retry-After": "900"})
        with self.assertRaises(RetrievalError): await self.call(handler)
        self.assertEqual(len(count), 1)

    async def test_unverified_model_endpoint_and_oversize_refused(self):
        for changes in [dict(model="other"), dict(upstream="deepinfra/us"), dict(base_url="http://example.invalid")]:
            with self.assertRaises(RetrievalError): OpenRouterEmbeddingProvider("test-secret", **changes)
        with self.assertRaises(RetrievalError): await self.call(lambda _: self.fail("Unexpected HTTP"), ["x" * 32768])


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.cfg = copy.deepcopy(read(pipeline.DEFAULT_CONFIG))
        source, mapping = self.folder / "source.jsonl", self.folder / "ids.jsonl"
        source.write_text("".join(json.dumps(dict(chunk_id=f"C{i}", text=f"nội dung {i}")) + "\n" for i in range(5)), encoding="utf-8")
        mapping.write_text("".join(json.dumps(dict(row_index=i, chunk_id=f"C{i}")) + "\n" for i in range(5)), encoding="utf-8")
        self.cfg["source"] = dict(chunks=str(source), mapping=str(mapping), chunk_count=5,
            sha256=sha(source), mapping_sha256=sha(mapping))
        self.cfg["embedding"]["test_only_mock"] = True
        self.cfg["execution"]["batch_size"] = 2
        self.plan = pipeline.preflight(self.cfg)
        self.output = self.folder / "output"
        self.approval = pipeline.approval_template(self.plan) | dict(approved=True, scope="corpus",
            corpus_rights_confirmed=True, privacy_reviewed=True, approved_by="transport-test-only",
            expires_at_utc=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(), max_usd="1", max_tokens=1000000,
            output_dir=str(self.output))

    def tearDown(self): self.temp.cleanup()

    async def run_pipeline(self, handler, **kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = OpenRouterEmbeddingProvider("test-secret", client=client, paid_enabled=True,
                sleep=AsyncMock(), max_retries=0)
            return await pipeline.generate(self.cfg, self.plan, self.output, self.approval, provider,
                sleep=AsyncMock(), **kwargs)

    def handler(self, request):
        inputs = json.loads(request.content)["input"]
        self.assertTrue(all(not s.startswith("Instruct:") for s in inputs))
        return httpx.Response(200, json=response(len(inputs)))

    async def test_complete_mapping_checksum_mmap_and_mock_ineligible(self):
        state = await self.run_pipeline(self.handler)
        self.assertEqual(state["attempts"], 3)
        self.assertEqual(state["reported_tokens"], 25)
        self.assertEqual(state["reserved_tokens"], 25)
        manifest = validate_artifact(self.output, config=self.cfg["embedding"])
        self.assertTrue(manifest["fixture"])
        self.assertEqual(np.load(self.output / "embeddings.npy", mmap_mode="r").shape, (5, 2560))
        self.assertEqual(sha(self.output / "chunk_ids.jsonl"), self.plan["mapping_sha256"])
        with self.assertRaises(ValueError):
            validate_input(self.output, dict(name=self.cfg["name"], experiment_id="CH05", chunk_count=5,
                sha256=self.plan["source_sha256"]), self.cfg["source"]["chunks"], self.cfg["embedding"])

    async def test_resume_verified_batch_not_requested_again(self):
        requested = []
        def failing(request):
            requested.append(json.loads(request.content)["input"])
            if len(requested) == 2: return httpx.Response(402)
            return self.handler(request)
        with self.assertRaises(RetrievalError): await self.run_pipeline(failing)
        self.assertFalse((self.output / "manifest.json").exists())
        self.assertEqual(len(read(self.output / "progress.json")["completed"]), 1)
        with self.assertRaises(ValueError): await self.run_pipeline(self.handler, resume=True)
        later = []
        def resumed(request):
            later.extend(json.loads(request.content)["input"]); return self.handler(request)
        await self.run_pipeline(resumed, resume=True, retry_uncertain=True)
        self.assertEqual(len(later), 3)
        self.assertNotIn("nội dung 0", later); self.assertNotIn("nội dung 1", later)

    async def test_completed_shard_corruption_stops_without_http(self):
        count = []
        def handler(request):
            count.append(request)
            return self.handler(request) if len(count) == 1 else httpx.Response(503)
        with self.assertRaises(RetrievalError): await self.run_pipeline(handler)
        with (self.output / "batch-00000000.npy").open("ab") as stream: stream.write(b"corruption")
        with self.assertRaises(ValueError):
            await self.run_pipeline(lambda _: self.fail("Unexpected HTTP"), resume=True, retry_uncertain=True)

    async def test_orphan_receipt_recovered_without_duplicate_http(self):
        original = pipeline.atomic_json
        failed = []
        def crash(path, value):
            if Path(path).name == "progress.json" and len(value.get("completed", {})) == 1 and not failed:
                failed.append(True); raise OSError("simulate checkpoint crash after receipt")
            return original(path, value)
        with patch.object(pipeline, "atomic_json", crash), self.assertRaises(OSError):
            await self.run_pipeline(self.handler)
        later = []
        def handler(request):
            later.extend(json.loads(request.content)["input"]); return self.handler(request)
        await self.run_pipeline(handler, resume=True)
        self.assertEqual(len(later), 3)

    async def test_budget_blocks_before_http_and_approval_binding(self):
        self.approval["max_usd"] = "0.000001"
        with self.assertRaises(ValueError): await self.run_pipeline(lambda _: self.fail("Unexpected HTTP"))
        self.assertEqual(read(self.output / "progress.json")["attempts"], 0)
        for change in [dict(approved=False), dict(corpus_rights_confirmed=False), dict(privacy_reviewed=False),
                       dict(scope="smoke"), dict(binding={}), dict(expires_at_utc="2020-01-01T00:00:00+00:00")]:
            with self.assertRaises(ValueError): pipeline.check_approval(self.approval | change, self.plan, "corpus")

    async def test_smoke_never_publishes_complete_manifest(self):
        self.approval["scope"] = "smoke"
        await self.run_pipeline(self.handler, scope="smoke")
        self.assertFalse((self.output / "manifest.json").exists())
        self.assertFalse(read(self.output / "smoke.json")["production_eligible"])

    async def test_token_budget_and_usage_over_reservation_stop(self):
        self.approval["max_tokens"] = 1
        with self.assertRaises(ValueError): await self.run_pipeline(lambda _: self.fail("Unexpected HTTP"))
        self.assertEqual(read(self.output / "progress.json")["attempts"], 0)
        self.approval["max_tokens"] = 1000000
        huge = response(2, usage=dict(prompt_tokens=9999999, total_tokens=9999999))
        with self.assertRaises(ValueError):
            await self.run_pipeline(lambda _: httpx.Response(200, json=huge), resume=True, retry_uncertain=True)
        self.assertFalse((self.output / "manifest.json").exists())
        self.assertEqual(read(self.output / "progress.json")["reserved_tokens"], 2 * 32768)

    async def test_approval_cannot_be_reused_for_new_output_or_changed_input(self):
        self.approval["output_dir"] = str(self.folder / "other")
        with self.assertRaises(ValueError): await self.run_pipeline(lambda _: self.fail("Unexpected HTTP"))
        self.assertFalse(self.output.exists())
        self.approval["output_dir"] = str(self.output)
        with Path(self.cfg["source"]["chunks"]).open("a") as stream: stream.write("\n")
        with self.assertRaises(ValueError): await self.run_pipeline(lambda _: self.fail("Unexpected HTTP"))
        self.assertFalse(self.output.exists())

    def test_dry_run_and_mapping_input_guard(self):
        self.assertEqual(self.plan["row_count"], 5)
        self.assertEqual(self.plan["vector_bytes"], 5 * 2560 * 4)
        self.assertFalse(self.plan["live_api_tested"])
        Path(self.cfg["source"]["mapping"]).write_text('{}\n')
        with self.assertRaises(ValueError): pipeline.preflight(self.cfg)


class ModelContractTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name) / "bundle"
        fixture(self.folder, dimension=2560)
        self.bundle = load_bundle("local", "fixture-v1", local_dir=self.folder)

    def tearDown(self): self.temp.cleanup()

    async def test_2560_fixture_retrieval_and_same_dimension_wrong_model_refused(self):
        provider = MockEmbeddingProvider({QUERY_INSTRUCTION + "query": vector(5)}, dimension=2560)
        service = CH05RetrievalService(self.bundle, provider)
        result = await service.retrieve("query")
        self.assertEqual(result.results[0].vector_id, 5)
        self.assertEqual(provider.calls, 1)
        class Wrong:
            name = "openrouter"; model = "other-model"; dimension = 2560; upstream = UPSTREAM
        with self.assertRaises(RetrievalError): CH05RetrievalService(self.bundle, Wrong())
        for change in [dict(dimension=1024), dict(embedding_model="Qwen/Qwen3-Embedding-0.6B"), dict(upstream="deepinfra/us")]:
            manifest = copy.deepcopy(self.bundle.manifest)
            manifest["retrieval"].update(change)
            with self.assertRaises(BundleError): validate_manifest(manifest)

    async def test_new_runtime_stays_closed_no_fallback_or_paid_request(self):
        with patch("backend.ch05_runtime.configured_bundle", return_value=self.bundle), patch.multiple(config,
            EMBEDDING_PROVIDER="openrouter", EMBEDDING_MODEL=MODEL, EMBEDDING_DIMENSION=2560,
            EMBEDDING_COMPATIBILITY_REPORT="", EMBEDDING_COMPATIBILITY_SHA256="", LLM_PROVIDER="mock",
            RAG_RETRIEVAL_METHOD="CH05", RERANKER_ENABLED=False), patch.object(OpenRouterEmbeddingProvider, "embed", side_effect=AssertionError):
            runtime = CH05Runtime(); await runtime.initialize()
            self.assertFalse(runtime.ready)
            self.assertEqual(runtime.error_code, "EMBEDDING_COMPATIBILITY_REQUIRED")
            self.assertIsNone(runtime.provider)
            with patch.object(config, "EMBEDDING_MODEL", "@cf/qwen/qwen3-embedding-0.6b"):
                await runtime.initialize(); self.assertEqual(runtime.error_code, "EMBEDDING_CONFIG_INVALID")

    async def test_new_gate_rejects_baseline_incomplete_nan_and_bad_binding(self):
        from backend.embedding_contract import validate_qwen4_gate
        manifest_hash = sha256(self.folder / "manifest.json")
        with self.assertRaises(RetrievalError): validate_compatibility(dict(schema="ch05_embedding_compatibility_v1"), self.bundle, manifest_hash)
        cfg = self.bundle.manifest["retrieval"]
        binding = dict(embedding_model=cfg["embedding_model"], api_model=MODEL, model_revision=None,
            hf_reference_revision=cfg["hf_reference_revision"], provider="openrouter", upstream=UPSTREAM,
            dimension=2560, query_instruction=QUERY_INSTRUCTION, normalization="L2", dataset_version="fixture-v1",
            manifest_sha256=manifest_hash, contract_sha256=contract_sha256(cfg),
            index_sha256=self.bundle.manifest["files"]["text.index"]["sha256"],
            mapping_sha256=self.bundle.manifest["files"]["text_mapping.jsonl"]["sha256"])
        report = dict(schema="ch05_qwen3_4b_compatibility_v1", binding=binding, live_api_tested=True,
            execution_mode="live",
            compatible=True, reference_space="qwen3_4b", corpus_provider_config_verified=True,
            provider_consistency_verified=True, gold_evidence_checked=True, dimension_norm_checked=True,
            vi_count=10, en_count=10, sample_count=20, repeat_calls_per_query=2, cosine_median=.999,
            top10_overlap_mean=.99, repeat_ranking_overlap_mean=1.)
        # Synthetic validator exercise only: no report file is emitted or used by runtime.
        validate_compatibility(report, self.bundle, manifest_hash)
        for change in [dict(binding=binding | dict(upstream="other")), dict(vi_count=1), dict(live_api_tested=False),
                       dict(reference_space="qwen3_0.6b"), dict(provider_consistency_verified=False),
                       dict(cosine_median=float("nan")), dict(repeat_calls_per_query=1)]:
            with self.assertRaises(RetrievalError): validate_compatibility(report | change, self.bundle, manifest_hash)

    async def test_mock_runtime_selects_2560_and_keeps_one_bundle(self):
        path = Path(self.temp.name) / "mock.json"
        atomic_json(path, dict(manifest_sha256=sha256(self.folder / "manifest.json"),
            contract_sha256=contract_sha256(self.bundle.manifest["retrieval"]),
            queries=[dict(formatted_query=QUERY_INSTRUCTION + "query", vector=vector(3))]))
        with patch("backend.ch05_runtime.configured_bundle", return_value=self.bundle), patch.multiple(config,
            APP_ENV="test", EMBEDDING_PROVIDER="mock", EMBEDDING_MODEL=MODEL, EMBEDDING_DIMENSION=2560,
            EMBEDDING_MOCK_FIXTURE=str(path), LLM_PROVIDER="mock", RAG_RETRIEVAL_METHOD="CH05", RERANKER_ENABLED=False):
            runtime = CH05Runtime(); await runtime.initialize()
            self.assertTrue(runtime.ready)
            self.assertEqual((await runtime.retrieve("query")).results[0].vector_id, 3)
            self.assertIs(runtime.service.bundle.index, self.bundle.index)
            await runtime.close()

    async def test_2560_configured_bundle_loaded_once_for_concurrent_requests(self):
        artifact_loader._configured_bundle.cache_clear()
        try:
            with patch.object(artifact_loader, "load_bundle", return_value=self.bundle) as load:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(lambda _: artifact_loader.configured_bundle(), range(8)))
                self.assertEqual(load.call_count, 1)
                self.assertTrue(all(result.index is self.bundle.index for result in results))
        finally:
            artifact_loader._configured_bundle.cache_clear()


if __name__ == "__main__": unittest.main()
