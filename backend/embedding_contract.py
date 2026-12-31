"""Explicit model identities: dimension alone never identifies a vector space."""
import math
import re

BASELINE_HF = "Qwen/Qwen3-Embedding-0.6B"
BASELINE_API = "@cf/qwen/qwen3-embedding-0.6b"
QWEN4_HF = "Qwen/Qwen3-Embedding-4B"
QWEN4_API = "qwen/qwen3-embedding-4b"
QWEN4_UPSTREAM = "primeintellect/bf16"
QUERY_INSTRUCTION = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"


def api_identity(cfg):
    pair = (cfg.get("embedding_model"), cfg.get("dimension"))
    if pair == (BASELINE_HF, 1024):
        return "cloudflare", BASELINE_API
    if pair == (QWEN4_HF, 2560):
        return "openrouter", QWEN4_API
    raise ValueError("Unverified model/dimension pair")


def validate_model(cfg, require):
    try:
        provider, _ = api_identity(cfg)
    except ValueError:
        require(False, "Unverified model/dimension provenance")
    if provider == "cloudflare":
        require(isinstance(cfg.get("model_revision"), str) and
                re.fullmatch(r"[0-9a-f]{40}", cfg["model_revision"]), "Missing baseline revision")
    else:
        require(cfg.get("embedding_variant") == "adaptive_child_qwen3_4b"
                and cfg.get("embedding_provider") == provider and cfg.get("api_model") == QWEN4_API
                and cfg.get("upstream") == QWEN4_UPSTREAM
                and cfg.get("query_instruction") == QUERY_INSTRUCTION
                and cfg.get("allow_truncation") is False
                and isinstance(cfg.get("hf_reference_revision"), str)
                and re.fullmatch(r"[0-9a-f]{40}", cfg["hf_reference_revision"])
                and (cfg.get("model_revision") is None or
                     isinstance(cfg["model_revision"], str) and re.fullmatch(r"[0-9a-f]{40}", cfg["model_revision"])),
                "Missing 4B model/upstream/query provenance")


def valid_metric(value, threshold):
    return type(value) in (int, float) and math.isfinite(value) and threshold <= value <= 1


def validate_qwen4_gate(report, bundle, manifest_hash, contract_hash, require):
    cfg = bundle.manifest["retrieval"]
    expected = dict(embedding_model=cfg["embedding_model"], api_model=cfg["api_model"],
        model_revision=cfg["model_revision"], hf_reference_revision=cfg["hf_reference_revision"],
        provider="openrouter", upstream=cfg["upstream"], dimension=cfg["dimension"],
        query_instruction=cfg["query_instruction"], normalization="L2",
        dataset_version=bundle.manifest["dataset_version"], manifest_sha256=manifest_hash,
        contract_sha256=contract_hash, index_sha256=bundle.manifest["files"]["text.index"]["sha256"],
        mapping_sha256=bundle.manifest["files"]["text_mapping.jsonl"]["sha256"])
    require(isinstance(report, dict) and report.get("schema") == "ch05_qwen3_4b_compatibility_v1"
        and report.get("execution_mode") == "live" and not report.get("fixture")
        and report.get("binding") == expected and report.get("live_api_tested") is True
        and report.get("compatible") is True and report.get("reference_space") == "qwen3_4b"
        and report.get("corpus_provider_config_verified") is True
        and report.get("provider_consistency_verified") is True
        and report.get("gold_evidence_checked") is True
        and report.get("dimension_norm_checked") is True
        and type(report.get("vi_count")) is int and report["vi_count"] >= 10
        and type(report.get("en_count")) is int and report["en_count"] >= 10
        and report.get("sample_count") == report["vi_count"] + report["en_count"]
        and type(report.get("repeat_calls_per_query")) is int and report["repeat_calls_per_query"] >= 2
        and valid_metric(report.get("cosine_median"), .99)
        and valid_metric(report.get("top10_overlap_mean"), .90)
        and valid_metric(report.get("repeat_ranking_overlap_mean"), .99),
        "New 4B live compatibility evidence required")
