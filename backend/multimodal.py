"""Multimodal Ingestion & Vision Analysis for RAG Dataset Builder.

Inspired by ai-coding-tutor's multimodal pipeline:
- Safe file extraction for PDF, DOCX, Jupyter notebooks (.ipynb), code, and text/markdown files
- Image validation, compression/normalization via PIL, and Vision OCR/understanding via Gemini REST API
- Unified query synthesis for Hybrid RAG + Image Semantic Search
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from .config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MESSAGES_URL,
    ANTHROPIC_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
)

MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_IMAGE_DIM = 2048
MAX_EXTRACTED_CHARS = 24000

TEXT_CODE_EXTENSIONS: dict[str, str] = {
    ".txt": "text",
    ".md": "markdown",
    ".markdown": "markdown",
    ".py": "python",
    ".ipynb": "notebook",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".java": "java",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".c": "c",
    ".h": "cpp",
    ".hpp": "cpp",
    ".json": "json",
    ".csv": "csv",
    ".sql": "sql",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".xml": "xml",
    ".html": "html",
    ".css": "css",
    ".tex": "latex",
}

DOC_EXTENSIONS = {".pdf", ".docx"}
ALLOWED_FILE_EXTENSIONS = set(TEXT_CODE_EXTENSIONS.keys()) | DOC_EXTENSIONS

DISALLOWED_EXTENSIONS = {
    ".exe", ".dll", ".so", ".bin", ".sh", ".bat", ".cmd", ".vbs",
    ".ps1", ".msi", ".jar", ".class", ".pyc", ".zip", ".tar", ".gz",
    ".7z", ".rar", ".iso",
}

EXECUTABLE_MAGIC_HEADERS = (
    b"MZ",
    b"\x7fELF",
    b"\xca\xfe\xba\xbe",
    b"Rar!\x1a\x07",
    b"7z\xbc\xaf\x27\x1c",
    b"\x1f\x8b\x08",
)

ALLOWED_IMAGE_MIMES: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
}


class MultimodalError(Exception):
    """Validation or extraction error for uploaded multimodal inputs."""


def sanitize_filename(filename: str, fallback: str = "attachment.txt") -> str:
    if not filename:
        return fallback
    cleaned = filename.replace("\x00", "").strip()
    cleaned = os.path.basename(cleaned)
    cleaned = re.sub(r"\.\.+[/\\?]", "", cleaned)
    cleaned = re.sub(r"[^a-zA-Z0-9_\.\- ]", "_", cleaned)
    if not cleaned or cleaned.startswith("."):
        ext = Path(filename).suffix.lower()
        return f"upload{ext}" if ext else fallback
    return cleaned[:160]


def detect_image_mime(raw_bytes: bytes) -> str | None:
    if not raw_bytes or len(raw_bytes) < 6:
        return None
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes.startswith(b"RIFF") and len(raw_bytes) >= 12 and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    if raw_bytes.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if raw_bytes.startswith(b"BM"):
        return "image/bmp"
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            fmt_map = {
                "PNG": "image/png",
                "JPEG": "image/jpeg",
                "JPG": "image/jpeg",
                "WEBP": "image/webp",
                "GIF": "image/gif",
                "BMP": "image/bmp",
            }
            return fmt_map.get(fmt)
    except Exception:
        return None


def _is_binary_text(raw_bytes: bytes) -> bool:
    for magic in EXECUTABLE_MAGIC_HEADERS:
        if raw_bytes.startswith(magic):
            return True
    sample = raw_bytes[:4096]
    if b"\x00" in sample:
        return True
    return False


def _decode_text_bytes(raw_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1258", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _extract_pdf_text(raw_bytes: bytes) -> tuple[str, int]:
    try:
        import fitz  # PyMuPDF

        parts: list[str] = []
        with fitz.open(stream=raw_bytes, filetype="pdf") as doc:
            page_count = len(doc)
            total_chars = 0
            for idx, page in enumerate(doc, start=1):
                txt = (page.get_text("text") or "").strip()
                if txt:
                    block = f"[Trang {idx}]\n{txt}"
                    parts.append(block)
                    total_chars += len(block)
                    if total_chars >= MAX_EXTRACTED_CHARS:
                        break
        return "\n\n".join(parts)[:MAX_EXTRACTED_CHARS], page_count
    except Exception:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw_bytes))
        parts = []
        total_chars = 0
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            if txt:
                block = f"[Trang {idx}]\n{txt}"
                parts.append(block)
                total_chars += len(block)
                if total_chars >= MAX_EXTRACTED_CHARS:
                    break
        return "\n\n".join(parts)[:MAX_EXTRACTED_CHARS], len(reader.pages)


def _extract_docx_text(raw_bytes: bytes) -> tuple[str, int]:
    from docx import Document

    doc = Document(io.BytesIO(raw_bytes))
    lines: list[str] = []
    for para in doc.paragraphs:
        t = para.text.strip()
        if t:
            lines.append(t)
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    joined = "\n".join(lines)[:MAX_EXTRACTED_CHARS]
    return joined, max(1, len(doc.paragraphs) // 25 + 1)


def _extract_ipynb_text(raw_bytes: bytes) -> str:
    try:
        nb = json.loads(_decode_text_bytes(raw_bytes))
        blocks: list[str] = []
        for idx, cell in enumerate(nb.get("cells") or [], start=1):
            ctype = cell.get("cell_type", "code")
            src = "".join(cell.get("source") or []).strip()
            if not src:
                continue
            if ctype == "code":
                blocks.append(f"[Cell {idx} - code]\n```python\n{src}\n```")
            else:
                blocks.append(f"[Cell {idx} - {ctype}]\n{src}")
        return "\n\n".join(blocks)[:MAX_EXTRACTED_CHARS]
    except Exception:
        return _decode_text_bytes(raw_bytes)[:MAX_EXTRACTED_CHARS]


def extract_uploaded_file(raw_bytes: bytes, filename: str) -> dict[str, Any]:
    """Validate and extract readable content from PDF, DOCX, Notebook, code, or text files."""
    safe_name = sanitize_filename(filename, "document.txt")
    ext = Path(safe_name).suffix.lower()

    if ext in DISALLOWED_EXTENSIONS or ext not in ALLOWED_FILE_EXTENSIONS:
        raise MultimodalError(
            f"Định dạng file '{ext or 'unknown'}' chưa được hỗ trợ. "
            "Hỗ trợ: PDF, DOCX, TXT, MD, IPYNB, PY, JS/TS, C/C++, Java, JSON, CSV, SQL, YAML, LaTeX."
        )
    if not raw_bytes:
        raise MultimodalError(f"File '{safe_name}' bị rỗng.")
    if len(raw_bytes) > MAX_FILE_BYTES:
        raise MultimodalError(f"File '{safe_name}' vượt quá giới hạn 20 MB.")

    sha256 = hashlib.sha256(raw_bytes).hexdigest()[:16]
    page_count = 1
    language = TEXT_CODE_EXTENSIONS.get(ext, ext.lstrip("."))

    if ext == ".pdf":
        if not raw_bytes.startswith(b"%PDF"):
            raise MultimodalError(f"File '{safe_name}' không đúng cấu trúc PDF.")
        extracted, page_count = _extract_pdf_text(raw_bytes)
        language = "pdf"
    elif ext == ".docx":
        extracted, page_count = _extract_docx_text(raw_bytes)
        language = "docx"
    elif ext == ".ipynb":
        if _is_binary_text(raw_bytes):
            raise MultimodalError(f"File '{safe_name}' chứa dữ liệu nhị phân không hợp lệ.")
        extracted = _extract_ipynb_text(raw_bytes)
    else:
        if _is_binary_text(raw_bytes):
            raise MultimodalError(f"File '{safe_name}' chứa mã nhị phân không thể đọc dưới dạng văn bản.")
        extracted = _decode_text_bytes(raw_bytes)[:MAX_EXTRACTED_CHARS]

    extracted = extracted.strip()
    return {
        "filename": safe_name,
        "ext": ext,
        "language": language,
        "sizeBytes": len(raw_bytes),
        "pageCount": page_count,
        "sha256": sha256,
        "extractedText": extracted,
        "preview": extracted[:600],
        "charCount": len(extracted),
    }


def _normalize_image_for_vision(raw_bytes: bytes, detected_mime: str) -> tuple[bytes, str, int, int]:
    """Resize oversized images and convert GIF/BMP to PNG for Gemini inline_data compatibility."""
    with Image.open(io.BytesIO(raw_bytes)) as img:
        width, height = img.size
        needs_resize = max(width, height) > MAX_IMAGE_DIM
        needs_convert = detected_mime in {"image/gif", "image/bmp"}

        if not needs_resize and not needs_convert and len(raw_bytes) <= 4 * 1024 * 1024:
            return raw_bytes, detected_mime, width, height

        working = img.copy()
        if needs_resize:
            working.thumbnail((MAX_IMAGE_DIM, MAX_IMAGE_DIM), Image.Resampling.LANCZOS)
            width, height = working.size

        buf = io.BytesIO()
        if detected_mime == "image/jpeg":
            if working.mode in {"RGBA", "P", "LA"}:
                working = working.convert("RGB")
            working.save(buf, format="JPEG", quality=88, optimize=True)
            return buf.getvalue(), "image/jpeg", width, height
        if detected_mime == "image/webp":
            working.save(buf, format="WEBP", quality=88)
            return buf.getvalue(), "image/webp", width, height

        if working.mode not in {"RGB", "RGBA"}:
            working = working.convert("RGBA")
        working.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), "image/png", width, height


async def analyze_image_with_vision(
    raw_bytes: bytes,
    filename: str,
    user_prompt: str = "",
) -> dict[str, Any]:
    """Validate an uploaded image and extract structured Vision OCR + semantic keywords via Gemini."""
    safe_name = sanitize_filename(filename, "image.png")
    if not raw_bytes:
        raise MultimodalError(f"Ảnh '{safe_name}' bị rỗng.")
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise MultimodalError(f"Ảnh '{safe_name}' vượt quá giới hạn 10 MB.")

    detected_mime = detect_image_mime(raw_bytes)
    if not detected_mime or detected_mime not in ALLOWED_IMAGE_MIMES:
        raise MultimodalError(
            f"File '{safe_name}' không phải định dạng ảnh hợp lệ (hỗ trợ PNG, JPEG, WebP, GIF, BMP)."
        )

    norm_bytes, norm_mime, width, height = _normalize_image_for_vision(raw_bytes, detected_mime)
    b64_str = base64.b64encode(norm_bytes).decode("ascii")

    vision_summary = ""
    ocr_text = ""
    search_keywords = ""
    vision_used = False

    vision_prompt = (
        "Bạn là bộ phân tích thị giác học thuật AI/CS. Hãy phân tích ngắn gọn, chính xác nội dung trong ảnh:\n"
        "1. Loại ảnh (slide bài giảng / sơ đồ kiến trúc / công thức toán / mã nguồn / terminal báo lỗi / bảng số liệu).\n"
        "2. Trích xuất NGUYÊN VĂN các chữ, công thức (dạng LaTeX $...$), đoạn code hoặc thông báo lỗi quan trọng nhìn thấy.\n"
        "3. Liệt kê 5-10 từ khóa chuyên ngành (tiếng Anh và tiếng Việt) để tìm kiếm trong kho giáo trình AI.\n"
        f"Ngữ cảnh câu hỏi của người dùng: {user_prompt or '(người dùng chưa nhập thêm câu hỏi)'}"
    )

    # 1. Try Anthropic-compatible Messages Vision API (including proxy gateways like gwai.cloud)
    if ANTHROPIC_API_KEY:
        ant_url = ANTHROPIC_MESSAGES_URL
        try:
            async with httpx.AsyncClient(timeout=35.0) as client:
                resp = await client.post(
                    ant_url,
                    headers={
                        "x-api-key": ANTHROPIC_API_KEY,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": ANTHROPIC_MODEL,
                        "max_tokens": 900,
                        "temperature": 0.1,
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {
                                        "type": "image",
                                        "source": {
                                            "type": "base64",
                                            "media_type": norm_mime,
                                            "data": b64_str,
                                        },
                                    },
                                    {"type": "text", "text": vision_prompt},
                                ],
                            }
                        ],
                    },
                )
            if resp.status_code == 200:
                blocks = resp.json().get("content") or []
                text_out = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text" and b.get("text")).strip()
                if text_out:
                    vision_used = True
                    vision_summary = text_out
                    ocr_text = text_out
        except Exception:
            pass

    # 2. Fallback to native Gemini Vision REST API
    if not vision_used and GEMINI_API_KEY:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
        )
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    url,
                    json={
                        "contents": [
                            {
                                "role": "user",
                                "parts": [
                                    {"text": vision_prompt},
                                    {
                                        "inline_data": {
                                            "mime_type": norm_mime,
                                            "data": b64_str,
                                        }
                                    },
                                ],
                            }
                        ],
                        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 900},
                    },
                )
            if resp.status_code == 200:
                cands = resp.json().get("candidates") or []
                if cands:
                    parts = cands[0].get("content", {}).get("parts") or []
                    text_out = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
                    if text_out:
                        vision_used = True
                        vision_summary = text_out
                        ocr_text = text_out
        except Exception:
            pass

    if vision_used and ocr_text:
        for line in ocr_text.splitlines():
            low = line.lower()
            if "từ khóa" in low or "keyword" in low:
                search_keywords += " " + line

    if not vision_summary:
        vision_summary = f"[Ảnh đính kèm: {safe_name} ({width}x{height}, {norm_mime})]"

    return {
        "filename": safe_name,
        "mimeType": norm_mime,
        "sizeBytes": len(norm_bytes),
        "width": width,
        "height": height,
        "base64Data": b64_str,
        "visionUsed": vision_used,
        "visionSummary": vision_summary,
        "ocrText": ocr_text,
        "searchKeywords": search_keywords.strip(),
    }


def build_multimodal_retrieval_query(
    prompt: str,
    files_data: list[dict[str, Any]],
    images_data: list[dict[str, Any]],
) -> str:
    """Synthesize a clean bilingual retrieval query from prompt + extracted files + image OCR."""
    segments: list[str] = []
    if prompt.strip():
        segments.append(prompt.strip())

    for img in images_data:
        kw = (img.get("searchKeywords") or "").strip()
        summary = (img.get("visionSummary") or "").strip()
        if kw:
            segments.append(kw[:400])
        elif summary and not summary.startswith("[Ảnh đính kèm:"):
            segments.append(summary[:500])

    for f in files_data:
        txt = (f.get("extractedText") or "").strip()
        if txt:
            # Take representative slice (headers + first ~700 chars) so BM25 stays focused
            segments.append(txt[:700])

    combined = " ".join(segments).strip()
    return combined[:2200] if combined else "artificial intelligence overview"
