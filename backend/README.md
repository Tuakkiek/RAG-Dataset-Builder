# RAG Dataset Builder — Backend (FastAPI + ChromaDB)

Backend phục vụ hệ thống **RAG Dataset Builder & AI Knowledge Assistant**, kết nối trực tiếp kho **82,604 child chunks**, **53,305 parent chunks**, **380 tài liệu MinerU**, và **ChromaDB** (`rag_chunks_qwen3`: 82,604 vectors 1024-dim + `rag_image_semantic_qwen3`: 26,445 vectors 1024-dim).

## 1. Nạp dữ liệu vào ChromaDB (chỉ cần chạy 1 lần)

```powershell
python scripts/ingest_chromadb.py
```

Dữ liệu vector database được lưu cục bộ tại `data/chroma_db/`.

## 2. Chạy Backend FastAPI

```powershell
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

*(Hoặc chạy trực tiếp bằng lệnh: `python -m backend.main`)*

- API Swagger Docs: http://localhost:8000/docs
- Health Ready: http://localhost:8000/api/v1/health/ready

### Tùy chọn biến môi trường (`.env`)
- `RAG_ENABLE_QWEN_ENCODER`: `auto` (mặc định — tự dùng `Qwen/Qwen3-Embedding-0.6B` nếu có cache cục bộ, nếu chưa có sẽ dùng ChromaDB Metadata + Bilingual BM25 Hybrid) | `true` | `false`
- `OPENAI_API_KEY` / `GEMINI_API_KEY` / `OLLAMA_BASE_URL`: Tùy chọn bật LLM tổng hợp câu trả lời (nếu bỏ trống sẽ dùng Extractive Academic Synthesis bám sát trích dẫn nguồn, không bịa đặt).

## 3. Chạy Frontend (React + Vite)

```powershell
cd fe
npm install
npm run dev
```

Mở trình duyệt tại http://localhost:5173 (Vite tự động proxy `/api/v1` sang `http://localhost:8000`).
