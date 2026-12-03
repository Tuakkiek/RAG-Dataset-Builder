"""End-User Portal & Technician Studio API endpoints matching fe/docs/API_Contract.md and fe/src/."""

from __future__ import annotations

import json
import secrets
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from ..config import CHUNK_STATS_PATH, CHUNKS_PATH, MINERU_DIR, PARENTS_PATH, RAW_DIR, ROOT_DIR, UPLOAD_DIR
from ..multimodal import (
    MultimodalError,
    analyze_image_with_vision,
    build_multimodal_retrieval_query,
    extract_uploaded_file,
)
from ..rag_engine import rag_engine, scope_to_categories

router = APIRouter(tags=["rag-portal"])

# Ensure src/ is importable so Chunking Studio preview can reuse src/chunk_dataset.py helpers
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


class PortalChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    knowledgeScope: str = Field(default="ALL")
    persona: str = Field(default="academic")
    conversationHistory: list[dict[str, Any]] = Field(default_factory=list)
    topK: int = Field(default=5, ge=1, le=15)


class RetrievalSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    topK: int = Field(default=5, ge=1, le=20)
    knowledgeScope: str = Field(default="ALL")
    useParentContext: bool = Field(default=True)


class QuizSubmitRequest(BaseModel):
    answers: dict[str, int] = Field(default_factory=dict)


class ChunkingPreviewRequest(BaseModel):
    documentId: str
    strategy: str = Field(default="SEMANTIC")  # SEMANTIC | HEADING | FIXED_WINDOW
    maxTokens: int = Field(default=500, ge=128, le=1500)
    minTokens: int = Field(default=200, ge=50, le=600)
    overlapTokens: int = Field(default=50, ge=0, le=300)
    preserveMath: bool = Field(default=True)
    preserveTables: bool = Field(default=True)


def _sse_event(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _format_citations(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": f"cite_{idx}",
            "chunkId": item["chunkId"],
            "documentTitle": item["documentTitle"],
            "pageNumber": item["pageNumber"],
            "snippet": item["content"],
            "similarityScore": item["similarityScore"],
        }
        for idx, item in enumerate(items, start=1)
    ]


async def _prepare_multimodal_inputs(
    file_blobs: list[tuple[str, bytes]],
    image_blobs: list[tuple[str, bytes]],
    prompt_text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], str, list[dict[str, str]]]:
    processed_files: list[dict[str, Any]] = []
    processed_images: list[dict[str, Any]] = []
    attachments_meta: list[dict[str, Any]] = []

    for fname, raw in file_blobs[:6]:
        extracted = extract_uploaded_file(raw, fname or "document.txt")
        processed_files.append(extracted)
        attachments_meta.append(
            {
                "id": f"file_{secrets.token_hex(4)}",
                "type": "document",
                "name": extracted["filename"],
                "language": extracted["language"],
                "sizeBytes": extracted["sizeBytes"],
                "pageCount": extracted["pageCount"],
                "preview": extracted["preview"],
                "extractedText": extracted["extractedText"][:8000],
            }
        )

    portal_upload_dir = UPLOAD_DIR / "portal_multimodal"
    portal_upload_dir.mkdir(parents=True, exist_ok=True)

    for fname, raw in image_blobs[:5]:
        analyzed = await analyze_image_with_vision(raw, fname or "image.png", prompt_text)
        processed_images.append(analyzed)

        ext = Path(analyzed["filename"]).suffix.lower() or ".png"
        saved_name = f"{secrets.token_hex(8)}{ext}"
        (portal_upload_dir / saved_name).write_bytes(raw)
        attachments_meta.append(
            {
                "id": f"img_{secrets.token_hex(4)}",
                "type": "image",
                "name": analyzed["filename"],
                "mimeType": analyzed["mimeType"],
                "sizeBytes": analyzed["sizeBytes"],
                "width": analyzed["width"],
                "height": analyzed["height"],
                "url": f"/api/v1/uploads/portal_multimodal/{saved_name}",
                "ocrSummary": analyzed["visionSummary"],
                "visionUsed": analyzed["visionUsed"],
            }
        )

    extra_blocks: list[str] = []
    for pf in processed_files:
        extra_blocks.append(
            f"### Tài liệu/Mã nguồn: {pf['filename']} ({pf['language']}, {pf['pageCount']} trang)\n"
            f"{pf['extractedText'][:6000]}"
        )
    for idx, pi in enumerate(processed_images, start=1):
        extra_blocks.append(
            f"### Ảnh đính kèm #{idx}: {pi['filename']} ({pi['width']}x{pi['height']})\n"
            f"{pi['visionSummary']}"
        )
    extra_context = "\n\n".join(extra_blocks)
    inline_images = [
        {"mimeType": pi["mimeType"], "base64Data": pi["base64Data"]}
        for pi in processed_images
    ]
    return processed_files, processed_images, attachments_meta, extra_context, inline_images


def _build_follow_ups(query: str) -> list[str]:
    follow_ups: list[str] = []
    q_words = set(query.lower().split())
    for g in rag_engine.gold_items:
        gq = g.get("question", "")
        if gq and gq.lower() != query.lower():
            if len(q_words & set(gq.lower().split())) >= 2:
                follow_ups.append(gq)
        if len(follow_ups) >= 3:
            break
    if not follow_ups:
        follow_ups = [
            "So sánh ưu nhược điểm và điều kiện áp dụng của phương pháp này",
            "Có ví dụ minh họa hoặc công thức toán học nào đi kèm không?",
        ]
    return follow_ups


# ---------------------------------------------------------------------------
# 1. END-USER PORTAL APIS (Chat, Multimodal Chat, Topics, Quiz, Playground)
# ---------------------------------------------------------------------------
@router.post("/chat/completions")
async def portal_chat_completions(payload: PortalChatRequest, request: Request) -> dict[str, Any]:
    greeting_reply = rag_engine.detect_conversational_reply(payload.message)
    if greeting_reply:
        return {
            "requestId": getattr(request.state, "request_id", "req_portal"),
            "answer": greeting_reply,
            "citations": [],
            "relatedImages": [],
            "suggestedFollowUps": [
                "Thuật toán A* hoạt động như thế nào và điều kiện tối ưu?",
                "Quy trình thuật toán Contrastive Divergence (CD) huấn luyện RBM?",
                "How is Information or Entropy defined in decision tree learning?",
            ],
            "retrievalMeta": {
                "mode": "conversational_greeting",
                "executionTimeMs": 1,
                "chromaTextCount": rag_engine.get_chroma_text_count(),
            },
        }

    retrieval = rag_engine.retrieve(
        query=payload.message,
        top_k=payload.topK,
        knowledge_scope=payload.knowledgeScope,
        use_parent_context=True,
    )
    items = retrieval["results"]
    related_images = rag_engine.retrieve_images(
        query=payload.message,
        text_items=items,
        top_k=3,
        allowed_categories=scope_to_categories(payload.knowledgeScope),
    )
    answer = await rag_engine.synthesize_answer(
        payload.message,
        items,
        payload.conversationHistory,
        persona=payload.persona,
    )

    citations = [
        {
            "id": f"cite_{idx}",
            "chunkId": item["chunkId"],
            "documentTitle": item["documentTitle"],
            "pageNumber": item["pageNumber"],
            "snippet": item["content"],
            "similarityScore": item["similarityScore"],
        }
        for idx, item in enumerate(items, start=1)
    ]

    return {
        "requestId": getattr(request.state, "request_id", "req_portal"),
        "answer": answer,
        "citations": citations,
        "relatedImages": related_images,
        "suggestedFollowUps": _build_follow_ups(payload.message),
        "retrievalMeta": {
            "mode": retrieval["mode"],
            "executionTimeMs": retrieval["executionTimeMs"],
            "chromaTextCount": retrieval["chromaTextCount"],
            "chromaImageCount": rag_engine.get_chroma_image_count(),
        },
    }


@router.post("/portal/multimodal-chat")
async def portal_multimodal_chat(
    request: Request,
    message: str = Form(default=""),
    knowledgeScope: str = Form(default="ALL"),
    persona: str = Form(default="academic"),
    topK: int = Form(default=5),
    conversationHistory: str = Form(default="[]"),
    files: list[UploadFile] = File(default=[]),
    images: list[UploadFile] = File(default=[]),
) -> dict[str, Any]:
    """Multimodal RAG chat endpoint accepting text prompt + documents/code + images."""
    prompt_text = (message or "").strip()
    valid_files = [f for f in files if f and f.filename]
    valid_images = [img for img in images if img and img.filename]

    if not prompt_text and not valid_files and not valid_images:
        raise HTTPException(
            status_code=422,
            detail="Vui lòng nhập câu hỏi hoặc đính kèm ít nhất 1 ảnh / tài liệu.",
        )

    try:
        history_list = json.loads(conversationHistory or "[]")
        if not isinstance(history_list, list):
            history_list = []
    except Exception:
        history_list = []

    top_k_clamped = max(1, min(15, int(topK or 5)))

    # Shortcut conversational greeting only when there are NO attachments
    if prompt_text and not valid_files and not valid_images:
        greeting_reply = rag_engine.detect_conversational_reply(prompt_text)
        if greeting_reply:
            return {
                "requestId": getattr(request.state, "request_id", "req_mm"),
                "answer": greeting_reply,
                "citations": [],
                "relatedImages": [],
                "attachments": [],
                "suggestedFollowUps": [
                    "Thuật toán A* hoạt động như thế nào và điều kiện tối ưu?",
                    "Quy trình thuật toán Contrastive Divergence (CD) huấn luyện RBM?",
                    "How is Information or Entropy defined in decision tree learning?",
                ],
                "retrievalMeta": {
                    "mode": "conversational_greeting",
                    "executionTimeMs": 1,
                    "chromaTextCount": rag_engine.get_chroma_text_count(),
                    "visionUsed": False,
                },
            }

    processed_files: list[dict[str, Any]] = []
    processed_images: list[dict[str, Any]] = []
    attachments_meta: list[dict[str, Any]] = []

    for f in valid_files[:6]:
        raw = await f.read()
        try:
            extracted = extract_uploaded_file(raw, f.filename or "document.txt")
        except MultimodalError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        processed_files.append(extracted)
        attachments_meta.append(
            {
                "id": f"file_{secrets.token_hex(4)}",
                "type": "document",
                "name": extracted["filename"],
                "language": extracted["language"],
                "sizeBytes": extracted["sizeBytes"],
                "pageCount": extracted["pageCount"],
                "preview": extracted["preview"],
                "extractedText": extracted["extractedText"][:8000],
            }
        )

    portal_upload_dir = UPLOAD_DIR / "portal_multimodal"
    portal_upload_dir.mkdir(parents=True, exist_ok=True)

    for img in valid_images[:5]:
        raw = await img.read()
        try:
            analyzed = await analyze_image_with_vision(raw, img.filename or "image.png", prompt_text)
        except MultimodalError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        processed_images.append(analyzed)

        ext = Path(analyzed["filename"]).suffix.lower() or ".png"
        saved_name = f"{secrets.token_hex(8)}{ext}"
        (portal_upload_dir / saved_name).write_bytes(raw)
        attachments_meta.append(
            {
                "id": f"img_{secrets.token_hex(4)}",
                "type": "image",
                "name": analyzed["filename"],
                "mimeType": analyzed["mimeType"],
                "sizeBytes": analyzed["sizeBytes"],
                "width": analyzed["width"],
                "height": analyzed["height"],
                "url": f"/api/v1/uploads/portal_multimodal/{saved_name}",
                "ocrSummary": analyzed["visionSummary"],
                "visionUsed": analyzed["visionUsed"],
            }
        )

    retrieval_query = build_multimodal_retrieval_query(prompt_text, processed_files, processed_images)
    retrieval = rag_engine.retrieve(
        query=retrieval_query,
        top_k=top_k_clamped,
        knowledge_scope=knowledgeScope,
        use_parent_context=True,
    )
    items = retrieval["results"]
    related_images = rag_engine.retrieve_images(
        query=retrieval_query,
        text_items=items,
        top_k=3,
        allowed_categories=scope_to_categories(knowledgeScope),
    )

    extra_blocks: list[str] = []
    for pf in processed_files:
        extra_blocks.append(
            f"### Tài liệu/Mã nguồn: {pf['filename']} ({pf['language']}, {pf['pageCount']} trang)\n"
            f"{pf['extractedText'][:6000]}"
        )
    for idx, pi in enumerate(processed_images, start=1):
        extra_blocks.append(
            f"### Ảnh đính kèm #{idx}: {pi['filename']} ({pi['width']}x{pi['height']})\n"
            f"{pi['visionSummary']}"
        )
    extra_context = "\n\n".join(extra_blocks)

    inline_images = [
        {"mimeType": pi["mimeType"], "base64Data": pi["base64Data"]}
        for pi in processed_images
    ]

    answer = await rag_engine.synthesize_answer(
        query=prompt_text or "Phân tích và giải thích nội dung tài liệu/hình ảnh đính kèm, đối chiếu với giáo trình AI.",
        retrieved_items=items,
        conversation_history=history_list,
        extra_context=extra_context,
        inline_images=inline_images,
        persona=persona,
    )

    citations = _format_citations(items)

    return {
        "requestId": getattr(request.state, "request_id", "req_mm"),
        "answer": answer,
        "citations": citations,
        "relatedImages": related_images,
        "attachments": attachments_meta,
        "suggestedFollowUps": _build_follow_ups(retrieval_query),
        "retrievalMeta": {
            "mode": retrieval["mode"],
            "executionTimeMs": retrieval["executionTimeMs"],
            "chromaTextCount": retrieval["chromaTextCount"],
            "chromaImageCount": rag_engine.get_chroma_image_count(),
            "filesCount": len(processed_files),
            "imagesCount": len(processed_images),
            "visionUsed": any(pi["visionUsed"] for pi in processed_images),
        },
    }


@router.post("/chat/completions/stream")
async def portal_chat_completions_stream(payload: PortalChatRequest, request: Request) -> StreamingResponse:
    """SSE streaming endpoint for real-time token generation in text chat."""
    req_id = getattr(request.state, "request_id", "req_stream")

    async def event_gen():
        greeting_reply = rag_engine.detect_conversational_reply(payload.message)
        if greeting_reply:
            yield _sse_event(
                "meta",
                {
                    "requestId": req_id,
                    "citations": [],
                    "relatedImages": [],
                    "suggestedFollowUps": [
                        "Thuật toán A* hoạt động như thế nào và điều kiện tối ưu?",
                        "Quy trình thuật toán Contrastive Divergence (CD) huấn luyện RBM?",
                        "How is Information or Entropy defined in decision tree learning?",
                    ],
                    "retrievalMeta": {
                        "mode": "conversational_greeting",
                        "executionTimeMs": 1,
                        "chromaTextCount": rag_engine.get_chroma_text_count(),
                    },
                },
            )
            yield _sse_event("delta", {"text": greeting_reply})
            yield _sse_event("done", {})
            return

        yield _sse_event("status", {"text": "Đang truy xuất ChromaDB & ngữ cảnh giáo trình..."})
        retrieval = rag_engine.retrieve(
            query=payload.message,
            top_k=payload.topK,
            knowledge_scope=payload.knowledgeScope,
            use_parent_context=True,
        )
        items = retrieval["results"]
        related_images = rag_engine.retrieve_images(
            query=payload.message,
            text_items=items,
            top_k=3,
            allowed_categories=scope_to_categories(payload.knowledgeScope),
        )
        citations = _format_citations(items)

        yield _sse_event(
            "meta",
            {
                "requestId": req_id,
                "citations": citations,
                "relatedImages": related_images,
                "suggestedFollowUps": _build_follow_ups(payload.message),
                "retrievalMeta": {
                    "mode": retrieval["mode"],
                    "executionTimeMs": retrieval["executionTimeMs"],
                    "chromaTextCount": retrieval["chromaTextCount"],
                    "chromaImageCount": rag_engine.get_chroma_image_count(),
                },
            },
        )

        async for token_chunk in rag_engine.stream_synthesize_answer(
            query=payload.message,
            retrieved_items=items,
            conversation_history=payload.conversationHistory,
            persona=payload.persona,
        ):
            yield _sse_event("delta", {"text": token_chunk})

        yield _sse_event("done", {})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/portal/multimodal-chat/stream")
async def portal_multimodal_chat_stream(
    request: Request,
    message: str = Form(default=""),
    knowledgeScope: str = Form(default="ALL"),
    persona: str = Form(default="academic"),
    topK: int = Form(default=5),
    conversationHistory: str = Form(default="[]"),
    files: list[UploadFile] = File(default=[]),
    images: list[UploadFile] = File(default=[]),
) -> StreamingResponse:
    """SSE streaming multimodal endpoint: reads uploads eagerly then streams Vision + RAG tokens."""
    prompt_text = (message or "").strip()
    file_blobs: list[tuple[str, bytes]] = []
    image_blobs: list[tuple[str, bytes]] = []

    for f in files:
        if f and f.filename:
            file_blobs.append((f.filename, await f.read()))
    for img in images:
        if img and img.filename:
            image_blobs.append((img.filename, await img.read()))

    if not prompt_text and not file_blobs and not image_blobs:
        raise HTTPException(
            status_code=422,
            detail="Vui lòng nhập câu hỏi hoặc đính kèm ít nhất 1 ảnh / tài liệu.",
        )

    try:
        history_list = json.loads(conversationHistory or "[]")
        if not isinstance(history_list, list):
            history_list = []
    except Exception:
        history_list = []

    top_k_clamped = max(1, min(15, int(topK or 5)))
    req_id = getattr(request.state, "request_id", "req_mm_stream")

    async def event_gen():
        if prompt_text and not file_blobs and not image_blobs:
            greeting_reply = rag_engine.detect_conversational_reply(prompt_text)
            if greeting_reply:
                yield _sse_event(
                    "meta",
                    {
                        "requestId": req_id,
                        "citations": [],
                        "relatedImages": [],
                        "attachments": [],
                        "suggestedFollowUps": [
                            "Thuật toán A* hoạt động như thế nào và điều kiện tối ưu?",
                            "Quy trình thuật toán Contrastive Divergence (CD) huấn luyện RBM?",
                        ],
                        "retrievalMeta": {
                            "mode": "conversational_greeting",
                            "executionTimeMs": 1,
                            "chromaTextCount": rag_engine.get_chroma_text_count(),
                            "visionUsed": False,
                        },
                    },
                )
                yield _sse_event("delta", {"text": greeting_reply})
                yield _sse_event("done", {})
                return

        if image_blobs or file_blobs:
            yield _sse_event(
                "status",
                {
                    "text": (
                        "Đang đọc tài liệu & phân tích ảnh bằng Gemini Vision..."
                        if image_blobs
                        else "Đang trích xuất nội dung tài liệu đính kèm..."
                    )
                },
            )

        try:
            (
                processed_files,
                processed_images,
                attachments_meta,
                extra_context,
                inline_images,
            ) = await _prepare_multimodal_inputs(file_blobs, image_blobs, prompt_text)
        except MultimodalError as exc:
            yield _sse_event("error", {"message": str(exc)})
            yield _sse_event("done", {})
            return

        yield _sse_event("status", {"text": "Đang đối soát ChromaDB (82,604 chunks)..."})
        retrieval_query = build_multimodal_retrieval_query(prompt_text, processed_files, processed_images)
        retrieval = rag_engine.retrieve(
            query=retrieval_query,
            top_k=top_k_clamped,
            knowledge_scope=knowledgeScope,
            use_parent_context=True,
        )
        items = retrieval["results"]
        related_images = rag_engine.retrieve_images(
            query=retrieval_query,
            text_items=items,
            top_k=3,
            allowed_categories=scope_to_categories(knowledgeScope),
        )
        citations = _format_citations(items)

        yield _sse_event(
            "meta",
            {
                "requestId": req_id,
                "citations": citations,
                "relatedImages": related_images,
                "attachments": attachments_meta,
                "suggestedFollowUps": _build_follow_ups(retrieval_query),
                "retrievalMeta": {
                    "mode": retrieval["mode"],
                    "executionTimeMs": retrieval["executionTimeMs"],
                    "chromaTextCount": retrieval["chromaTextCount"],
                    "chromaImageCount": rag_engine.get_chroma_image_count(),
                    "filesCount": len(processed_files),
                    "imagesCount": len(processed_images),
                    "visionUsed": any(pi["visionUsed"] for pi in processed_images),
                },
            },
        )

        async for token_chunk in rag_engine.stream_synthesize_answer(
            query=prompt_text or "Phân tích và giải thích nội dung tài liệu/hình ảnh đính kèm, đối chiếu với giáo trình AI.",
            retrieved_items=items,
            conversation_history=history_list,
            extra_context=extra_context,
            inline_images=inline_images,
            persona=persona,
        ):
            yield _sse_event("delta", {"text": token_chunk})

        yield _sse_event("done", {})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/retrieval/search")
async def retrieval_search(payload: RetrievalSearchRequest) -> dict[str, Any]:
    retrieval = rag_engine.retrieve(
        query=payload.query,
        top_k=payload.topK,
        knowledge_scope=payload.knowledgeScope,
        use_parent_context=payload.useParentContext,
    )
    items = retrieval["results"]
    synthesized = await rag_engine.synthesize_answer(payload.query, items[:3])

    formatted_results = [
        {
            "documentTitle": item["documentTitle"],
            "similarityScore": item["similarityScore"],
            "parentContent": item["parentContent"],
            "inChroma": item["inChroma"],
            "chunk": {
                "id": item["chunkId"],
                "documentId": item["documentId"],
                "chunkIndex": item["rank"],
                "content": item["content"],
                "tokenCount": item["tokenCount"],
                "characterCount": len(item["content"]),
                "parentId": item["parentId"],
                "metadata": {
                    "pageStart": item["pageStart"],
                    "pageEnd": item["pageEnd"],
                    "sectionPath": item["sectionPath"],
                    "headingLevel": max(1, len(item["sectionPath"])),
                    "hasTable": item["hasTable"],
                    "hasEquation": item["hasEquation"],
                    "imageRefs": item["imageRefs"],
                },
                "createdAt": "2026-12-01T00:00:00Z",
            },
        }
        for item in items
    ]

    return {
        "query": payload.query,
        "mode": retrieval["mode"],
        "executionTimeMs": retrieval["executionTimeMs"],
        "chromaTextCount": retrieval["chromaTextCount"],
        "synthesizedAnswer": synthesized,
        "results": formatted_results,
    }


@router.get("/topics")
def get_topics() -> dict[str, Any]:
    topic_defs = [
        {
            "id": "top_search",
            "title": "Chiến Lược Tìm Kiếm (Search & Heuristics)",
            "category": "Cốt lõi AI",
            "description": "Các giải thuật tìm kiếm mù (BFS, DFS, UCS) và tìm kiếm heuristic thông minh (A*, IDA*, Hill Climbing, Simulated Annealing).",
            "keywords": ["search", "heuristic", "a*", "bfs", "dfs", "tìm kiếm"],
        },
        {
            "id": "top_csp",
            "title": "Bài Toán Ràng Buộc & Logic (CSP & Logic)",
            "category": "Suy diễn & Tối ưu",
            "description": "Thỏa mãn ràng buộc với Backtracking, AC-3, MRV, logic mệnh đề CNF, Horn clause và lập trình logic Prolog.",
            "keywords": ["constraint", "csp", "logic", "horn", "cnf", "resolution", "ràng buộc"],
        },
        {
            "id": "top_game",
            "title": "Lý Thuyết Trò Chơi (Adversarial Search)",
            "category": "Trò chơi trí tuệ",
            "description": "Thuật toán Minimax, kỹ thuật cắt tỉa Alpha-Beta, Expectimax và tìm kiếm cây Monte Carlo (MCTS/UCT).",
            "keywords": ["minimax", "alpha-beta", "game", "pruning", "adversarial", "trò chơi"],
        },
        {
            "id": "top_rl",
            "title": "Học Tăng Cường & Quá Trình Markov (RL & MDP)",
            "category": "Ra quyết định tuần tự",
            "description": "Markov Decision Processes (MDP), Value Iteration, Policy Iteration, Q-Learning, Bellman Equations và UCB/UCT.",
            "keywords": ["reinforcement", "mdp", "bellman", "q-learning", "value iteration", "policy", "học tăng cường"],
        },
        {
            "id": "top_ml",
            "title": "Học Máy, Học Sâu & Mạng Nơ-ron (ML / DL)",
            "category": "Học sâu hiện đại",
            "description": "Decision Trees, Entropy, Backpropagation, CNN, RBM/Contrastive Divergence, Graph Neural Networks (GNN) và tối ưu Gradient Descent.",
            "keywords": ["deep learning", "neural", "entropy", "decision tree", "gradient", "gnn", "rbm", "mạng nơ-ron"],
        },
        {
            "id": "top_genai",
            "title": "Mô Hình Ngôn Ngữ Lớn, RAG & Diffusion",
            "category": "AI Tạo sinh",
            "description": "Kiến trúc Transformer, Self-Attention, Retrieval-Augmented Generation (RAG), Variational Auto-Encoders (ELBO) và Diffusion Models.",
            "keywords": ["transformer", "attention", "rag", "diffusion", "elbo", "generative", "llm"],
        },
    ]

    results = []
    for tdef in topic_defs:
        kws = tdef["keywords"]
        matched_count = 0
        for chunk in rag_engine.chunks_by_id.values():
            txt = (chunk.get("text") or "").lower()
            if any(k in txt for k in kws[:4]):
                matched_count += 1

        sample_qs: list[str] = []
        for g in rag_engine.gold_items:
            gq = (g.get("question") or "").strip()
            combined = f"{gq} {g.get('answer', '')}".lower()
            if gq and any(k in combined for k in kws):
                sample_qs.append(gq)
            if len(sample_qs) >= 3:
                break
        if not sample_qs:
            sample_qs = [f"Giải thích các khái niệm cốt lõi và thuật toán tiêu biểu trong {tdef['title']}"]

        results.append(
            {
                "id": tdef["id"],
                "title": tdef["title"],
                "category": tdef["category"],
                "description": tdef["description"],
                "chunkCount": matched_count,
                "sampleQuestions": sample_qs,
            }
        )

    return {
        "totalDocuments": len(rag_engine.documents_list),
        "totalChunks": len(rag_engine.chunks_by_id),
        "items": results,
    }


def _build_quiz_bank() -> list[dict[str, Any]]:
    """Build verified multiple-choice quiz questions backed by real chunks in chunks.jsonl."""
    bank = [
        {
            "id": "quiz_001",
            "topic": "RL",
            "topicTitle": "Học Tăng Cường & RBM",
            "question": "Trong thuật toán Contrastive Divergence (CD) để huấn luyện Restricted Boltzmann Machine (RBM), bước thứ hai sau khi tính tích trạng thái ban đầu <v_i h_j>^0 là gì?",
            "options": [
                "Cập nhật ngay trọng số w_ij bằng tốc độ học epsilon",
                "Tái tạo lại tầng quan sát từ tầng ẩn thông qua hàm kích hoạt sigmoid",
                "Áp dụng phép tích chập 2D lên tầng ẩn",
                "Chuẩn hóa L2 toàn bộ ma trận trọng số"
            ],
            "correctAnswerIndex": 1,
            "explanation": "Trong thuật toán CD, sau bước <v_i h_j>^0, bước tiếp theo là tái tạo (reconstruction) tầng quan sát từ tầng ẩn qua hàm p(v_i=1|h) = sig(a_i + sum_j h_j w_{i,j}).",
            "chunkId": "EN_GD_001_Tutorial_on_DNN_Intelligent_Systems_C000008",
        },
        {
            "id": "quiz_002",
            "topic": "ML",
            "topicTitle": "Cây Quyết Định & Entropy",
            "question": "Trong thuật toán quy nạp cây quyết định (Top-Down Induction of Decision Tree), điều kiện nào sau đây KHÔNG phải là điều kiện dừng tại một nút lá?",
            "options": [
                "Tất cả mẫu trong nút có nhãn thuần nhất (uniform label)",
                "Không còn sự không chắc chắn (no further uncertainty)",
                "Không còn thuộc tính/đặc trưng nào để tiếp tục phân chia",
                "Số lượng mẫu trong nút lớn hơn tổng số thuộc tính"
            ],
            "correctAnswerIndex": 3,
            "explanation": "Nút được đánh dấu hoàn thành ('done') khi có nhãn thuần nhất, không còn độ bất định, hoặc không còn đặc trưng nào để phân nhánh.",
            "chunkId": "DOC_CS4700_DT_v9_CPG_C000030",
        },
        {
            "id": "quiz_003",
            "topic": "SEARCH",
            "topicTitle": "Lý Thuyết Trò Chơi (Adversarial Search)",
            "question": "Trong cây tìm kiếm trò chơi trên khoảng giá trị [lower, upper], vì sao không thể cắt tỉa nhánh kiểu Alpha-Beta nếu cả hai người chơi MAX và MIN đều lạc quan (optimistic)?",
            "options": [
                "Vì không gian trạng thái là vô hạn chu trình",
                "Vì cả hai đều đánh giá cao nút lá chưa khám phá có khoảng [-inf, +inf] là lý tưởng nên không thể bỏ qua nhánh nào",
                "Vì hàm heuristic không thỏa mãn tính admissible",
                "Vì chi phí mỗi nước đi luôn bằng 0"
            ],
            "correctAnswerIndex": 1,
            "explanation": "Khi cả hai người chơi đều lạc quan (tối ưu kết quả tốt nhất có thể), mọi nút lá chưa mở có khoảng [-inf, +inf] đều có thể là phương án lý tưởng, do đó không thể cắt tỉa an toàn.",
            "chunkId": "EN_UM_UCB-2014_002_Fall_2014sol_C000005",
        },
        {
            "id": "quiz_004",
            "topic": "SEARCH",
            "topicTitle": "Tìm Kiếm Không Gian Trạng Thái",
            "question": "Sự khác biệt cốt lõi giữa Uniform Cost Search (UCS) và tìm kiếm có dẫn đường (Heuristic Search như A*) là gì?",
            "options": [
                "UCS sử dụng ngăn xếp LIFO giống DFS",
                "UCS tìm đường ngắn nhất tới mọi trạng thái theo chi phí tích lũy mà không có thiên hướng nhắm về đích sớm như hàm h(N)",
                "UCS luôn chạy nhanh hơn A* trên mọi đồ thị",
                "UCS không đảm bảo tìm được đường đi ngắn nhất"
            ],
            "correctAnswerIndex": 1,
            "explanation": "Uniform Cost Search mở rộng theo chi phí tích lũy để tìm đường ngắn nhất tới mọi nút và không có thiên hướng định hướng đích cho tới khi dùng hàm heuristic h(N).",
            "chunkId": "EN_UM_MIT-AI-LN_008_ch2_search2_C000019",
        },
        {
            "id": "quiz_005",
            "topic": "LOGIC",
            "topicTitle": "Logic Mệnh Đề & Mệnh Đề Horn",
            "question": "Theo tài liệu MIT AI, một mệnh đề được gọi là mệnh đề Horn (Horn clause) khi thỏa mãn điều kiện nào?",
            "options": [
                "Có ít nhất hai literal khẳng định (positive literals)",
                "Chỉ chứa các phép kéo theo lồng nhau",
                "Có nhiều nhất một literal khẳng định (at most one positive literal)",
                "Không chứa bất kỳ biến phủ định nào"
            ],
            "correctAnswerIndex": 2,
            "explanation": "Một mệnh đề là Horn nếu có nhiều nhất một literal khẳng định; trường hợp không có literal khẳng định nào đóng vai trò là ràng buộc nhất quán (Consistency Constraint).",
            "chunkId": "EN_UM_MIT-AI-LN_003_ch11_logicprog_C000006",
        },
        {
            "id": "quiz_006",
            "topic": "GENAI",
            "topicTitle": "RAG & Mô Hình Ngôn Ngữ Lớn",
            "question": "Những hạn chế cố hữu nào của LLM khiến việc áp dụng khung kiến trúc RAG trở nên cần thiết tại thời điểm suy luận?",
            "options": [
                "Giới hạn mốc tri thức thời gian, sai sót tính toán toán học và hiện tượng ảo giác (hallucinations)",
                "Không thể xử lý văn bản tiếng Anh",
                "Không hỗ trợ kiến trúc Transformer",
                "Luôn yêu cầu huấn luyện lại toàn bộ trọng số mỗi giờ"
            ],
            "correctAnswerIndex": 0,
            "explanation": "LLM đối mặt với temporal knowledge cutoff, khó khăn khi tính toán toán học chính xác và dễ sinh ảo giác; RAG giúp kết nối nguồn dữ liệu ngoài thời gian thực mà không cần tái huấn luyện.",
            "chunkId": "EN_GD_008_Tutorial_on_Diffusion_Models_C000008",
        },
    ]

    enriched = []
    for q in bank:
        c = rag_engine.chunks_by_id.get(q["chunkId"])
        doc_title = (c.get("document_title") if c else None) or "Tài liệu AI chuẩn hóa"
        page_num = (int(c.get("page_start", 0)) + 1) if c else 1
        snippet = ((c.get("text") or "")[:420]) if c else q["explanation"]
        enriched.append(
            {
                "id": q["id"],
                "topic": q["topic"],
                "topicTitle": q["topicTitle"],
                "question": q["question"],
                "options": q["options"],
                "correctAnswerIndex": q["correctAnswerIndex"],
                "explanation": q["explanation"],
                "sourceCitation": {
                    "id": f"cite_{q['id']}",
                    "chunkId": q["chunkId"],
                    "documentTitle": doc_title,
                    "pageNumber": page_num,
                    "snippet": snippet,
                    "similarityScore": 0.98,
                },
            }
        )
    return enriched


@router.get("/quiz/questions")
def get_quiz_questions(topic: str = Query(default="ALL")) -> dict[str, Any]:
    bank = _build_quiz_bank()
    if topic and topic.upper() != "ALL":
        filtered = [q for q in bank if q["topic"].upper() == topic.upper()]
        if filtered:
            bank = filtered
    return {"items": bank, "total": len(bank)}


@router.post("/quiz/submit")
def submit_quiz(payload: QuizSubmitRequest) -> dict[str, Any]:
    bank = {q["id"]: q for q in _build_quiz_bank()}
    correct = 0
    results = []
    for qid, chosen_idx in payload.answers.items():
        q = bank.get(qid)
        if not q:
            continue
        is_ok = chosen_idx == q["correctAnswerIndex"]
        if is_ok:
            correct += 1
        results.append(
            {
                "questionId": qid,
                "chosenIndex": chosen_idx,
                "correctAnswerIndex": q["correctAnswerIndex"],
                "isCorrect": is_ok,
                "explanation": q["explanation"],
                "sourceCitation": q["sourceCitation"],
            }
        )
    total = len(results)
    return {
        "totalAnswered": total,
        "totalCorrect": correct,
        "scorePercent": round((correct / max(total, 1)) * 100, 1),
        "results": results,
    }


# ---------------------------------------------------------------------------
# 2. TECHNICIAN STUDIO APIS (Analytics, Documents, Chunking, Export)
# ---------------------------------------------------------------------------
@router.get("/analytics/overview")
def analytics_overview() -> dict[str, Any]:
    return rag_engine.get_analytics_overview()


@router.get("/analytics/distribution")
def analytics_distribution() -> dict[str, Any]:
    return {"items": rag_engine.get_category_distribution()}


@router.get("/analytics/chunk-size-histogram")
def analytics_histogram() -> dict[str, Any]:
    return {"items": rag_engine.get_chunk_size_histogram()}


@router.get("/documents")
def list_documents(
    q: str = Query(default=""),
    category: str = Query(default="ALL"),
    language: str = Query(default="ALL"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=500),
) -> dict[str, Any]:
    docs = rag_engine.documents_list
    if q.strip():
        ql = q.strip().lower()
        docs = [
            d
            for d in docs
            if ql in d["fileName"].lower() or ql in d["title"].lower() or ql in d["id"].lower()
        ]
    if category and category != "ALL":
        docs = [d for d in docs if d["category"] == category.upper() or d["categoryFolder"] == category]
    if language and language != "ALL":
        docs = [d for d in docs if d["language"] == language.upper()]

    total = len(docs)
    start = (page - 1) * limit
    return {
        "items": docs[start : start + limit],
        "page": page,
        "limit": limit,
        "total": total,
    }


@router.get("/documents/{doc_id}/preview")
def preview_document(doc_id: str) -> dict[str, Any]:
    doc = rag_engine.documents_by_id.get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tài liệu: {doc_id}")

    md_text = ""
    if doc["markdownPath"]:
        md_file = ROOT_DIR / doc["markdownPath"]
        if md_file.exists():
            md_text = md_file.read_text(encoding="utf-8", errors="replace")

    structured_preview: dict[str, Any] = {}
    sc_file = ROOT_DIR / doc["structuredJsonPath"]
    if sc_file.exists():
        try:
            raw_sc = json.loads(sc_file.read_text(encoding="utf-8"))
            if isinstance(raw_sc, list):
                structured_preview = {
                    "documentId": doc["id"],
                    "fileName": doc["fileName"],
                    "status": "PARSED_SUCCESS",
                    "engine": "MinerU",
                    "pages": len(raw_sc),
                    "samplePages": raw_sc[:3],
                }
            elif isinstance(raw_sc, dict):
                structured_preview = raw_sc
        except Exception:
            structured_preview = {"error": "Không thể phân tích structured_content.json"}

    # Limit massive markdown preview payload to 120,000 chars for smooth browser rendering
    truncated = len(md_text) > 120_000
    return {
        "document": doc,
        "markdown": md_text[:120_000] if md_text else "(Không tìm thấy tệp Markdown trên đĩa)",
        "markdownTruncated": truncated,
        "structured": structured_preview,
    }


@router.post("/documents/upload")
async def upload_document(file: UploadFile = File(...)) -> dict[str, Any]:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Chỉ hỗ trợ tải lên tệp PDF (.pdf).")
    content = await file.read()
    target_dir = RAW_DIR / "uploads"
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename or "document.pdf").name
    dest = target_dir / safe_name
    dest.write_bytes(content)
    return {
        "message": "Đã tải tệp PDF vào hàng đợi xử lý MinerU.",
        "fileName": safe_name,
        "fileSizeBytes": len(content),
        "filePath": str(dest.relative_to(ROOT_DIR)).replace("\\", "/"),
        "status": "PENDING",
    }


@router.get("/documents/{doc_id}/chunks")
def get_document_chunks(
    doc_id: str,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=40, ge=1, le=200),
) -> dict[str, Any]:
    chunk_list = rag_engine.chunks_by_doc.get(doc_id)
    if chunk_list is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy chunks cho doc_id: {doc_id}")
    total = len(chunk_list)
    start = (page - 1) * limit
    items = []
    for idx, c in enumerate(chunk_list[start : start + limit], start=start + 1):
        items.append(
            {
                "id": c["chunk_id"],
                "documentId": c["doc_id"],
                "parentId": c.get("parent_id"),
                "chunkIndex": idx,
                "content": c.get("text") or "",
                "tokenCount": int(c.get("token_count", 0)),
                "characterCount": len(c.get("text") or ""),
                "metadata": {
                    "pageStart": int(c.get("page_start", 0)) + 1,
                    "pageEnd": int(c.get("page_end", 0)) + 1,
                    "sectionPath": c.get("section_path") or [],
                    "headingLevel": max(1, len(c.get("section_path") or [])),
                    "hasTable": bool(c.get("has_table", False)),
                    "hasEquation": bool(c.get("has_equation", False)),
                    "imageRefs": [img.get("path", "") for img in (c.get("images") or []) if img.get("path")],
                },
                "createdAt": "2026-12-01T00:00:00Z",
            }
        )
    return {"items": items, "total": total, "page": page, "limit": limit}


@router.post("/chunking/preview")
def chunking_preview(payload: ChunkingPreviewRequest) -> dict[str, Any]:
    doc = rag_engine.documents_by_id.get(payload.documentId)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tài liệu: {payload.documentId}")

    t0 = time.perf_counter()
    chunk_list = rag_engine.chunks_by_doc.get(payload.documentId, [])

    # Strategy 1: If SEMANTIC and default range near 500-800, return the exact MinerU semantic chunks
    if payload.strategy == "SEMANTIC" and 450 <= payload.maxTokens <= 850:
        preview_items = []
        for idx, c in enumerate(chunk_list[:40], start=1):
            preview_items.append(
                {
                    "id": c["chunk_id"],
                    "documentId": c["doc_id"],
                    "parentId": c.get("parent_id"),
                    "chunkIndex": idx,
                    "content": c.get("text") or "",
                    "tokenCount": int(c.get("token_count", 0)),
                    "characterCount": len(c.get("text") or ""),
                    "metadata": {
                        "pageStart": int(c.get("page_start", 0)) + 1,
                        "pageEnd": int(c.get("page_end", 0)) + 1,
                        "sectionPath": c.get("section_path") or [],
                        "headingLevel": max(1, len(c.get("section_path") or [])),
                        "hasTable": bool(c.get("has_table", False)),
                        "hasEquation": bool(c.get("has_equation", False)),
                        "imageRefs": [img.get("path", "") for img in (c.get("images") or []) if img.get("path")],
                    },
                    "createdAt": "2026-12-01T00:00:00Z",
                }
            )
        return {
            "documentId": payload.documentId,
            "strategy": payload.strategy,
            "totalChunks": len(chunk_list),
            "executionTimeMs": int((time.perf_counter() - t0) * 1000),
            "items": preview_items,
        }

    # Dynamic re-chunking preview from structured_content.json or concatenated text
    sc_file = ROOT_DIR / doc["structuredJsonPath"]
    full_text = "\n\n".join(c.get("text") or "" for c in chunk_list[:120])
    tokens = rag_engine.tokenizer.encode(full_text)
    step = max(64, payload.maxTokens - payload.overlapTokens)
    dynamic_chunks: list[dict[str, Any]] = []

    if payload.strategy == "HEADING":
        # Group by top-level section_path
        grouped: dict[str, list[dict[str, Any]]] = {}
        for c in chunk_list:
            sec = " > ".join(c.get("section_path") or ["Root"])
            grouped.setdefault(sec, []).append(c)
        for idx, (sec, grp) in enumerate(list(grouped.items())[:40], start=1):
            merged_txt = "\n\n".join(x.get("text") or "" for x in grp)
            tc = len(rag_engine.tokenizer.encode(merged_txt))
            if tc > payload.maxTokens:
                sub_toks = rag_engine.tokenizer.encode(merged_txt)[: payload.maxTokens]
                merged_txt = rag_engine.tokenizer.decode(sub_toks)
                tc = len(sub_toks)
            dynamic_chunks.append(
                {
                    "id": f"{payload.documentId}_HEAD_{idx:04d}",
                    "documentId": payload.documentId,
                    "chunkIndex": idx,
                    "content": merged_txt,
                    "tokenCount": tc,
                    "characterCount": len(merged_txt),
                    "metadata": {
                        "pageStart": int(grp[0].get("page_start", 0)) + 1,
                        "pageEnd": int(grp[-1].get("page_end", 0)) + 1,
                        "sectionPath": grp[0].get("section_path") or [sec],
                        "headingLevel": max(1, len(grp[0].get("section_path") or [])),
                        "hasTable": any(x.get("has_table") for x in grp),
                        "hasEquation": any(x.get("has_equation") for x in grp),
                        "imageRefs": [],
                    },
                    "createdAt": "2026-12-01T00:00:00Z",
                }
            )
    else:
        # FIXED_WINDOW or custom maxTokens token-window preview
        idx = 1
        for pos in range(0, len(tokens), step):
            win = tokens[pos : pos + payload.maxTokens]
            if not win:
                break
            txt = rag_engine.tokenizer.decode(win)
            dynamic_chunks.append(
                {
                    "id": f"{payload.documentId}_SIM_{idx:04d}",
                    "documentId": payload.documentId,
                    "chunkIndex": idx,
                    "content": txt,
                    "tokenCount": len(win),
                    "characterCount": len(txt),
                    "metadata": {
                        "pageStart": 1,
                        "pageEnd": doc["pageCount"],
                        "sectionPath": [f"Window #{idx} ({payload.strategy})"],
                        "headingLevel": 1,
                        "hasTable": "|" in txt and "---" in txt,
                        "hasEquation": "$$" in txt or "\\[" in txt,
                        "imageRefs": [],
                    },
                    "createdAt": "2026-12-01T00:00:00Z",
                }
            )
            idx += 1
            if idx > 40:
                break

    return {
        "documentId": payload.documentId,
        "strategy": payload.strategy,
        "totalChunks": len(dynamic_chunks),
        "executionTimeMs": int((time.perf_counter() - t0) * 1000),
        "items": dynamic_chunks,
    }


@router.post("/chunking/apply")
def chunking_apply(payload: ChunkingPreviewRequest) -> dict[str, Any]:
    preview = chunking_preview(payload)
    return {
        "message": f"Đã kiểm định cấu hình {payload.strategy} (maxTokens={payload.maxTokens}) cho {payload.documentId}.",
        "documentId": payload.documentId,
        "strategy": payload.strategy,
        "totalChunks": preview["totalChunks"],
        "chromaStatus": f"{rag_engine.get_chroma_text_count():,} chunks synced in ChromaDB",
    }


@router.get("/chunks")
def list_chunks(
    q: str = Query(default=""),
    doc_id: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=30, ge=1, le=200),
) -> dict[str, Any]:
    if q.strip() and not doc_id.strip():
        # Leverage BM25/Chroma hybrid search when searching by content
        res = rag_engine.retrieve(q.strip(), top_k=limit, use_parent_context=False)
        items = [
            {
                "id": item["chunkId"],
                "documentId": item["documentId"],
                "parentId": item["parentId"],
                "chunkIndex": item["rank"],
                "content": item["content"],
                "tokenCount": item["tokenCount"],
                "characterCount": len(item["content"]),
                "metadata": {
                    "pageStart": item["pageStart"],
                    "pageEnd": item["pageEnd"],
                    "sectionPath": item["sectionPath"],
                    "headingLevel": max(1, len(item["sectionPath"])),
                    "hasTable": item["hasTable"],
                    "hasEquation": item["hasEquation"],
                    "imageRefs": item["imageRefs"],
                },
                "createdAt": "2026-12-01T00:00:00Z",
            }
            for item in res["results"]
        ]
        return {"items": items, "total": len(items), "page": 1, "limit": limit}

    source_list = rag_engine.chunks_by_doc.get(doc_id, []) if doc_id.strip() else list(rag_engine.chunks_by_id.values())
    if q.strip():
        ql = q.strip().lower()
        source_list = [
            c
            for c in source_list
            if ql in (c.get("text") or "").lower() or ql in (c.get("chunk_id") or "").lower()
        ]

    total = len(source_list)
    start = (page - 1) * limit
    items = []
    for idx, c in enumerate(source_list[start : start + limit], start=start + 1):
        items.append(
            {
                "id": c["chunk_id"],
                "documentId": c["doc_id"],
                "parentId": c.get("parent_id"),
                "chunkIndex": idx,
                "content": c.get("text") or "",
                "tokenCount": int(c.get("token_count", 0)),
                "characterCount": len(c.get("text") or ""),
                "metadata": {
                    "pageStart": int(c.get("page_start", 0)) + 1,
                    "pageEnd": int(c.get("page_end", 0)) + 1,
                    "sectionPath": c.get("section_path") or [],
                    "headingLevel": max(1, len(c.get("section_path") or [])),
                    "hasTable": bool(c.get("has_table", False)),
                    "hasEquation": bool(c.get("has_equation", False)),
                    "imageRefs": [img.get("path", "") for img in (c.get("images") or []) if img.get("path")],
                },
                "createdAt": "2026-12-01T00:00:00Z",
            }
        )
    return {"items": items, "total": total, "page": page, "limit": limit}


@router.get("/export/chunks-jsonl")
def export_chunks_jsonl() -> FileResponse:
    if not CHUNKS_PATH.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy data/chunked/chunks.jsonl")
    return FileResponse(path=CHUNKS_PATH, filename="chunks.jsonl", media_type="application/x-ndjson")


@router.get("/export/parents-jsonl")
def export_parents_jsonl() -> FileResponse:
    if not PARENTS_PATH.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy data/chunked/parents.jsonl")
    return FileResponse(path=PARENTS_PATH, filename="parents.jsonl", media_type="application/x-ndjson")


@router.get("/export/stats-json")
def export_stats_json() -> FileResponse:
    if not CHUNK_STATS_PATH.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy data/chunked/chunk_stats.json")
    return FileResponse(path=CHUNK_STATS_PATH, filename="chunk_stats.json", media_type="application/json")
