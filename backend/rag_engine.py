"""Core RAG Engine: ChromaDB vector store, Okapi BM25 hybrid retrieval, Parent-Child expansion & synthesis."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, AsyncIterator

import chromadb
import httpx
import tiktoken

from .config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MESSAGES_URL,
    ANTHROPIC_MODEL,
    CATEGORY_MAP,
    CHROMA_DIR,
    CHUNK_STATS_PATH,
    CHUNKS_PATH,
    ENABLE_QWEN_ENCODER,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GOLD_DIR,
    IMAGE_COLLECTION,
    MINERU_DIR,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    OPENAI_MODEL,
    PARENTS_PATH,
    QWEN_MODEL_ID,
    QWEN_QUERY_INSTRUCTION,
    RAW_DIR,
    TEXT_COLLECTION,
)

TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

# Lightweight bilingual AI glossary for cross-lingual BM25 recall when dense query encoder is offline
VI_EN_GLOSSARY: dict[str, list[str]] = {
    "a*": ["heuristic", "admissible", "consistent", "path", "goal", "search", "informed"],
    "ai là gì": ["artificial", "intelligence", "definition", "study", "rational", "turing"],
    "trí tuệ nhân tạo": ["artificial", "intelligence", "rational", "agent"],
    "tìm kiếm": ["search", "heuristic", "bfs", "dfs", "astar"],
    "thuật toán": ["algorithm", "method", "procedure"],
    "tối ưu": ["optimal", "optimality", "optimization", "admissible", "consistent"],
    "ràng buộc": ["constraint", "csp", "backtracking", "arc", "consistency"],
    "trò chơi": ["game", "adversarial", "minimax", "alpha", "beta", "pruning"],
    "cắt tỉa": ["pruning", "alpha", "beta"],
    "học máy": ["machine", "learning", "supervised", "regression", "classification"],
    "học sâu": ["deep", "learning", "neural", "network", "backpropagation"],
    "học tăng cường": ["reinforcement", "learning", "mdp", "bellman", "policy", "value", "iteration"],
    "mạng nơ-ron": ["neural", "network", "perceptron", "cnn", "rnn", "transformer"],
    "phân kỳ tương phản": ["contrastive", "divergence", "rbm", "boltzmann"],
    "tạo sinh": ["generative", "diffusion", "vae", "elbo", "gan", "llm"],
    "cây quyết định": ["decision", "tree", "entropy", "information", "gain"],
    "xác suất": ["probability", "bayes", "bayesian", "markov", "belief"],
    "mạng bayes": ["bayes", "bayesian", "network", "variable", "elimination"],
    "tác tử": ["agent", "rational", "rationality", "reflex", "utility"],
    "lập kế hoạch": ["planning", "state", "forward", "pddl", "strips"],
    "logic": ["logic", "propositional", "cnf", "horn", "clause", "resolution"],
    "truy xuất": ["retrieval", "rag", "embedding", "vector", "bm25"],
    "chú ý": ["attention", "self-attention", "transformer", "query", "key", "value"],
    "giảm dần độ dốc": ["gradient", "descent", "stochastic", "sgd"],
}


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall((text or "").lower()) if len(t) >= 2]


def expand_query_bilingual(query: str) -> str:
    q_lower = query.lower()
    extras: list[str] = []
    for vi_term, en_terms in VI_EN_GLOSSARY.items():
        if vi_term in q_lower:
            extras.extend(en_terms)
    if not extras:
        return query
    return f"{query} {' '.join(extras)}"


def parse_category_and_lang(source_path: str) -> tuple[str, str]:
    parts = [p for p in (source_path or "").replace("\\", "/").split("/") if p]
    category = parts[0] if parts else "unknown"
    lang = "unknown"
    if len(parts) >= 2 and parts[1] in {"en", "vi"}:
        lang = parts[1]
    elif category.startswith("09_"):
        lang = "en"
    return category, lang


def scope_to_categories(scope: str | None) -> set[str] | None:
    if not scope or scope == "ALL":
        return None
    mapping = {
        "VI_TEXTBOOKS": {"02_giao-trinh", "01_sach"},
        "INTL_UNIVERSITIES": {"09_tai-lieu-dai-hoc-quoc-te"},
        "PAPERS": {"03_bai-bao-khoa-hoc", "05_bao-cao-ky-thuat"},
        "GUIDES": {"08_tai-lieu-huong-dan-guides", "07_tai-lieu-hoc-tap-notes"},
        "SLIDES": {"06_slide-bai-giang"},
        "THESES": {"04_luan-van-do-an"},
    }
    return mapping.get(scope)


class RAGEngine:
    """Singleton engine managing ChromaDB, BM25 index, Parent store, Analytics, and Synthesis."""

    def __init__(self) -> None:
        self.tokenizer = tiktoken.get_encoding("cl100k_base")
        self.chroma_client: chromadb.PersistentClient | None = None
        self.text_collection: Any = None
        self.image_collection: Any = None

        self.chunks_by_id: dict[str, dict[str, Any]] = {}
        self.chunks_by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.parents_by_id: dict[str, dict[str, Any]] = {}
        self.chunk_stats: dict[str, Any] = {}
        self.documents_list: list[dict[str, Any]] = []
        self.documents_by_id: dict[str, dict[str, Any]] = {}
        self.gold_items: list[dict[str, Any]] = []

        # In-memory BM25 inverted index
        self.bm25_chunk_ids: list[str] = []
        self.bm25_doc_len: list[int] = []
        self.bm25_postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.bm25_avgdl: float = 1.0
        self.bm25_n_docs: int = 0

        # Optional Qwen3 query encoder
        self.qwen_model: Any = None
        self.qwen_tokenizer: Any = None
        self.qwen_encoder_ready: bool = False
        self.qwen_encoder_status: str = "not_loaded"

        self.ready: bool = False

    def initialize(self) -> None:
        t0 = time.perf_counter()
        self._init_chromadb()
        self._load_chunk_stats()
        self._load_chunks_and_parents()
        self._build_bm25_index()
        self._load_documents_catalog()
        self._load_gold_items()
        self._maybe_load_qwen_encoder()
        self.ready = True
        print(
            f"[RAGEngine] Initialized in {time.perf_counter() - t0:.2f}s | "
            f"chunks={len(self.chunks_by_id):,}, parents={len(self.parents_by_id):,}, "
            f"chroma_text={self.get_chroma_text_count():,}, qwen_encoder={self.qwen_encoder_status}"
        )

    def _init_chromadb(self) -> None:
        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        self.chroma_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        try:
            self.text_collection = self.chroma_client.get_or_create_collection(
                name=TEXT_COLLECTION,
                metadata={"hnsw:space": "cosine"},
            )
            self.image_collection = self.chroma_client.get_or_create_collection(
                name=IMAGE_COLLECTION,
                metadata={"hnsw:space": "cosine"},
            )
        except Exception as exc:
            print(f"[RAGEngine] ChromaDB warning: {exc}")

    def get_chroma_text_count(self) -> int:
        if self.text_collection is None:
            return 0
        try:
            return int(self.text_collection.count())
        except Exception:
            return 0

    def get_chroma_image_count(self) -> int:
        if self.image_collection is None:
            return 0
        try:
            return int(self.image_collection.count())
        except Exception:
            return 0

    def _load_chunk_stats(self) -> None:
        if CHUNK_STATS_PATH.exists():
            self.chunk_stats = json.loads(CHUNK_STATS_PATH.read_text(encoding="utf-8"))

    def _load_chunks_and_parents(self) -> None:
        if CHUNKS_PATH.exists():
            with CHUNKS_PATH.open("r", encoding="utf-8") as f:
                for idx, line in enumerate(f):
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    row["_chunk_index"] = idx
                    cid = row["chunk_id"]
                    self.chunks_by_id[cid] = row
                    self.chunks_by_doc[row["doc_id"]].append(row)

        if PARENTS_PATH.exists():
            with PARENTS_PATH.open("r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    self.parents_by_id[row["parent_id"]] = row

    def _build_bm25_index(self) -> None:
        total_len = 0
        for idx, (cid, row) in enumerate(self.chunks_by_id.items()):
            title = row.get("document_title") or ""
            sec = " ".join(row.get("section_path") or [])
            text = f"{title} {sec} {row.get('text') or ''}"
            tokens = tokenize(text)
            dl = len(tokens)
            self.bm25_chunk_ids.append(cid)
            self.bm25_doc_len.append(dl)
            total_len += dl
            tf = Counter(tokens)
            for term, freq in tf.items():
                self.bm25_postings[term].append((idx, freq))
        self.bm25_n_docs = len(self.bm25_chunk_ids)
        self.bm25_avgdl = total_len / max(self.bm25_n_docs, 1)

    def _load_documents_catalog(self) -> None:
        docs_stats = self.chunk_stats.get("documents", [])
        stats_by_doc_id = {d.get("doc_id"): d for d in docs_stats if d.get("doc_id")}

        # Build comprehensive catalog from chunks_by_doc + chunk_stats.json
        seen_doc_ids: set[str] = set()
        for doc_id, chunk_list in self.chunks_by_doc.items():
            seen_doc_ids.add(doc_id)
            first = chunk_list[0]
            source_path = first.get("source_path") or ""
            cat_folder, lang_code = parse_category_and_lang(source_path)
            cat_short, _ = CATEGORY_MAP.get(cat_folder, ("BK", cat_folder))
            st = stats_by_doc_id.get(doc_id, {})

            rel_dir = Path(source_path).parent
            mineru_doc_dir = MINERU_DIR / rel_dir
            md_candidates = list(mineru_doc_dir.glob("*.md")) if mineru_doc_dir.exists() else []
            md_path = str(md_candidates[0].relative_to(MINERU_DIR.parent.parent)).replace("\\", "/") if md_candidates else ""
            sc_path = f"data/mineru/{source_path}".replace("\\", "/")

            # Try locating raw PDF
            raw_pdf_rel = ""
            raw_file_size = 0
            raw_cat_dir = RAW_DIR / rel_dir.parent
            if raw_cat_dir.exists():
                for cand in raw_cat_dir.glob("*.pdf"):
                    if cand.stem == rel_dir.name:
                        raw_pdf_rel = str(cand.relative_to(RAW_DIR.parent.parent)).replace("\\", "/")
                        raw_file_size = cand.stat().st_size
                        break
            if raw_file_size == 0 and (mineru_doc_dir / "structured_content.json").exists():
                raw_file_size = (mineru_doc_dir / "structured_content.json").stat().st_size

            max_page = max((c.get("page_end", 0) for c in chunk_list), default=0) + 1
            page_count = int(st.get("page_count") or max_page)

            uni_tag = None
            if cat_folder == "09_tai-lieu-dai-hoc-quoc-te":
                parts = source_path.replace("\\", "/").split("/")
                if len(parts) >= 2:
                    uni_tag = parts[1].upper()

            doc_obj = {
                "id": doc_id,
                "fileName": f"{rel_dir.name}.pdf",
                "title": first.get("document_title") or rel_dir.name,
                "category": cat_short,
                "categoryFolder": cat_folder,
                "language": "VI" if lang_code == "vi" else "EN",
                "universityTag": uni_tag,
                "filePath": raw_pdf_rel or f"data/01_raw/{rel_dir.as_posix()}.pdf",
                "markdownPath": md_path,
                "structuredJsonPath": sc_path,
                "pageCount": page_count,
                "chunkCount": len(chunk_list),
                "fileSizeBytes": raw_file_size,
                "status": "COMPLETED",
                "createdAt": "2026-10-15T08:30:00Z",
                "updatedAt": "2026-12-01T00:00:00Z",
            }
            self.documents_list.append(doc_obj)
            self.documents_by_id[doc_id] = doc_obj

        self.documents_list.sort(key=lambda d: d["id"])

    def _load_gold_items(self) -> None:
        if not GOLD_DIR.exists():
            return
        for p in sorted(GOLD_DIR.glob("*.jsonl")):
            with p.open("r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                        item["_source_gold_file"] = p.name
                        self.gold_items.append(item)
                    except Exception:
                        pass

    def _maybe_load_qwen_encoder(self) -> None:
        if ENABLE_QWEN_ENCODER == "false":
            self.qwen_encoder_status = "disabled_by_env"
            return

        hf_cache_dir = Path.home() / ".cache" / "huggingface" / "hub" / f"models--{QWEN_MODEL_ID.replace('/', '--')}"
        is_cached = hf_cache_dir.exists()
        if ENABLE_QWEN_ENCODER == "auto" and not is_cached:
            self.qwen_encoder_status = "not_cached_using_chroma_bm25_hybrid"
            return

        self.load_qwen_encoder_sync()

    def load_qwen_encoder_sync(self) -> bool:
        if self.qwen_encoder_ready:
            return True
        try:
            import torch
            from transformers import AutoModel, AutoTokenizer

            self.qwen_tokenizer = AutoTokenizer.from_pretrained(QWEN_MODEL_ID, padding_side="left")
            self.qwen_model = AutoModel.from_pretrained(QWEN_MODEL_ID)
            self.qwen_model.eval()
            if torch.cuda.is_available():
                self.qwen_model = self.qwen_model.to("cuda")
            self.qwen_encoder_ready = True
            self.qwen_encoder_status = "loaded"
            return True
        except Exception as exc:
            self.qwen_encoder_status = f"load_failed: {exc}"
            return False

    def encode_query_qwen3(self, query: str) -> list[float] | None:
        if not self.qwen_encoder_ready or self.qwen_model is None or self.qwen_tokenizer is None:
            return None
        import torch
        import torch.nn.functional as F

        prompt = f"{QWEN_QUERY_INSTRUCTION}{query}"
        device = next(self.qwen_model.parameters()).device
        inputs = self.qwen_tokenizer(
            [prompt],
            max_length=512,
            padding=True,
            truncation=True,
            return_tensors="pt",
        ).to(device)
        with torch.no_grad():
            out = self.qwen_model(**inputs)
            attn = inputs["attention_mask"]
            left_padding = bool((attn[:, -1].sum() == attn.shape[0]).item())
            if left_padding:
                emb = out.last_hidden_state[:, -1]
            else:
                seq_lens = attn.sum(dim=1) - 1
                emb = out.last_hidden_state[torch.arange(emb.shape[0], device=device), seq_lens]
            emb = F.normalize(emb.float(), p=2, dim=-1)
        return emb[0].cpu().tolist()

    def bm25_search(
        self,
        query: str,
        top_k: int = 30,
        allowed_categories: set[str] | None = None,
        language_filter: str | None = None,
    ) -> list[tuple[str, float]]:
        expanded = expand_query_bilingual(query)
        q_tokens = tokenize(expanded)
        if not q_tokens:
            return []

        scores: dict[int, float] = defaultdict(float)
        n = self.bm25_n_docs
        k1 = 1.5
        b = 0.75
        avgdl = self.bm25_avgdl

        for term in set(q_tokens):
            plist = self.bm25_postings.get(term)
            if not plist:
                continue
            df = len(plist)
            idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
            for doc_idx, tf in plist:
                dl = self.bm25_doc_len[doc_idx]
                denom = tf + k1 * (1.0 - b + b * dl / avgdl)
                scores[doc_idx] += idf * (tf * (k1 + 1.0)) / denom

        if not scores:
            return []

        ranked = sorted(scores.items(), key=lambda x: -x[1])
        results: list[tuple[str, float]] = []
        for doc_idx, score in ranked:
            cid = self.bm25_chunk_ids[doc_idx]
            chunk = self.chunks_by_id[cid]
            cat, lang = parse_category_and_lang(chunk.get("source_path", ""))
            if allowed_categories and cat not in allowed_categories:
                continue
            if language_filter and lang != language_filter.lower():
                continue
            results.append((cid, score))
            if len(results) >= top_k:
                break
        return results

    def chroma_dense_search(
        self,
        query: str,
        top_k: int = 30,
        allowed_categories: set[str] | None = None,
    ) -> list[tuple[str, float]]:
        if self.text_collection is None or self.get_chroma_text_count() == 0:
            return []
        q_vec = self.encode_query_qwen3(query)
        if q_vec is None:
            return []

        where_clause: dict[str, Any] | None = None
        if allowed_categories:
            cats = sorted(allowed_categories)
            where_clause = {"category": cats[0]} if len(cats) == 1 else {"category": {"$in": cats}}

        res = self.text_collection.query(
            query_embeddings=[q_vec],
            n_results=top_k,
            where=where_clause,
            include=["distances"],
        )
        ids = (res.get("ids") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        # Chroma cosine distance = 1 - cosine_similarity
        return [(cid, max(0.0, min(1.0, 1.0 - float(d)))) for cid, d in zip(ids, dists)]

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        knowledge_scope: str | None = None,
        use_parent_context: bool = True,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        allowed_cats = scope_to_categories(knowledge_scope)
        language_filter = "vi" if knowledge_scope == "VI_TEXTBOOKS" else None

        dense_hits = self.chroma_dense_search(query, top_k=max(top_k * 4, 25), allowed_categories=allowed_cats)
        bm25_hits = self.bm25_search(
            query,
            top_k=max(top_k * 4, 25),
            allowed_categories=allowed_cats,
            language_filter=language_filter if not dense_hits else None,
        )

        rrf_scores: dict[str, float] = defaultdict(float)
        sim_scores: dict[str, float] = {}
        k_rrf = 60.0

        for rank, (cid, sim) in enumerate(dense_hits, start=1):
            rrf_scores[cid] += 1.2 / (k_rrf + rank)
            sim_scores[cid] = sim

        max_bm25 = bm25_hits[0][1] if bm25_hits else 1.0
        for rank, (cid, b_score) in enumerate(bm25_hits, start=1):
            chunk_obj = self.chunks_by_id.get(cid) or {}
            tc = int(chunk_obj.get("token_count", 0))
            # Penalize ultra-short title/heading-only stubs (< 35 tokens) so rich explanatory passages rank first
            length_weight = 0.35 if tc < 35 else (0.75 if tc < 80 else 1.0)
            rrf_scores[cid] += length_weight / (k_rrf + rank)
            if cid not in sim_scores:
                # Normalize BM25 score into an intuitive [0.55, 0.96] similarity indicator
                norm_bm25 = 0.55 + 0.41 * (b_score / max(max_bm25, 1e-6))
                sim_scores[cid] = round(min(0.98, norm_bm25), 4)

        top_cids = [cid for cid, _ in sorted(rrf_scores.items(), key=lambda x: -x[1])[:top_k]]

        # Cross-verify payload from ChromaDB when available
        chroma_meta_map: dict[str, dict[str, Any]] = {}
        if self.text_collection is not None and top_cids:
            try:
                got = self.text_collection.get(ids=top_cids, include=["metadatas", "documents"])
                for cid, md, doc_txt in zip(
                    got.get("ids") or [],
                    got.get("metadatas") or [],
                    got.get("documents") or [],
                ):
                    chroma_meta_map[cid] = {"metadata": md or {}, "document": doc_txt or ""}
            except Exception:
                pass

        items: list[dict[str, Any]] = []
        for rank, cid in enumerate(top_cids, start=1):
            chunk = self.chunks_by_id.get(cid)
            if not chunk:
                continue
            parent = self.parents_by_id.get(chunk.get("parent_id", "")) if use_parent_context else None
            cm = chroma_meta_map.get(cid)
            content_text = (cm["document"] if cm and cm.get("document") else chunk.get("text")) or ""

            items.append(
                {
                    "rank": rank,
                    "chunkId": cid,
                    "parentId": chunk.get("parent_id"),
                    "documentId": chunk.get("doc_id"),
                    "documentTitle": chunk.get("document_title") or chunk.get("doc_id"),
                    "pageNumber": int(chunk.get("page_start", 0)) + 1,
                    "pageStart": int(chunk.get("page_start", 0)) + 1,
                    "pageEnd": int(chunk.get("page_end", 0)) + 1,
                    "sectionPath": chunk.get("section_path") or [],
                    "tokenCount": int(chunk.get("token_count", 0)),
                    "hasTable": bool(chunk.get("has_table", False)),
                    "hasEquation": bool(chunk.get("has_equation", False)),
                    "hasImage": bool(chunk.get("has_image", False)),
                    "imageRefs": [img.get("path", "") for img in (chunk.get("images") or []) if img.get("path")],
                    "similarityScore": float(sim_scores.get(cid, 0.75)),
                    "content": content_text,
                    "parentContent": (parent.get("text") if parent else content_text),
                    "sourcePath": chunk.get("source_path") or "",
                    "inChroma": bool(cm),
                }
            )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        mode = "chroma_qwen3_hybrid_rrf" if dense_hits else "chroma_metadata_bm25_hybrid"
        return {
            "query": query,
            "mode": mode,
            "executionTimeMs": elapsed_ms,
            "chromaTextCount": self.get_chroma_text_count(),
            "results": items,
        }

    def retrieve_images(
        self,
        query: str,
        text_items: list[dict[str, Any]] | None = None,
        top_k: int = 4,
        allowed_categories: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve relevant academic figures/diagrams from retrieved chunks and rag_image_semantic_qwen3."""
        found: list[dict[str, Any]] = []
        seen_paths: set[str] = set()

        def _append_image(
            rel_path: str,
            doc_title: str,
            page: int,
            caption: str = "",
            chunk_id: str = "",
            section_path: str = "",
            score: float = 0.85,
        ) -> None:
            clean_rel = (rel_path or "").replace("\\", "/").lstrip("/")
            if not clean_rel or clean_rel in seen_paths:
                return
            full_path = MINERU_DIR / clean_rel
            if not full_path.exists() or not full_path.is_file():
                return
            seen_paths.add(clean_rel)
            found.append(
                {
                    "url": f"/api/v1/mineru-files/{clean_rel}",
                    "documentTitle": doc_title,
                    "pageNumber": int(page or 1),
                    "caption": caption,
                    "chunkId": chunk_id,
                    "sectionPath": section_path,
                    "similarityScore": round(float(score), 4),
                }
            )

        # 1. Collect figures embedded inside top retrieved text chunks (guaranteed grounded to text citations)
        top_chunk_ids: list[str] = []
        for item in text_items or []:
            cid = item.get("chunkId") or ""
            if cid:
                top_chunk_ids.append(cid)
            src_path = (item.get("sourcePath") or "").replace("\\", "/")
            doc_dir = str(Path(src_path).parent).replace("\\", "/") if src_path else ""
            if doc_dir == ".":
                doc_dir = ""
            sec_str = " > ".join(item.get("sectionPath") or [])
            for img_ref in item.get("imageRefs") or []:
                rel = f"{doc_dir}/{img_ref.lstrip('/')}" if doc_dir else img_ref.lstrip("/")
                _append_image(
                    rel_path=rel,
                    doc_title=item.get("documentTitle") or "",
                    page=int(item.get("pageNumber") or 1),
                    chunk_id=cid,
                    section_path=sec_str,
                    score=float(item.get("similarityScore") or 0.82),
                )
                if len(found) >= top_k:
                    return found

        # 2. Query ChromaDB image collection if Qwen3 encoder is available, or match top_chunk_ids metadata
        if self.image_collection is not None and self.get_chroma_image_count() > 0:
            try:
                if top_chunk_ids and len(found) < top_k:
                    got = self.image_collection.get(
                        where={"chunk_id": {"$in": top_chunk_ids[:8]}},
                        include=["metadatas"],
                    )
                    for md in got.get("metadatas") or []:
                        if not md:
                            continue
                        _append_image(
                            rel_path=str(md.get("image_rel_path") or ""),
                            doc_title=str(md.get("document_title") or ""),
                            page=int(md.get("page") or 1),
                            caption=str(md.get("caption") or ""),
                            chunk_id=str(md.get("chunk_id") or ""),
                            section_path=str(md.get("section_path") or ""),
                            score=0.84,
                        )
                        if len(found) >= top_k:
                            return found

                q_vec = self.encode_query_qwen3(query)
                if q_vec is not None and len(found) < top_k:
                    where_clause: dict[str, Any] | None = None
                    if allowed_categories:
                        cats = sorted(allowed_categories)
                        where_clause = {"category": cats[0]} if len(cats) == 1 else {"category": {"$in": cats}}
                    res = self.image_collection.query(
                        query_embeddings=[q_vec],
                        n_results=max(top_k * 2, 6),
                        where=where_clause,
                        include=["metadatas", "distances"],
                    )
                    mds = (res.get("metadatas") or [[]])[0]
                    dists = (res.get("distances") or [[]])[0]
                    for md, dist in zip(mds, dists):
                        if not md:
                            continue
                        sim = max(0.0, min(1.0, 1.0 - float(dist)))
                        if sim < 0.35:
                            continue
                        _append_image(
                            rel_path=str(md.get("image_rel_path") or ""),
                            doc_title=str(md.get("document_title") or ""),
                            page=int(md.get("page") or 1),
                            caption=str(md.get("caption") or ""),
                            chunk_id=str(md.get("chunk_id") or ""),
                            section_path=str(md.get("section_path") or ""),
                            score=sim,
                        )
                        if len(found) >= top_k:
                            break
            except Exception:
                pass

        return found[:top_k]

    def _build_synthesis_prompts(
        self,
        query: str,
        retrieved_items: list[dict[str, Any]],
        conversation_history: list[dict[str, Any]] | None = None,
        extra_context: str = "",
        persona: str = "academic",
    ) -> tuple[str, str]:
        context_blocks = []
        for idx, item in enumerate(retrieved_items[:4], start=1):
            sec = " > ".join(item.get("sectionPath") or [])
            snippet = (item.get("parentContent") or item.get("content") or "")[:1600]
            context_blocks.append(
                f"[{idx}] Tài liệu: {item['documentTitle']} (Trang {item['pageNumber']})\n"
                f"Mục: {sec}\nNội dung:\n{snippet}"
            )
        context_text = "\n\n---\n\n".join(context_blocks)

        history_lines: list[str] = []
        for turn in (conversation_history or [])[-6:]:
            role = "Người dùng" if turn.get("sender") == "user" or turn.get("role") == "user" else "Trợ lý"
            txt = str(turn.get("content") or "").strip()[:500]
            if txt:
                history_lines.append(f"- {role}: {txt}")
        history_block = "\n".join(history_lines)

        if persona == "socratic":
            role_instruction = (
                "Bạn là Trợ giảng AI theo phương pháp gợi mở Socratic (giống AI Coding Tutor). "
                "Hãy phân tích vấn đề rõ ràng, giải thích bản chất cốt lõi kèm trích dẫn giáo trình [1], [2], "
                "chỉ ra lỗi/điểm mấu chốt nếu người dùng gửi ảnh hoặc file code/bài tập, "
                "và đặt 1-2 câu hỏi gợi mở cuối bài để người học tự tư duy bước tiếp theo."
            )
        else:
            role_instruction = (
                "Bạn là Trợ lý Tri thức AI học thuật đa phương thức. Hãy trả lời chính xác dựa trên ngữ cảnh từ kho giáo trình/sách AI "
                "và dữ liệu đa phương thức (ảnh/file) người dùng đính kèm (nếu có). "
                "Trình bày rõ ràng bằng Markdown, bảo toàn công thức toán LaTeX ($...$ hoặc $$...$$), code block đúng ngôn ngữ, "
                "và trích dẫn nguồn giáo trình dạng [1], [2]. Nếu ngữ cảnh chưa đủ để khẳng định, hãy nói rõ giới hạn thay vì bịa đặt."
            )

        user_prompt_sections = []
        if history_block:
            user_prompt_sections.append(f"Lịch sử hội thoại gần đây:\n{history_block}")
        user_prompt_sections.append(f"Câu hỏi người dùng: {query or '(Phân tích nội dung ảnh / tài liệu đính kèm)'}")
        if extra_context.strip():
            user_prompt_sections.append(f"Nội dung từ file / ảnh người dùng đính kèm:\n{extra_context.strip()}")
        if context_text:
            user_prompt_sections.append(f"Ngữ cảnh truy xuất từ kho giáo trình RAG:\n{context_text}")
        return role_instruction, "\n\n".join(user_prompt_sections)

    def _build_anthropic_messages(
        self,
        full_user_prompt: str,
        inline_images: list[dict[str, str]] | None = None,
    ) -> list[dict[str, Any]]:
        content_blocks: list[dict[str, Any]] = []
        for img in (inline_images or [])[:4]:
            if img.get("base64Data") and img.get("mimeType"):
                content_blocks.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": img["mimeType"],
                            "data": img["base64Data"],
                        },
                    }
                )
        content_blocks.append({"type": "text", "text": full_user_prompt})
        return [{"role": "user", "content": content_blocks}]

    def _build_gemini_parts(
        self,
        role_instruction: str,
        full_user_prompt: str,
        inline_images: list[dict[str, str]] | None = None,
    ) -> list[dict[str, Any]]:
        parts: list[dict[str, Any]] = [{"text": f"{role_instruction}\n\n{full_user_prompt}"}]
        for img in (inline_images or [])[:4]:
            if img.get("base64Data") and img.get("mimeType"):
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": img["mimeType"],
                            "data": img["base64Data"],
                        }
                    }
                )
        return parts

    async def stream_synthesize_answer(
        self,
        query: str,
        retrieved_items: list[dict[str, Any]],
        conversation_history: list[dict[str, Any]] | None = None,
        extra_context: str = "",
        inline_images: list[dict[str, str]] | None = None,
        persona: str = "academic",
    ) -> AsyncIterator[str]:
        """Yield text chunks incrementally from Gemini/OpenAI/Ollama or smooth fallback."""
        has_multimodal_user_input = bool(extra_context.strip() or inline_images)
        if not retrieved_items and not has_multimodal_user_input:
            yield (
                "Tôi không tìm thấy đoạn tài liệu phù hợp trong kho tri thức AI để trả lời câu hỏi này. "
                "Vui lòng thử diễn đạt lại câu hỏi hoặc mở rộng phạm vi tra cứu sang **Toàn bộ tài liệu**."
            )
            return

        role_instruction, full_user_prompt = self._build_synthesis_prompts(
            query=query,
            retrieved_items=retrieved_items,
            conversation_history=conversation_history,
            extra_context=extra_context,
            persona=persona,
        )

        # 1. OpenAI-compatible SSE stream
        if OPENAI_API_KEY and not inline_images:
            emitted = False
            try:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    async with client.stream(
                        "POST",
                        f"{OPENAI_BASE_URL.rstrip('/')}/chat/completions",
                        headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                        json={
                            "model": OPENAI_MODEL,
                            "temperature": 0.2,
                            "stream": True,
                            "messages": [
                                {"role": "system", "content": role_instruction},
                                {"role": "user", "content": full_user_prompt},
                            ],
                        },
                    ) as resp:
                        if resp.status_code == 200:
                            async for line in resp.aiter_lines():
                                if not line.startswith("data:"):
                                    continue
                                data_str = line[5:].strip()
                                if data_str == "[DONE]":
                                    break
                                try:
                                    chunk = json.loads(data_str)
                                    delta = (chunk.get("choices") or [{}])[0].get("delta", {}).get("content")
                                    if delta:
                                        emitted = True
                                        yield delta
                                except Exception:
                                    continue
                if emitted:
                    return
            except Exception:
                if emitted:
                    return

        # 2. Anthropic-compatible Messages SSE stream (supports proxy gateways & inline images)
        if ANTHROPIC_API_KEY:
            emitted = False
            try:
                ant_url = ANTHROPIC_MESSAGES_URL
                ant_msgs = self._build_anthropic_messages(full_user_prompt, inline_images)
                async with httpx.AsyncClient(timeout=60.0) as client:
                    async with client.stream(
                        "POST",
                        ant_url,
                        headers={
                            "x-api-key": ANTHROPIC_API_KEY,
                            "anthropic-version": "2023-06-01",
                            "content-type": "application/json",
                        },
                        json={
                            "model": ANTHROPIC_MODEL,
                            "max_tokens": 2048,
                            "temperature": 0.2,
                            "system": role_instruction,
                            "messages": ant_msgs,
                            "stream": True,
                        },
                    ) as resp:
                        if resp.status_code == 200:
                            async for line in resp.aiter_lines():
                                if not line.startswith("data:"):
                                    continue
                                data_str = line[5:].strip()
                                if not data_str or data_str == "[DONE]":
                                    continue
                                try:
                                    chunk = json.loads(data_str)
                                    if chunk.get("type") == "content_block_delta":
                                        delta = chunk.get("delta") or {}
                                        if delta.get("type") == "text_delta" and delta.get("text"):
                                            emitted = True
                                            yield delta["text"]
                                except Exception:
                                    continue
                if emitted:
                    return
            except Exception:
                if emitted:
                    return

        # 3. Gemini REST SSE stream (text + inline images)
        if GEMINI_API_KEY:
            emitted = False
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:streamGenerateContent?alt=sse&key={GEMINI_API_KEY}"
                parts = self._build_gemini_parts(role_instruction, full_user_prompt, inline_images)
                async with httpx.AsyncClient(timeout=60.0) as client:
                    async with client.stream(
                        "POST",
                        url,
                        json={"contents": [{"role": "user", "parts": parts}]},
                    ) as resp:
                        if resp.status_code == 200:
                            async for line in resp.aiter_lines():
                                if not line.startswith("data:"):
                                    continue
                                data_str = line[5:].strip()
                                if not data_str or data_str == "[DONE]":
                                    continue
                                try:
                                    chunk = json.loads(data_str)
                                    cands = chunk.get("candidates") or []
                                    if not cands:
                                        continue
                                    cand_parts = cands[0].get("content", {}).get("parts") or []
                                    for p in cand_parts:
                                        txt = p.get("text")
                                        if txt:
                                            emitted = True
                                            yield txt
                                except Exception:
                                    continue
                if emitted:
                    return
            except Exception:
                if emitted:
                    return

        # 3. Ollama streaming
        if OLLAMA_BASE_URL:
            emitted = False
            try:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    async with client.stream(
                        "POST",
                        f"{OLLAMA_BASE_URL.rstrip('/')}/api/chat",
                        json={
                            "model": OLLAMA_MODEL,
                            "stream": True,
                            "messages": [
                                {"role": "system", "content": role_instruction},
                                {"role": "user", "content": full_user_prompt},
                            ],
                        },
                    ) as resp:
                        if resp.status_code == 200:
                            async for line in resp.aiter_lines():
                                if not line.strip():
                                    continue
                                try:
                                    chunk = json.loads(line)
                                    txt = chunk.get("message", {}).get("content")
                                    if txt:
                                        emitted = True
                                        yield txt
                                except Exception:
                                    continue
                if emitted:
                    return
            except Exception:
                if emitted:
                    return

        # 4. Fallback: compute non-streaming extractive answer and stream cleanly in small chunks
        fallback_text = await self.synthesize_answer(
            query=query,
            retrieved_items=retrieved_items,
            conversation_history=conversation_history,
            extra_context=extra_context,
            inline_images=inline_images,
            persona=persona,
        )
        words = re.findall(r"\S+\s*", fallback_text)
        buf = ""
        for idx, w in enumerate(words, start=1):
            buf += w
            if idx % 3 == 0:
                yield buf
                buf = ""
                await asyncio.sleep(0.015)
        if buf:
            yield buf

    async def synthesize_answer(
        self,
        query: str,
        retrieved_items: list[dict[str, Any]],
        conversation_history: list[dict[str, Any]] | None = None,
        extra_context: str = "",
        inline_images: list[dict[str, str]] | None = None,
        persona: str = "academic",
    ) -> str:
        has_multimodal_user_input = bool(extra_context.strip() or inline_images)
        if not retrieved_items and not has_multimodal_user_input:
            return (
                "Tôi không tìm thấy đoạn tài liệu phù hợp trong kho tri thức AI để trả lời câu hỏi này. "
                "Vui lòng thử diễn đạt lại câu hỏi hoặc mở rộng phạm vi tra cứu sang **Toàn bộ tài liệu**."
            )

        role_instruction, full_user_prompt = self._build_synthesis_prompts(
            query=query,
            retrieved_items=retrieved_items,
            conversation_history=conversation_history,
            extra_context=extra_context,
            persona=persona,
        )

        # 1. Try OpenAI-compatible API if configured
        if OPENAI_API_KEY and not inline_images:
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    resp = await client.post(
                        f"{OPENAI_BASE_URL.rstrip('/')}/chat/completions",
                        headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                        json={
                            "model": OPENAI_MODEL,
                            "temperature": 0.2,
                            "messages": [
                                {"role": "system", "content": role_instruction},
                                {"role": "user", "content": full_user_prompt},
                            ],
                        },
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        return data["choices"][0]["message"]["content"]
            except Exception:
                pass

        # 2. Try Anthropic-compatible Messages API (including gwai.cloud & inline images)
        if ANTHROPIC_API_KEY:
            try:
                ant_url = ANTHROPIC_MESSAGES_URL
                ant_msgs = self._build_anthropic_messages(full_user_prompt, inline_images)
                async with httpx.AsyncClient(timeout=45.0) as client:
                    resp = await client.post(
                        ant_url,
                        headers={
                            "x-api-key": ANTHROPIC_API_KEY,
                            "anthropic-version": "2023-06-01",
                            "content-type": "application/json",
                        },
                        json={
                            "model": ANTHROPIC_MODEL,
                            "max_tokens": 2048,
                            "temperature": 0.2,
                            "system": role_instruction,
                            "messages": ant_msgs,
                        },
                    )
                    if resp.status_code == 200:
                        blocks = resp.json().get("content") or []
                        txt = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text" and b.get("text")).strip()
                        if txt:
                            return txt
            except Exception:
                pass

        # 3. Try Gemini REST API if configured (natively multimodal: text + inline images!)
        if GEMINI_API_KEY:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
                parts = self._build_gemini_parts(role_instruction, full_user_prompt, inline_images)
                async with httpx.AsyncClient(timeout=45.0) as client:
                    resp = await client.post(
                        url,
                        json={
                            "contents": [
                                {
                                    "role": "user",
                                    "parts": parts,
                                }
                            ]
                        },
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        cands = data.get("candidates") or []
                        if cands:
                            cand_parts = cands[0].get("content", {}).get("parts") or []
                            txt = "\n".join(p.get("text", "") for p in cand_parts if p.get("text")).strip()
                            if txt:
                                return txt
            except Exception:
                pass

        # 3. Try local Ollama if configured
        if OLLAMA_BASE_URL:
            try:
                async with httpx.AsyncClient(timeout=45.0) as client:
                    resp = await client.post(
                        f"{OLLAMA_BASE_URL.rstrip('/')}/api/chat",
                        json={
                            "model": OLLAMA_MODEL,
                            "stream": False,
                            "messages": [
                                {"role": "system", "content": role_instruction},
                                {"role": "user", "content": full_user_prompt},
                            ],
                        },
                    )
                    if resp.status_code == 200:
                        return resp.json()["message"]["content"]
            except Exception:
                pass

        if not retrieved_items and extra_context.strip():
            return (
                "Mình đã tiếp nhận nội dung đính kèm của bạn nhưng hiện không kết nối được LLM để tổng hợp sâu.\n\n"
                f"**Bản trích xuất nhanh:**\n{extra_context.strip()[:1500]}"
            )

        # 4. Smart Extractive Academic Synthesis (when no LLM key is set)
        def _clean_text(raw: str) -> str:
            txt = re.sub(r"</?(?:sup|sub|u|strong|em|b|i|br)\s*/?>", "", raw)
            txt = re.sub(r"<a\b[^>]*>(.*?)</a>", r"\1", txt, flags=re.IGNORECASE)
            txt = re.sub(r"Image caption:[^\n]*", "", txt)
            txt = re.sub(r"Image notes:[^\n]*", "", txt)
            txt = re.sub(r"^#{1,6}\s+", "", txt, flags=re.MULTILINE)
            txt = re.sub(r"\n{2,}", "\n", txt).strip()
            return txt

        q_expanded_tokens = set(tokenize(expand_query_bilingual(query)))
        q_raw_tokens = set(tokenize(query))
        is_definition_q = any(cue in query.lower() for cue in ("là gì", "la gi", "what is", "định nghĩa", "khái niệm"))

        def_cues = (
            "là một", "là lĩnh vực", "là ngành", "là quá trình", "là thuật toán", "là giải thuật",
            "là sự nghiên cứu", "trí tuệ nhân tạo là", "ai là", "được định nghĩa", "được hiểu là",
            "is a ", "is an ", "is the ", "is defined as", "refers to", "consists of", "is the study of",
        )

        scored_sentences: list[tuple[float, int, str, str]] = []
        seen_sents: set[str] = set()
        for src_idx, item in enumerate(retrieved_items[:4], start=1):
            raw_body = _clean_text(item.get("parentContent") or item.get("content") or "")
            # Split into sentences/meaningful lines
            candidates = re.split(r"(?<=[.!?])\s+|\n+", raw_body)
            for sent in candidates:
                s = sent.strip(" -•*\t")
                if len(s) < 35 or len(s) > 420:
                    continue
                s_norm = s.lower()
                if s_norm in seen_sents:
                    continue
                # Skip bibliographic / figure noise lines
                if s_norm.startswith(("http", "fig.", "figure ", "table ", "xem hình", "nguồn:")):
                    continue
                s_toks = set(tokenize(s))
                if not s_toks:
                    continue
                overlap_raw = len(q_raw_tokens & s_toks)
                overlap_exp = len(q_expanded_tokens & s_toks)
                score = overlap_raw * 2.0 + overlap_exp * 1.0 + item["similarityScore"]
                if is_definition_q and any(dc in s_norm for dc in def_cues):
                    score += 3.0
                if "$" in s or "=" in s:
                    score += 0.6
                if overlap_exp > 0 or overlap_raw > 0:
                    seen_sents.add(s_norm)
                    scored_sentences.append((score, src_idx, s, item["documentTitle"]))

        scored_sentences.sort(key=lambda x: -x[0])

        if scored_sentences:
            lead_score, lead_idx, lead_sent, lead_doc = scored_sentences[0]
            answer_lines = [f"{lead_sent} **[{lead_idx}]**"]
            supporting = scored_sentences[1:4]
            if supporting:
                answer_lines.append("")
                answer_lines.append("**Các ý chính bổ sung từ tài liệu:**")
                for _, s_idx, s_txt, _ in supporting:
                    answer_lines.append(f"- {s_txt} **[{s_idx}]**")
            answer_lines.append("")
            answer_lines.append(
                "*(Chế độ trích xuất tổng hợp nội bộ — để AI diễn giải tự nhiên như ChatGPT/Gemini, hãy thêm `GEMINI_API_KEY` hoặc `OPENAI_API_KEY` vào file `.env`)*"
            )
            return "\n".join(answer_lines)

        # Fallback if sentences couldn't be cleanly split
        top1 = retrieved_items[0]
        cleaned1 = _clean_text(top1.get("parentContent") or top1.get("content") or "")[:600]
        return f"Dựa trên **{top1['documentTitle']}** (Trang {top1['pageNumber']}) **[1]**:\n\n{cleaned1}"

    @staticmethod
    def detect_conversational_reply(query: str) -> str | None:
        """Detect natural/conversational chitchat or meta-questions that do NOT need RAG retrieval."""
        raw = (query or "").strip()
        q = re.sub(r"[!?.,~…\"']+", " ", raw.lower())
        q = re.sub(r"\s+", " ", q).strip()
        if not q:
            return None

        # 1. Explicit conversational / meta patterns take priority (e.g. "bạn là ai" has Vietnamese "ai" = who)
        greetings = {
            "hello", "hi", "hey", "helo", "hế lô", "xin chao", "xin chào", "chao", "chào",
            "chao ban", "chào bạn", "chao ad", "chào ad", "alo", "yo", "sup",
            "good morning", "good afternoon", "good evening", "chào buổi sáng", "chào buổi tối",
        }
        if q in greetings or any(q.startswith(g + " ") and len(q.split()) <= 5 for g in greetings):
            return (
                "Xin chào! Mình là **Trợ lý Tri thức AI** tra cứu trực tiếp trên **380 tài liệu (82,604 chunks)** trong ChromaDB.\n\n"
                "Với các câu trò chuyện thông thường mình sẽ trao đổi trực tiếp, còn khi bạn hỏi kiến thức chuyên môn mình sẽ truy xuất RAG kèm trích dẫn sách & số trang. Bạn muốn tìm hiểu chủ đề AI nào hôm nay?"
            )

        wellbeing_patterns = (
            "khỏe không", "khoe khong", "khoẻ không", "bạn khỏe", "ban khoe", "có khỏe",
            "dạo này sao", "sao rồi", "bạn thế nào", "ban the nao", "hôm nay thế nào", "hom nay the nao",
            "ổn không", "on khong", "ăn cơm chưa", "an com chua",
            "bạn đang làm gì", "đang làm gì đó", "làm gì đấy", "how are you", "how r u", "how do you do",
            "what are you doing", "whats up", "what s up", "how is it going",
        )
        if any(p in q for p in wellbeing_patterns):
            return (
                "Mình vẫn hoạt động rất ổn định và sẵn sàng hỗ trợ bạn! Hiện kho **ChromaDB (82,604 chunks)** đang trực tuyến.\n\n"
                "Khi nào bạn cần tra cứu giải thuật, công thức hay kiến thức môn Trí tuệ Nhân tạo, cứ đặt câu hỏi nhé!"
            )

        identity_patterns = (
            "bạn là ai", "ban la ai", "mày là ai", "bạn tên gì", "ban ten gi", "tên bạn là",
            "ai tạo ra bạn", "bạn làm được gì", "ban lam duoc gi", "chức năng của bạn",
            "hướng dẫn sử dụng", "giới thiệu về bạn", "giới thiệu bản thân",
            "who are you", "what is your name", "what can you do",
        )
        if q in {"help", "help me", "trợ giúp", "tro giup"} or any(p in q for p in identity_patterns):
            return (
                "Mình là **RAG Academic Assistant** của hệ thống `RAG-Dataset-Builder`.\n\n"
                "- **Kho tri thức:** 380 tài liệu học thuật (sách, giáo trình, bài báo, tài liệu Cornell/MIT/UC Berkeley/Maryland) đã được phân đoạn thành **82,604 child chunks** và nạp vào **ChromaDB**.\n"
                "- **Cách dùng:** Bạn chỉ cần hỏi bất kỳ chủ đề nào về AI (tiếng Việt hoặc tiếng Anh), mình sẽ truy xuất đúng đoạn giáo trình kèm số trang và chunk ID để bạn đối chiếu."
            )

        thanks_patterns = {
            "cam on", "cảm ơn", "cam on ban", "cảm ơn bạn", "thanks", "thank you", "thank", "ty",
            "tks", "ok", "oke", "okay", "okie", "tuyệt", "tuyệt vời", "hay quá", "giỏi quá",
            "được rồi", "duoc roi", "ừ", "uh", "vâng", "dạ", "good", "nice", "great", "cool",
        }
        if q in thanks_patterns or any(q.startswith(t + " ") for t in ("cảm ơn", "cam on", "thank")):
            return "Không có chi! Rất vui được hỗ trợ bạn. Nếu cần tra cứu thêm kiến thức AI nào khác cứ nhắn mình nhé!"

        bye_patterns = {"bye", "goodbye", "tạm biệt", "tam biet", "bái bai", "see you", "bai"}
        if q in bye_patterns or any(q.startswith(b + " ") for b in bye_patterns):
            return "Tạm biệt bạn! Hẹn gặp lại khi bạn cần ôn tập hoặc tra cứu tài liệu AI nhé."

        casual_chitchat_patterns = (
            "buồn quá", "chán quá", "mệt quá", "vui quá", "kể chuyện", "hát đi", "thời tiết",
            "mấy giờ", "trời mưa", "trời nắng", "đói quá", "ngủ ngon", "good night", "haha", "hehe", "hihi", "kkk",
        )
        if any(p in q for p in casual_chitchat_patterns):
            return (
                "Nghe có vẻ bạn đang cần thư giãn một chút! Mình luôn ở đây bất cứ lúc nào bạn muốn trò chuyện hoặc quay lại tra cứu kiến thức Trí tuệ Nhân tạo."
            )

        # 2. Academic / AI domain guard: avoid triggering chitchat fallback on technical queries
        ai_domain_markers = (
            "artificial intelligence", "trí tuệ", "tri tue", "thuật toán", "thuat toan", "giải thuật", "giai thuat",
            "algorithm", "rag", "llm", "chunk", "chromadb", "vector", "embedding", "token",
            "neural", "nơ-ron", "no ron", "deep learning", "machine learning", "học máy", "hoc may",
            "học sâu", "hoc sau", "học tăng cường", "hoc tang cuong", "reinforcement", "mdp",
            "markov", "bellman", "a*", "bfs", "dfs", "ucs", "minimax", "alpha-beta", "alpha beta",
            "csp", "ràng buộc", "rang buoc", "heuristic", "entropy", "information gain",
            "decision tree", "cây quyết định", "cay quyet dinh", "bayes", "bayesian",
            "transformer", "attention", "diffusion", "vae", "elbo", "rbm", "boltzmann",
            "contrastive", "phân kỳ", "phan ky", "gnn", "graph", "đồ thị", "do thi",
            "logic", "horn", "cnf", "prolog", "resolution", "planning", "lập kế hoạch",
            "gradient", "backpropagation", "cnn", "rnn", "lstm", "gan", "svm", "knn",
            "regression", "hồi quy", "classification", "phân loại", "clustering", "phân cụm",
            "agent", "tác tử", "tac tu", "utility", "rational", "hợp lý", "optimal", "tối ưu",
            "admissible", "consistent", "search", "tìm kiếm", "tim kiem", "pruning", "cắt tỉa",
            "robotics", "robot", "nlp", "computer vision", "thị giác", "xác suất", "probability",
            "overfitting", "regularization", "dropout", "loss", "hàm mất mát", "activation",
            "sigmoid", "relu", "softmax", "eigen", "matrix", "ma trận", "công thức", "định nghĩa",
        )
        has_uppercase_ai = bool(re.search(r"(?<![A-Za-z0-9])AI(?![A-Za-z0-9])", raw))
        has_ai_term = has_uppercase_ai or any(
            re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", q)
            if term.isascii()
            else term in q
            for term in ai_domain_markers
        )
        if has_ai_term:
            return None

        # Short conversational utterances (< 5 words) that aren't technical questions (no question words + no AI terms)
        tech_question_cues = (
            "là gì", "la gi", "như thế nào", "nhu the nao", "tại sao", "tai sao", "vì sao",
            "so sánh", "khác nhau", "cách", "quy trình", "điều kiện", "ứng dụng", "ví dụ",
            "what", "how", "why", "explain", "define", "compare", "difference", "when", "which",
        )
        if len(q.split()) <= 4 and not any(cue in q for cue in tech_question_cues):
            return (
                f"Mình nhận được tin nhắn *\"{raw}\"* của bạn. Với các câu trò chuyện tự nhiên mình sẽ không trích xuất tài liệu sách.\n\n"
                "Nếu bạn muốn mình **truy xuất RAG từ 380 giáo trình & tài liệu**, hãy thử hỏi cụ thể một khái niệm hoặc thuật toán AI nhé!"
            )

        return None

    # Keep backwards-compatible alias
    detect_greeting_reply = detect_conversational_reply

    def get_analytics_overview(self) -> dict[str, Any]:
        chunks_stat = self.chunk_stats.get("chunks", {})
        inp = self.chunk_stats.get("input", {})
        total_pages = sum(d["pageCount"] for d in self.documents_list)
        return {
            "totalDocuments": int(inp.get("document_count") or len(self.documents_list)),
            "totalPages": total_pages,
            "totalChunks": int(chunks_stat.get("child_count") or len(self.chunks_by_id)),
            "totalParents": int(chunks_stat.get("parent_count") or len(self.parents_by_id)),
            "totalMathFormulas": int(chunks_stat.get("with_equation") or 0),
            "totalTables": int(chunks_stat.get("with_table") or 0),
            "totalImages": int(chunks_stat.get("with_image") or 0),
            "chromaTextVectors": self.get_chroma_text_count(),
            "chromaImageVectors": self.get_chroma_image_count(),
        }

    def get_category_distribution(self) -> list[dict[str, Any]]:
        doc_counts: Counter[str] = Counter()
        chunk_counts: Counter[str] = Counter()
        for d in self.documents_list:
            cf = d["categoryFolder"]
            doc_counts[cf] += 1
            chunk_counts[cf] += d["chunkCount"]

        total_chunks = max(sum(chunk_counts.values()), 1)
        stats: list[dict[str, Any]] = []
        for cat_folder, (short_code, display_name) in CATEGORY_MAP.items():
            cc = chunk_counts.get(cat_folder, 0)
            dc = doc_counts.get(cat_folder, 0)
            stats.append(
                {
                    "category": short_code,
                    "categoryFolder": cat_folder,
                    "categoryName": display_name,
                    "documentCount": dc,
                    "chunkCount": cc,
                    "percentage": round((cc / total_chunks) * 100, 2),
                }
            )
        stats.sort(key=lambda x: -x["chunkCount"])
        return stats

    def get_chunk_size_histogram(self) -> list[dict[str, Any]]:
        buckets = [
            ("0 - 128", 0, 128, 0),
            ("129 - 256", 129, 256, 0),
            ("257 - 512", 257, 512, 0),
            ("513 - 800", 513, 800, 0),
            ("> 800", 801, 2048, 0),
        ]
        counts = [0] * len(buckets)
        for c in self.chunks_by_id.values():
            tc = int(c.get("token_count", 0))
            for idx, (_, lo, hi, _) in enumerate(buckets):
                if lo <= tc <= hi:
                    counts[idx] += 1
                    break
        return [
            {"rangeLabel": label, "minTokens": lo, "maxTokens": hi, "count": counts[idx]}
            for idx, (label, lo, hi, _) in enumerate(buckets)
        ]


rag_engine = RAGEngine()
