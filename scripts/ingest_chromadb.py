"""Ingest precomputed Qwen3-Embedding-0.6B vectors and chunk metadata into ChromaDB.

Collections created under data/chroma_db/:
1. rag_chunks_qwen3          (82,604 child chunks, 1024-dim cosine space)
2. rag_image_semantic_qwen3  (26,445 image/chart semantic descriptions, 1024-dim cosine space)

Crucial detail:
    qwen3_text_meta.jsonl was length-sorted on Kaggle before encoding, so its row
    order differs from data/chunked/chunks.jsonl. This script joins strictly by
    `chunk_id` so every vector aligns 100% with its exact chunk text & metadata.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import chromadb
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_PATH = ROOT / "data" / "chunked" / "chunks.jsonl"
QWEN_META_PATH = ROOT / "data" / "embeddings" / "qwen3_text" / "qwen3_text_meta.jsonl"
QWEN_VEC_PATH = ROOT / "data" / "embeddings" / "qwen3_text" / "qwen3_text_vectors.npy"
IMG_META_PATH = ROOT / "data" / "embeddings" / "image_semantic" / "image_semantic_meta.jsonl"
IMG_VEC_PATH = ROOT / "data" / "embeddings" / "image_semantic" / "image_semantic_vectors.npy"
CHROMA_DIR = ROOT / "data" / "chroma_db"

TEXT_COLLECTION = "rag_chunks_qwen3"
IMAGE_COLLECTION = "rag_image_semantic_qwen3"


def parse_category_and_lang(source_path: str) -> tuple[str, str]:
    parts = [p for p in (source_path or "").replace("\\", "/").split("/") if p]
    category = parts[0] if parts else "unknown"
    lang = "unknown"
    if len(parts) >= 2 and parts[1] in {"en", "vi"}:
        lang = parts[1]
    elif category.startswith("09_"):
        lang = "en"
    return category, lang


def load_chunks_map(path: Path) -> dict[str, dict[str, Any]]:
    t0 = time.perf_counter()
    chunks_map: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            chunks_map[row["chunk_id"]] = row
    print(f"Loaded {len(chunks_map):,} chunks from {path.name} in {time.perf_counter() - t0:.2f}s")
    return chunks_map


def build_image_doc_text(meta: dict[str, Any], chunk: dict[str, Any] | None) -> str:
    title = str(meta.get("document_title") or "").strip()
    sec = " > ".join(str(s).strip() for s in (meta.get("section_path") or []) if str(s).strip())
    kind = str(meta.get("kind") or "image").strip().capitalize()
    page = int(meta.get("page") or 1)
    caption = str(meta.get("caption") or "").strip()
    context = str((chunk or {}).get("text") or "").strip()

    lines = []
    if title:
        lines.append(f"Document: {title}")
    if sec:
        lines.append(f"Section: {sec}")
    lines.append(f"Visual Type: {kind} (Page {page})")
    if caption:
        lines.append(f"Caption: {caption}")
    if context:
        lines.append(f"Context:\n{context[:1200]}")
    return "\n".join(lines)


def ingest_text_chunks(
    client: chromadb.PersistentClient,
    chunks_map: dict[str, dict[str, Any]],
    batch_size: int = 2000,
    reset: bool = False,
) -> int:
    if reset:
        try:
            client.delete_collection(TEXT_COLLECTION)
        except Exception:
            pass

    collection = client.get_or_create_collection(
        name=TEXT_COLLECTION,
        metadata={"hnsw:space": "cosine", "model": "Qwen/Qwen3-Embedding-0.6B", "dim": 1024},
    )

    existing_count = collection.count()
    vectors = np.load(QWEN_VEC_PATH, mmap_mode="r")
    with QWEN_META_PATH.open("r", encoding="utf-8") as f:
        meta_rows = [json.loads(line) for line in f if line.strip()]

    assert len(meta_rows) == vectors.shape[0], (
        f"Metadata count ({len(meta_rows)}) != vector rows ({vectors.shape[0]})"
    )

    if existing_count == len(meta_rows) and not reset:
        print(f"[SKIP] Collection '{TEXT_COLLECTION}' already has {existing_count:,} vectors.")
        return existing_count

    if existing_count > 0 and existing_count != len(meta_rows):
        print(f"[RESUME/RESET] Incomplete count ({existing_count:,}/{len(meta_rows):,}); resetting '{TEXT_COLLECTION}'...")
        client.delete_collection(TEXT_COLLECTION)
        collection = client.create_collection(
            name=TEXT_COLLECTION,
            metadata={"hnsw:space": "cosine", "model": "Qwen/Qwen3-Embedding-0.6B", "dim": 1024},
        )

    t0 = time.perf_counter()
    total = len(meta_rows)
    for start in range(0, total, batch_size):
        end = min(start + batch_size, total)
        ids: list[str] = []
        docs: list[str] = []
        metas: list[dict[str, Any]] = []
        embs = vectors[start:end].tolist()

        for row in meta_rows[start:end]:
            cid = row["chunk_id"]
            chunk = chunks_map[cid]
            cat = row.get("category") or parse_category_and_lang(chunk.get("source_path", ""))[0]
            lang = row.get("language") or parse_category_and_lang(chunk.get("source_path", ""))[1]
            sec_list = chunk.get("section_path") or row.get("section_path") or []
            sec_str = " > ".join(str(s).strip() for s in sec_list if str(s).strip())[:500]

            ids.append(cid)
            docs.append(chunk.get("text") or "")
            metas.append(
                {
                    "chunk_id": cid,
                    "parent_id": str(chunk.get("parent_id") or row.get("parent_id") or ""),
                    "doc_id": str(chunk.get("doc_id") or row.get("doc_id") or ""),
                    "document_title": str(chunk.get("document_title") or row.get("document_title") or "")[:300],
                    "category": str(cat),
                    "language": str(lang),
                    "page_start": int(chunk.get("page_start", 0)),
                    "page_end": int(chunk.get("page_end", 0)),
                    "token_count": int(chunk.get("token_count", 0)),
                    "has_image": bool(chunk.get("has_image", False)),
                    "has_table": bool(chunk.get("has_table", False)),
                    "has_equation": bool(chunk.get("has_equation", False)),
                    "image_count": int(chunk.get("image_count", 0)),
                    "section_path": sec_str,
                    "source_path": str(chunk.get("source_path") or row.get("source_path") or ""),
                }
            )

        collection.add(ids=ids, embeddings=embs, documents=docs, metadatas=metas)
        if (end // batch_size) % 5 == 0 or end == total:
            elapsed = time.perf_counter() - t0
            print(f"  [{TEXT_COLLECTION}] {end:,}/{total:,} ({elapsed:.1f}s)")

    final_count = collection.count()
    print(f"[DONE] '{TEXT_COLLECTION}': {final_count:,} vectors ingested in {time.perf_counter() - t0:.1f}s")
    return final_count


def ingest_image_semantic(
    client: chromadb.PersistentClient,
    chunks_map: dict[str, dict[str, Any]],
    batch_size: int = 2000,
    reset: bool = False,
) -> int:
    if reset:
        try:
            client.delete_collection(IMAGE_COLLECTION)
        except Exception:
            pass

    collection = client.get_or_create_collection(
        name=IMAGE_COLLECTION,
        metadata={"hnsw:space": "cosine", "model": "Qwen/Qwen3-Embedding-0.6B", "dim": 1024},
    )

    existing_count = collection.count()
    vectors = np.load(IMG_VEC_PATH, mmap_mode="r")
    with IMG_META_PATH.open("r", encoding="utf-8") as f:
        meta_rows = [json.loads(line) for line in f if line.strip()]

    assert len(meta_rows) == vectors.shape[0], (
        f"Image metadata count ({len(meta_rows)}) != vector rows ({vectors.shape[0]})"
    )

    if existing_count == len(meta_rows) and not reset:
        print(f"[SKIP] Collection '{IMAGE_COLLECTION}' already has {existing_count:,} vectors.")
        return existing_count

    if existing_count > 0 and existing_count != len(meta_rows):
        print(f"[RESUME/RESET] Incomplete count ({existing_count:,}/{len(meta_rows):,}); resetting '{IMAGE_COLLECTION}'...")
        client.delete_collection(IMAGE_COLLECTION)
        collection = client.create_collection(
            name=IMAGE_COLLECTION,
            metadata={"hnsw:space": "cosine", "model": "Qwen/Qwen3-Embedding-0.6B", "dim": 1024},
        )

    t0 = time.perf_counter()
    total = len(meta_rows)
    for start in range(0, total, batch_size):
        end = min(start + batch_size, total)
        ids: list[str] = []
        docs: list[str] = []
        metas: list[dict[str, Any]] = []
        embs = vectors[start:end].tolist()

        for row in meta_rows[start:end]:
            iid = row["image_id"]
            cid = row["chunk_id"]
            chunk = chunks_map.get(cid)
            sec_list = row.get("section_path") or []
            sec_str = " > ".join(str(s).strip() for s in sec_list if str(s).strip())[:500]

            ids.append(iid)
            docs.append(build_image_doc_text(row, chunk))
            metas.append(
                {
                    "image_id": iid,
                    "chunk_id": str(cid),
                    "parent_id": str(row.get("parent_id") or ""),
                    "doc_id": str(row.get("doc_id") or ""),
                    "document_title": str(row.get("document_title") or "")[:300],
                    "category": str(row.get("category") or "unknown"),
                    "language": str(row.get("language") or "unknown"),
                    "page": int(row.get("page") or 1),
                    "kind": str(row.get("kind") or "image"),
                    "image_rel_path": str(row.get("image_rel_path") or ""),
                    "caption": str(row.get("caption") or "")[:500],
                    "section_path": sec_str,
                }
            )

        collection.add(ids=ids, embeddings=embs, documents=docs, metadatas=metas)
        if (end // batch_size) % 4 == 0 or end == total:
            elapsed = time.perf_counter() - t0
            print(f"  [{IMAGE_COLLECTION}] {end:,}/{total:,} ({elapsed:.1f}s)")

    final_count = collection.count()
    print(f"[DONE] '{IMAGE_COLLECTION}': {final_count:,} vectors ingested in {time.perf_counter() - t0:.1f}s")
    return final_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest precomputed Qwen3 embeddings into ChromaDB.")
    parser.add_argument("--batch-size", type=int, default=2000)
    parser.add_argument("--reset", action="store_true", help="Rebuild collections from scratch.")
    args = parser.parse_args()

    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))

    chunks_map = load_chunks_map(CHUNKS_PATH)
    n_text = ingest_text_chunks(client, chunks_map, batch_size=args.batch_size, reset=args.reset)
    n_img = ingest_image_semantic(client, chunks_map, batch_size=args.batch_size, reset=args.reset)

    print("=" * 60)
    print(f"ChromaDB ready at: {CHROMA_DIR}")
    print(f"  - {TEXT_COLLECTION}: {n_text:,} vectors")
    print(f"  - {IMAGE_COLLECTION}: {n_img:,} vectors")
    print("=" * 60)


if __name__ == "__main__":
    main()
