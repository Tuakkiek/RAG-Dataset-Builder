# Gold Evaluation Benchmark Dataset (Tài liệu Hướng dẫn & Đại học Quốc tế)

> **Mục tiêu:** Bộ dữ liệu đánh giá chuẩn (Gold Standard Evaluation) gồm 30 câu hỏi chuyên sâu phục vụ đo lường, kiểm thử khả năng truy xuất (Retrieval) và tổng hợp tri thức (Generation / Reasoning) của hệ thống RAG trên tập dữ liệu học thuật quốc tế và tài liệu hướng dẫn kỹ thuật AI.

---

## 1. Cấu Trúc Thư Mục & Tệp Bàn Giao

```text
data/evaluation/gold/
├── 08_tai-lieu-huong-dan-guides.jsonl      # 10 câu hỏi từ tài liệu hướng dẫn (ID: GOLD-08-001 -> GOLD-08-010)
├── 09_tai-lieu-dai-hoc-quoc-te.jsonl       # 20 câu hỏi từ 4 trường ĐH quốc tế (ID: GOLD-09-001 -> GOLD-09-020)
└── README.md                               # Đặc tả dữ liệu (Dataset Card) và thống kê phân bổ
```

- **Mã nguồn sinh & kiểm định tự động:** `scripts/build_gold_eval.py`

---

## 2. Đặc Tả Schema (Data Contract)

Mỗi bản ghi trong các tệp JSONL được chuẩn hóa theo cấu trúc sau:

| Trường | Kiểu dữ liệu | Bắt buộc | Mô tả |
| :--- | :--- | :---: | :--- |
| `id` | `string` | Có | Định danh chuẩn (`GOLD-08-xxx` hoặc `GOLD-09-xxx`) |
| `doc_id` | `string` | Có | Định danh tài liệu gốc khớp với `data/chunked/chunks.jsonl` |
| `chunk_id` | `string` | Có | ID chunk tham chiếu chứa bằng chứng khớp với `data/chunked/chunks.jsonl` |
| `document_title` | `string` | Có | Tên tài liệu / giáo trình dễ đọc |
| `question` | `string` | Có | Câu hỏi đánh giá chính |
| `query_variants` | `list[string]` | Có | 1–2 cách diễn đạt tương đương để test độ nhạy (robustness) của retrieval |
| `key_points` | `list[string]` | Có | Tiêu chí chấm điểm (Rubric): Các ý cốt lõi bắt buộc phải có trong câu trả lời |
| `answer` | `string` | Có | Câu trả lời chuẩn xác, chi tiết và có tính tổng hợp cao |
| `evidence` | `string` | Có | Đoạn trích dẫn nguyên văn 100% từ chunk (`exact substring`) |
| `page` | `integer` | Có | Số trang PDF (1-based) chứa thông tin |
| `question_type` | `string` | Có | Phân loại dạng câu hỏi (thuộc 5 nhóm ưu tiên) |
| `difficulty` | `string` | Có | Mức độ khó: `easy` \| `medium` \| `hard` |
| `language` | `string` | Có | Ngôn ngữ câu hỏi: `vi` (Tiếng Việt) hoặc `en` (Tiếng Anh) |
| `source_file` | `string` | Có | Đường dẫn tệp PDF gốc trong `data/01_raw/` |

---

## 3. Thống Kê Phân Bổ (Distribution Matrix)

### A. Phân bổ theo Ngôn ngữ (Language)
- **Tiếng Việt (`vi`):** 15 câu (50%)
- **Tiếng Anh (`en`):** 15 câu (50%)
- **Tổng cộng:** 30 câu (100%)

### B. Phân bổ theo Nguồn tài liệu & Trường đại học
| Nguồn tài liệu / Trường | Số câu | Tỷ lệ | Ngôn ngữ | Chủ đề chính |
| :--- | :---: | :---: | :---: | :--- |
| **08 - Hướng dẫn (Guides)** | 10 | 33.3% | 5 VI, 5 EN | RBM, GNNs, Deep Learning, VAE, Diffusion, RAG Framework, HAR |
| **09 - Cornell University** | 5 | 16.7% | 2 VI, 3 EN | Decision Trees, Entropy, Ockham's Razor, Adversarial Search, 8-puzzle |
| **09 - University of Maryland** | 5 | 16.7% | 3 VI, 2 EN | Automated Planning, Classical Planning, Forward Search, LAO*, UCB/UCT |
| **09 - MIT** | 5 | 16.7% | 2 VI, 3 EN | Propositional Logic, CNF, Horn Clauses, Search Classes, Minimax Payoffs |
| **09 - UC Berkeley** | 5 | 16.7% | 3 VI, 2 EN | Rational Decisions, Value Iteration, Variable Elimination, Interval Pruning |

### C. Phân bổ theo Mức độ khó (Difficulty)
- **`easy` (7 câu - 23.3%):** Tra cứu định nghĩa, công thức cơ bản và phân loại danh mục.
- **`medium` (16 câu - 53.3%):** Giải thích quy trình, so sánh kiến trúc và phân tích thuật toán.
- **`hard` (7 câu - 23.3%):** Chứng minh điều kiện toán học, hàm mất mát vi phân, hội tụ đơn điệu và cắt tỉa không gian tìm kiếm.

### D. Phân bổ theo Dạng câu hỏi (Question Types)
1. **Quy trình thực hiện một công việc:** 7 câu
2. **Hướng dẫn sử dụng phương pháp hoặc công cụ:** 5 câu
3. **Giải thích kiến thức chuyên ngành:** 7 câu
4. **Điều kiện áp dụng một phương pháp:** 5 câu
5. **So sánh các kỹ thuật hoặc cách tiếp cận:** 6 câu

---

## 4. Kiểm Định Chất Lượng (Quality Assurance)

Tất cả 30 bản ghi đã vượt qua quy trình kiểm thử toàn vẹn tự động (`scripts/build_gold_eval.py`):
1. **Khớp ID tài liệu:** `doc_id` và `chunk_id` khớp tuyệt đối với `data/chunked/chunks.jsonl`.
2. **Bằng chứng nguyên văn:** `evidence` được kiểm tra bằng hàm `assert evidence in chunk['text']`, đảm bảo là chuỗi con chính xác 100% trong văn bản trích xuất gốc.
3. **Độc lập ngôn ngữ:** Bằng chứng (`evidence`) luôn giữ nguyên ngôn ngữ gốc của văn bản tiếng Anh; câu hỏi và câu trả lời tiếng Việt được dịch và tổng hợp chuẩn học thuật.
