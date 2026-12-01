# Gold Evaluation Benchmark Dataset — Pro Max Edition (`01_sach` & `02_giao-trinh`)

> **Mục tiêu:** Bộ dữ liệu đánh giá chuẩn (Gold Standard Evaluation) gồm **30 câu hỏi** chuyên sâu (15 tiếng Việt, 15 tiếng Anh) và **60 biến thể truy vấn**, phục vụ đo lường toàn diện cả tầng **Retrieval** (Child Chunk, Multi-Chunk, Parent-Document, Document, Metadata-aware) lẫn tầng **Generation / Faithfulness** (Rubric `key_points`, `evidence_clean`, `must_not_claim`) trên nhóm sách tham khảo (`01_sach`) và giáo trình (`02_giao-trinh`).

---

## 1. Tệp bàn giao & mã nguồn kiểm định / benchmark

```text
data/evaluation/gold/
├── 01_sach.jsonl                    # 18 câu hỏi từ sách tham khảo (GOLD-01-001 .. GOLD-01-018)
├── 02_giao-trinh.jsonl              # 12 câu hỏi từ giáo trình (GOLD-02-001 .. GOLD-02-012)
└── README_01_02.md                  # Đặc tả schema Pro Max, phân bổ và kết quả benchmark
scripts/
├── build_gold_eval_01_02.py         # Sinh dữ liệu và kiểm định toàn vẹn tự động + pypdf
└── eval_retrieval_baseline.py       # Benchmark Okapi BM25 trên toàn bộ 82,604 chunks
reports/
└── gold_eval_01_02_baseline.md      # Báo cáo Hit@K / MRR@10 và chẩn đoán từng câu hỏi
```

---

## 2. Đặc tả Schema (Pro Max Data Contract — 20 trường)

Giữ tương thích ngược 100% với 14 trường chuẩn của nhóm (`08-09`) và mở rộng thêm 6 trường phục vụ đánh giá đa tầng (`parent_id`, `relevant_chunk_ids`, `section_path`, `evidence_clean`, `must_not_claim`, `reasoning_type`):

| Trường | Kiểu dữ liệu | Bắt buộc | Mô tả |
| :--- | :--- | :---: | :--- |
| `id` | `string` | Có | Định danh chuẩn (`GOLD-01-001`..`018`, `GOLD-02-001`..`012`) |
| `doc_id` | `string` | Có | Định danh tài liệu khớp với `data/chunked/chunks.jsonl` |
| `chunk_id` | `string` | Có | ID chunk chính chứa bằng chứng khớp với `data/chunked/chunks.jsonl` |
| `parent_id` | `string` | Có | ID parent chunk khớp `chunks.jsonl`, phục vụ chấm Parent-Document Retrieval |
| `relevant_chunk_ids` | `list[string]` | Có | Tập các chunk liên quan trong cùng tài liệu (bắt đầu bằng `chunk_id`) |
| `document_title` | `string` | Có | Tên sách / giáo trình đầy đủ, dễ đọc |
| `section_path` | `list[string]` | Có | Đường dẫn đề mục phân cấp lấy từ `chunks.jsonl` |
| `question` | `string` | Có | Câu hỏi đánh giá chính |
| `query_variants` | `list[string]` | Có | 2 biến thể diễn đạt (bao gồm biến thể khái niệm chống lộ công thức/từ khóa) |
| `key_points` | `list[string]` | Có | Rubric chấm điểm (3–5 ý cốt lõi bắt buộc có trong câu trả lời) |
| `answer` | `string` | Có | Đáp án chuẩn học thuật, chính xác theo ngữ cảnh tài liệu |
| `evidence` | `string` | Có | Trích đoạn nguyên văn 100% (`exact substring`) từ `chunk["text"]` |
| `evidence_clean` | `string` | Có | Trích đoạn đã chuẩn hóa chính tả/OCR cho LLM-as-a-Judge & hiển thị |
| `must_not_claim` | `list[string]` | Có | 2 ràng buộc phủ định chống suy diễn sai/bịa cho chấm Faithfulness |
| `page` | `integer` | Có | Số trang PDF thực tế (**1-based** = `page_start + 1`) |
| `question_type` | `string` | Có | Thuộc đúng 5 dạng ưu tiên |
| `reasoning_type` | `string` | Có | Phân loại suy luận: `conceptual_taxonomy`, `causal_mechanism`, `method_comparison`, `formula_interpretation`, `algorithm_steps`, `practical_application` |
| `difficulty` | `string` | Có | `easy` \| `medium` \| `hard` |
| `language` | `string` | Có | `vi` (15 câu) hoặc `en` (15 câu) |
| `source_file` | `string` | Có | Đường dẫn PDF gốc tồn tại trong `data/01_raw/` |

---

## 3. Thống kê phân bổ (Distribution Matrix)

### A. Theo nguồn & ngôn ngữ
| Nguồn dữ liệu | Số câu | Tiếng Việt (`vi`) | Tiếng Anh (`en`) | Số đầu tài liệu |
| :--- | :---: | :---: | :---: | :---: |
| `data/01_raw/01_sach` | 18 | 9 | 9 | 17 sách (9 EN + 8 VI) |
| `data/01_raw/02_giao-trinh` | 12 | 6 | 6 | 5 giáo trình (1 EN + 4 VI) |
| **Tổng cộng** | **30** | **15 (50%)** | **15 (50%)** | **22 tài liệu** |

### B. Theo 5 dạng câu hỏi ưu tiên (cân bằng đều 6 câu/dạng)
1. **Định nghĩa, khái niệm:** 6 câu
2. **Nguyên lý hoạt động:** 6 câu
3. **So sánh các phương pháp:** 6 câu
4. **Giải thích công thức, thuật toán:** 6 câu
5. **Vận dụng kiến thức:** 6 câu

### C. Theo mức độ khó (`difficulty`)
- `easy`: **7 câu** (23.3%)
- `medium`: **16 câu** (53.3%)
- `hard`: **7 câu** (23.3%)

---

## 4. Kết quả Baseline Retrieval trên toàn kho (`82,604` chunks)

Xem chi tiết tại [reports/gold_eval_01_02_baseline.md](../../../reports/gold_eval_01_02_baseline.md):

| Cấu hình (`Okapi BM25`) | Tập truy vấn | Granularity | Hit@1 | Hit@5 | Hit@10 | MRR@10 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| `text-only` | Primary Question (`N=30`) | `relevant_chunk_ids` | 56.7% | 90.0% | 93.3% | 0.690 |
| `text-only` | Primary Question (`N=30`) | `parent_id` | 63.3% | 93.3% | 96.7% | 0.736 |
| `text-only` | Query Variants (`N=60`) | `relevant_chunk_ids` | 40.0% | 56.7% | 66.7% | 0.470 |
| `text + metadata` | Query Variants (`N=60`) | `relevant_chunk_ids` | 40.0% | 63.3% | 71.7% | 0.489 |

---

## 5. Quy trình kiểm định & ghi chú dữ liệu PDF

```powershell
# 1. Kiểm định schema, chunk_id, parent_id, section_path, exact evidence và PDF page bounds
.\.venv-mineru\Scripts\python.exe -W ignore scripts\build_gold_eval_01_02.py --validate-only --verify-pdf

# 2. Chạy lại benchmark retrieval BM25 và cập nhật báo cáo
.\.venv\Scripts\python.exe scripts\eval_retrieval_baseline.py
```

> **Ghi chú kỹ thuật về `data/01_raw/02_giao-trinh/`:** Khi đối chiếu toàn bộ 59 PDF gốc bằng `pypdf`, một số tài liệu trong `02_giao-trinh` (`EN_TX_002`–`005` và `VI_TX_007`–`009`) có sự lệch pha giữa file PDF gốc và dữ liệu đã parse trong `data/mineru/` / `chunks.jsonl`. Bộ đánh giá này đã lọc và chỉ dùng các tài liệu khớp 100% giữa file PDF gốc và `chunks.jsonl` (`EN_TX_001`, `VI_TX_002`, `VI_TX_004`, `VI_TX_006`, `VI_TX_010`).
