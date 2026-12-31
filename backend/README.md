> **Current Phase6A.1:** application maintenance/deployment moved to independent rag-pilot-backend and rag-pilot-frontend repositories. Earlier monorepo/ZIP instructions below are historical. See repository-split-status.md and current standalone guides.

# RAG Dataset Builder — Backend (FastAPI + CH05 FAISS)


**Code first — Phase 4.1B/4.1C/5:** embedding/query/index/evaluation/bundle/gate CLI đã có source + offline fixtures. Feedback CRUD/reload/ownership, atomic research logs, quotas/leases/USD reservations và HMAC export đã triển khai; schema v2 chỉ thêm 4 bảng, không ALTER auth/history. Defaults 5 câu/user/ngày, 500 global/ngày UTC, 1 active/user, global 2; toàn bộ đổi bằng `CHAT_*`. Aiven thật đã kiểm với AI mock. Chưa có OpenRouter/Gemini/R2 live hoặc artifact 4B thật; active DEV baseline/mock giữ nguyên.

Hướng dẫn keys, 18 bước/commands thật, paid approvals và rollback: [LIVE_ACTIVATION_GUIDE.md](../docs/pilot/LIVE_ACTIVATION_GUIDE.md). Model Gemini/API endpoint dùng `LLM_MODEL`, `GEMINI_API_BASE_URL`, `GEMINI_API_VERSION`, default Google Developer API; custom endpoint cần explicit verification, paid use cần explicit approval. Không gateway/model fallback tự động. [Google SDK HttpOptions](https://github.com/googleapis/python-genai).

```powershell
python -m backend.database  # additive v2, no seed/drop
python -m unittest discover -s backend/tests -t . -q
python scripts/check_pilot_credentials.py  # presence only, no network/inference
python scripts/smoke_phase5.py --database aiven --apply-aiven --provider mock --output tmp/pilot-phase5/mock-new.json
```

Research export chỉ CLI offline, mặc định không mock/mixed và không question/answer/comment text; `--include-content --content-consent-confirmed` sau research approval. Cost từ configured prices/reported tokens là estimate, không bill/hard cap; unknown usage giữ reservation, không điền 0 token giả. Phase 6/VPS deployment chưa làm.

**Cập nhật Phase 4.1A:** đã chuẩn bị provider REST OpenRouter, config 4B/2560,
pipeline dry-run/smoke/batch/resume/validate và gate riêng. Chưa gọi inference
trả phí, chưa có embeddings/index/bundle 4B thật và chưa đổi runtime mặc định.
Xem [hướng dẫn nâng cấp](../docs/pilot/embedding-upgrade-qwen3-4b.md) và
[status](../docs/pilot/implementation-status.md) để phân biệt mock/live.
Hosting đích mới: VPS Ubuntu 24.04 x86-64, 2 vCPU/4 GB RAM/40–60 GB SSD,
1 Uvicorn worker, Nginx + HTTPS + systemd; FE vẫn Render Static Site.
Bundle cache trên SSD persistent, FAISS nạp một index vào RAM. Không GPU,
weights Qwen, torch/transformers trong production; chưa thuê VPS hoặc deploy.

**Pilot Phase 4 hiện tại:** entry point `backend.main` dùng CH05 IndexFlatIP +
SQLite read-only, bounded context/citation/associated images, Gemini SDK hoặc
**Mock LLM**. Chưa có Cloudflare/Gemini credentials nên chưa xác minh AI live.
Không import/khởi tạo Chroma, BM25, parent expansion hoặc encoder local. Provider
Cloudflare phải có credentials **và báo cáo live compatibility được pin** mới
sẵn sàng cho chat; thiếu gate thì `/health/ready` và chat trả 503, không fallback.
Hiện chưa có Workers AI credentials. DEV có thể chọn `EMBEDDING_PROVIDER=mock`
và `EMBEDDING_MOCK_FIXTURE` cho đúng các query offline đã lưu; không phải encoder
tổng quát. Hướng dẫn acceptance/DEV và bằng chứng nằm trong status bên dưới.
`LLM_PROVIDER=mock` giữ kiểm thử offline. `LLM_PROVIDER=gemini` chỉ dùng model
`gemini-3.5-flash-lite`, cần API key và xác nhận project Free Tier bằng
`GEMINI_FREE_TIER_CONFIRMED=true`. Không bật billing hoặc fallback trả phí.
SDK không gửi temperature/top_p/top_k đã deprecated, không dùng Search/Maps/tools.
Context mặc định tối đa 5 chunks, 6000 text tokens ước tính và 2 ảnh vision;
Related Images để hiển thị được tách riêng. Không gọi OpenAI/Ollama/legacy vision.
Xem lệnh `scripts/smoke_phase4.py` và kết quả mock/browser/Aiven trong status.

**Pilot Phase 1:** tài khoản và hội thoại dùng MySQL/TLS, bearer session và Argon2id.
Copy `.env.example` ở repo root thành `.env`, cấu hình `MYSQL_*` và CA của Aiven,
cài `pip install -r backend/requirements.txt`, rồi chạy `python -m backend.database`
từ repo root để khởi tạo schema v1 an toàn. Không có tài khoản demo được tự tạo;
không tự migrate hoặc sửa `data/app.db` cũ. Xem hướng dẫn DEV, schema và kết quả
kiểm thử tại [implementation-status.md](../docs/pilot/implementation-status.md).
Ingestion bên dưới chỉ là quy trình local cũ, **không chạy khi triển khai Phase 1**.

**Pilot Phase 2:** build/verify/upload retrieval bundle bằng các script trong
`scripts/`; xem đầy đủ lệnh và trạng thái R2 tại status ở trên. Config ưu tiên
`.env` repo root nếu file tồn tại, nếu không dùng `backend/.env`; process env
ưu tiên cao hơn file. Lượt cấu hình hiện tại dùng `backend/.env` và CA có sẵn.
`RAG_DATA_SOURCE=local` là mặc định DEV, chat đã chuyển sang FAISS ở Phase 3.
Không chạy lại ingestion hoặc bulk upload ảnh khi chỉ chuẩn bị artifacts.

Các mục ingestion/model local phía dưới là **legacy research**, không chạy với
entry point CH05. Mã cũ được giữ tại `backend/rag_engine.py`; dependency Chroma tùy
chọn ở `backend/requirements-legacy.txt`. Các handler Studio legacy trả 503;
sinh viên tiếp tục bị chặn 403. Không mở upload hoặc AI endpoint thay thế.

## 1. Legacy research ingestion — không chạy với CH05 MVP

```powershell
python scripts/ingest_chromadb.py
```

Dữ liệu vector database được lưu cục bộ tại `data/chroma_db/`.

## 2. Chạy Backend CH05 FastAPI

```powershell
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

*(Hoặc chạy trực tiếp bằng lệnh: `python -m backend.main`)*

- API Swagger Docs: http://localhost:8000/docs
- Health Ready: http://localhost:8000/api/v1/health/ready

### Biến chỉ dùng bởi `rag_engine.py` research cũ
- `RAG_ENABLE_QWEN_ENCODER`: `auto` (mặc định — tự dùng `Qwen/Qwen3-Embedding-0.6B` nếu có cache cục bộ, nếu chưa có sẽ dùng ChromaDB Metadata + Bilingual BM25 Hybrid) | `true` | `false`
- `OPENAI_API_KEY` / `GEMINI_API_KEY` / `OLLAMA_BASE_URL`: Tùy chọn bật LLM tổng hợp câu trả lời (nếu bỏ trống sẽ dùng Extractive Academic Synthesis bám sát trích dẫn nguồn, không bịa đặt).

## 3. Chạy Frontend (React + Vite)

```powershell
cd fe
npm install
npm run dev
```

Mở trình duyệt tại http://localhost:5173 (Vite tự động proxy `/api/v1` sang `http://localhost:8000`).

## VPS production preparation (Phase 6A)

Runbook: [VPS_DEPLOYMENT_GUIDE.md](../docs/pilot/VPS_DEPLOYMENT_GUIDE.md), tools: [deploy/vps](../deploy/vps/README.md).
Production dùng `requirements-runtime.txt`, Ubuntu24.04/Python3.12, non-root systemd, Uvicorn1worker loopback, Nginx HTTPS/SSE.
Không cài local embedding/Chroma. Bundle local bất biến + `RAG_IMAGE_SOURCE=r2`; cache writable, SQLite corpus read-only.
`APP_ENV=production` từ chối mock, thiếu keys/limits/TLS CA, provider chưa xác minh và evidence không bind đúng bundle/model/endpoint.
Production cần cả compatibility report SHA và Gemini live text/vision E2E report SHA; template cố ý fail closed khi chưa có6B.
Public `/api/v1/health/live` không DB/AI; `/health/ready` kiểm DB/runtime và chỉ trả status khi production.
Pilot có start/end timezone-aware≤24h, enable flag và root-owned closure marker. Accounting giữ cùng start-day/namespace qua nửa đêm/restart/rollback; không reset budget ngày mới.
Không sửa private DEV env để chạy thử production. Windows regression/mock measurements và cross-platform wheel resolution chưa chứng minh runtime Ubuntu24.04; xem implementation-status.

## Phase6A.1 — application source moved to an independent repository

This directory is retained as the research working-tree snapshot; it was not moved/deleted. Maintain production application code in `rag-pilot-backend` (local `D:/rag-pilot-backend`, GitHub target https://github.com/Tuakkiek/rag-pilot-backend). The current Git deployment guide and external-artifact configuration are in that repository. Old release-ZIP instructions here describe historical6A only. See [split report](../docs/pilot/repository-split-status.md).
