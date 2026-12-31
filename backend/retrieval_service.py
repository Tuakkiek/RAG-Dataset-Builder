"""Dense-only CH05 retrieval, with ranked read-only SQLite hydration."""
import asyncio
from dataclasses import asdict, dataclass, field
import json
import time

import numpy as np

from .embedding_provider import RetrievalError, format_query, normalized_vector
from .embedding_contract import api_identity
from .pilot_bundle import rows


@dataclass(frozen=True)
class RetrievalHit:
    rank: int
    vector_id: int
    chunk_id: str
    doc_id: str
    document_title: str
    text: str
    score: float
    token_count: int
    page_start: int  # Native zero-based child pages, unchanged.
    page_end: int
    section_path: list
    images: list

    def public(self):
        return asdict(self)


@dataclass
class RetrievalResult:
    results: list[RetrievalHit]
    images: list[dict]
    timings: dict
    top_k: int
    scope: str
    dataset_version: str
    score_type: str = "cosine_similarity"
    query_vector: object = field(default=None, repr=False)
    raw_embedding_norm: float | None = None
    embedding_usage: dict = field(default_factory=dict)
    embedding_attempts: int | None = None


SCOPES = {"ALL", "VI_TEXTBOOKS", "INTL_UNIVERSITIES", "PAPERS"}


def public_image(row, title):
    # No source_rel_path, object key, local filename or semantic internals.
    return dict(image_id=row["image_id"], doc_id=row["doc_id"], document_title=title,
        page_number=row["page_number"], source_index=row["source_index"],
        caption=row["caption"], kind=row["kind"], width=row["width"], height=row["height"],
        bbox=json.loads(row["bbox_json"]) if row["bbox_json"] else None)


class CH05RetrievalService:
    def __init__(self, bundle, provider):
        self.bundle, self.provider = bundle, provider
        self.cfg = bundle.manifest["retrieval"]
        expected_provider, expected_model = api_identity(self.cfg)
        if provider.name != "mock" and (provider.name != expected_provider or
                getattr(provider, "model", None) != expected_model or
                getattr(provider, "dimension", None) != self.cfg["dimension"] or
                expected_provider == "openrouter" and getattr(provider, "upstream", None) != self.cfg["upstream"]):
            raise RetrievalError("EMBEDDING_CONFIG_INVALID", "Embedding provider/model không khớp bundle.")
        self.mapping = tuple(r["chunk_id"] for r in rows(bundle.directory / "text_mapping.jsonl"))
        if len(self.mapping) != bundle.index.ntotal:
            raise RetrievalError("MAPPING_INVALID", "ID Mapping không khớp index.")
        self._scope_ids = {}
        with bundle.store.connect() as conn:
            for scope, condition in {
                "VI_TEXTBOOKS": "d.category IN ('01_sach','02_giao-trinh') AND d.language='vi'",
                "INTL_UNIVERSITIES": "d.category='09_tai-lieu-dai-hoc-quoc-te'",
                "PAPERS": "d.category IN ('03_bai-bao-khoa-hoc','05_bao-cao-ky-thuat')",
            }.items():
                self._scope_ids[scope] = frozenset(r[0] for r in conn.execute(
                    "SELECT c.vector_id FROM chunks c JOIN documents d ON d.doc_id=c.doc_id WHERE " + condition))
        # Small DEV pool; FAISS/SQLite work runs off the event loop.
        self._search_slots = asyncio.Semaphore(2)

    @staticmethod
    def validate_request(query, top_k, scope):
        if not isinstance(query, str) or not query.strip():
            raise RetrievalError("QUERY_EMPTY", "Câu hỏi không được để trống.", 422)
        if type(top_k) is not int or not 1 <= top_k <= 20:
            raise RetrievalError("TOP_K_INVALID", "Top-K phải từ 1 đến 20.", 422)
        if scope not in SCOPES:
            raise RetrievalError("SCOPE_INVALID", "Phạm vi tài liệu không hợp lệ.", 422)

    async def retrieve(self, query, top_k=None, scope="ALL"):
        top_k = self.cfg["top_k"] if top_k is None else top_k
        self.validate_request(query, top_k, scope)
        formatted = format_query(query, self.cfg)
        start = time.perf_counter()
        embedded = await self.provider.embed_with_details(formatted)
        vector = normalized_vector(embedded.vector, self.cfg["dimension"])
        embedding_ms = (time.perf_counter() - start) * 1000
        async with self._search_slots:
            hits, images, timings = await asyncio.to_thread(self.search_vector, vector, top_k, scope)
        timings.update(embedding_ms=embedding_ms, total_ms=(time.perf_counter()-start)*1000)
        return RetrievalResult(hits, images, timings, top_k, scope, self.bundle.manifest["dataset_version"],
                               query_vector=vector, raw_embedding_norm=embedded.raw_norm,
                               embedding_usage=embedded.usage,embedding_attempts=embedded.attempts)

    def search_vector(self, vector, top_k=10, scope="ALL"):
        self.validate_request("vector fixture", top_k, scope)
        vector = normalized_vector(vector, self.cfg["dimension"])
        import faiss
        faiss.omp_set_num_threads(1)
        start = time.perf_counter()
        # Same global tie resolution as research rank_query, including ties at k.
        scores, ids = self.bundle.index.search(vector.reshape(1, -1), self.bundle.index.ntotal)
        scores, ids = scores[0], ids[0]
        if (len(ids) != len(self.mapping) or not np.isfinite(scores).all() or
                np.any(ids < 0) or np.any(ids >= len(self.mapping)) or len(np.unique(ids)) != len(ids)):
            raise RetrievalError("FAISS_IDS_INVALID", "FAISS trả về ID/score không hợp lệ.")
        order = np.lexsort((ids, -scores))
        allowed = self._scope_ids.get(scope)
        selected = [int(ids[i]) for i in order if allowed is None or int(ids[i]) in allowed][:top_k]
        score_by_id = np.empty(len(ids), dtype=np.float32)
        score_by_id[ids] = scores
        faiss_ms = (time.perf_counter() - start)*1000
        start = time.perf_counter()
        hits, images, seen = [], [], set()
        try:
            with self.bundle.store.connect() as conn:
                placeholders = ",".join("?" for _ in selected)
                records = conn.execute(f"""SELECT c.*, d.title FROM chunks c
                    JOIN documents d ON c.doc_id=d.doc_id WHERE vector_id IN ({placeholders})""", selected).fetchall() if selected else []
                records = {r["vector_id"]: r for r in records}
                associated = {}
                if selected:
                    for row in conn.execute(f"""SELECT c.vector_id, i.* FROM chunks c
                        JOIN chunk_images ci ON ci.chunk_id=c.chunk_id
                        JOIN image_occurrences i ON i.image_id=ci.image_id
                        WHERE c.vector_id IN ({placeholders}) AND i.available=1
                        ORDER BY c.vector_id,i.page_number,i.source_index,i.image_id""", selected):
                        associated.setdefault(row["vector_id"], []).append(row)
                for rank, vector_id in enumerate(selected, 1):
                    row = records.get(vector_id)
                    if row is None or row["chunk_id"] != self.mapping[vector_id]:
                        raise RetrievalError("CHUNK_MAPPING_MISSING", "Chunk Store không khớp ID Mapping.")
                    chunk_images = []
                    for image in associated.get(vector_id, []):
                        if image["doc_id"] != row["doc_id"]:
                            raise RetrievalError("IMAGE_MAPPING_INVALID", "Liên kết ảnh không khớp tài liệu.")
                        item = public_image(image, row["title"])
                        chunk_images.append(item)
                        if item["image_id"] not in seen:
                            images.append(item)
                            seen.add(item["image_id"])
                    hits.append(RetrievalHit(rank, vector_id, row["chunk_id"], row["doc_id"], row["title"],
                        row["text"], float(score_by_id[vector_id]), row["token_count"], row["page_start"],
                        row["page_end"], json.loads(row["section_path_json"]), chunk_images))
        except RetrievalError:
            raise
        except Exception:
            raise RetrievalError("CHUNK_LOOKUP_FAILED", "Không đọc được Chunk Store.") from None
        return hits, images, dict(faiss_ms=faiss_ms, sqlite_ms=(time.perf_counter()-start)*1000)
