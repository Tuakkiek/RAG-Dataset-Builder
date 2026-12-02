# Gold Evaluation Baseline Report (`01_sach` & `02_giao-trinh`)

- **Kho dữ liệu truy xuất:** `82,604` chunks từ `data/chunked/chunks.jsonl`
- **Bộ đánh giá:** `30` câu hỏi chính (`18` sách + `12` giáo trình; `15 vi` + `15 en`) và `60` biến thể truy vấn (`query_variants`)
- **Thuật toán baseline:** Okapi BM25 (`k1 = 1.5`, `b = 0.75`), so sánh 2 cấu hình: `text-only` và `text + title/section`

## 1. Tổng hợp kết quả Retrieval Baseline

| Cấu hình | Tập truy vấn | Granularity | N | Hit@1 | Hit@3 | Hit@5 | Hit@10 | MRR@10 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| BM25 (text-only) | Primary Question | Exact `chunk_id` | 30 | 56.7% | 73.3% | 90.0% | 93.3% | 0.690 |
| BM25 (text-only) | Primary Question | `relevant_chunk_ids` | 30 | 56.7% | 73.3% | 90.0% | 93.3% | 0.690 |
| BM25 (text-only) | Primary Question | `parent_id` | 30 | 63.3% | 73.3% | 93.3% | 96.7% | 0.736 |
| BM25 (text-only) | Primary Question | `doc_id` | 30 | 83.3% | 90.0% | 93.3% | 96.7% | 0.881 |
| BM25 (text-only) | Query Variants | `relevant_chunk_ids` | 60 | 40.0% | 50.0% | 56.7% | 66.7% | 0.470 |
| BM25 (text-only) | Query Variants | `parent_id` | 60 | 41.7% | 55.0% | 61.7% | 71.7% | 0.501 |
| BM25 (text + metadata) | Primary Question | Exact `chunk_id` | 30 | 50.0% | 76.7% | 86.7% | 93.3% | 0.669 |
| BM25 (text + metadata) | Primary Question | `relevant_chunk_ids` | 30 | 50.0% | 80.0% | 86.7% | 93.3% | 0.672 |
| BM25 (text + metadata) | Primary Question | `parent_id` | 30 | 53.3% | 80.0% | 90.0% | 96.7% | 0.697 |
| BM25 (text + metadata) | Query Variants | `relevant_chunk_ids` | 60 | 40.0% | 50.0% | 63.3% | 71.7% | 0.489 |

## 2. Phân tích theo Nguồn, Ngôn ngữ và Độ khó (`BM25 text-only`, `relevant_chunk_ids`)

| Nhóm | Số câu | Hit@1 | Hit@3 | Hit@5 | Hit@10 | MRR@10 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Nguồn: `01_sach` | 18 | 50.0% | 77.8% | 94.4% | 100.0% | 0.678 |
| Nguồn: `02_giao-trinh` | 12 | 66.7% | 66.7% | 83.3% | 83.3% | 0.708 |
| Ngôn ngữ: `en` | 15 | 60.0% | 80.0% | 100.0% | 100.0% | 0.736 |
| Ngôn ngữ: `vi` | 15 | 53.3% | 66.7% | 80.0% | 86.7% | 0.644 |
| Độ khó: `easy` | 7 | 42.9% | 57.1% | 85.7% | 85.7% | 0.571 |
| Độ khó: `medium` | 16 | 62.5% | 81.2% | 93.8% | 93.8% | 0.740 |
| Độ khó: `hard` | 7 | 57.1% | 71.4% | 85.7% | 100.0% | 0.695 |

## 3. Chẩn đoán từng câu hỏi (`BM25 text-only`)

| ID | Lang | Diff | Primary Rank (`rel_chunk`) | Parent Rank | Doc Rank | Variant Ranks | Ghi chú |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| GOLD-01-001 | en | medium | 1 | 1 | 1 | 1, 2 | Strong lexical + semantic anchor |
| GOLD-01-002 | en | medium | 3 | 1 | 1 | 1, >20 | Variant tests semantic recall |
| GOLD-01-003 | en | easy | 4 | 4 | 1 | 9, 4 | Moderate lexical match |
| GOLD-01-004 | en | medium | 1 | 1 | 1 | 9, >20 | Variant tests semantic recall |
| GOLD-01-005 | en | easy | 2 | 2 | 1 | >20, >20 | Variant tests semantic recall |
| GOLD-01-006 | en | hard | 1 | 1 | 1 | 3, 1 | Strong lexical + semantic anchor |
| GOLD-01-007 | en | hard | 2 | 2 | 1 | 4, 11 | Variant tests semantic recall |
| GOLD-01-008 | en | easy | 1 | 1 | 1 | 7, 1 | Strong lexical + semantic anchor |
| GOLD-01-009 | en | hard | 5 | 5 | 1 | 10, >20 | Variant tests semantic recall |
| GOLD-01-010 | vi | medium | 2 | 1 | 1 | >20, 1 | Variant tests semantic recall |
| GOLD-01-011 | vi | hard | 6 | 6 | 6 | 1, 6 | Moderate lexical match |
| GOLD-01-012 | vi | easy | 1 | 1 | 1 | 15, 1 | Variant tests semantic recall |
| GOLD-01-013 | vi | easy | 4 | 4 | 1 | 1, 1 | Moderate lexical match |
| GOLD-01-014 | vi | medium | 2 | 2 | 2 | 5, >20 | Variant tests semantic recall |
| GOLD-01-015 | vi | hard | 1 | 1 | 1 | 1, >20 | Variant tests semantic recall |
| GOLD-01-016 | vi | medium | 1 | 1 | 1 | 1, 1 | Strong lexical + semantic anchor |
| GOLD-01-017 | vi | medium | 1 | 1 | 1 | 1, 2 | Strong lexical + semantic anchor |
| GOLD-01-018 | vi | hard | 1 | 1 | 1 | 1, 3 | Strong lexical + semantic anchor |
| GOLD-02-001 | en | easy | 1 | 1 | 1 | >20, 3 | Variant tests semantic recall |
| GOLD-02-002 | en | medium | 1 | 1 | 1 | >20, 16 | Variant tests semantic recall |
| GOLD-02-003 | en | medium | 4 | 4 | 4 | 19, >20 | Variant tests semantic recall |
| GOLD-02-004 | en | medium | 1 | 1 | 1 | 2, 11 | Variant tests semantic recall |
| GOLD-02-005 | en | hard | 1 | 1 | 1 | 1, 1 | Strong lexical + semantic anchor |
| GOLD-02-006 | en | medium | 1 | 1 | 1 | 1, 1 | Strong lexical + semantic anchor |
| GOLD-02-007 | vi | medium | 1 | 1 | 1 | 1, 1 | Strong lexical + semantic anchor |
| GOLD-02-008 | vi | easy | >20 | >20 | >20 | >20, >20 | Semantic gap (BM25 miss >10) |
| GOLD-02-009 | vi | medium | 1 | 1 | 1 | 4, 1 | Strong lexical + semantic anchor |
| GOLD-02-010 | vi | medium | 19 | 5 | 1 | >20, 9 | Semantic gap (BM25 miss >10) |
| GOLD-02-011 | vi | medium | 4 | 4 | 2 | 1, 1 | Moderate lexical match |
| GOLD-02-012 | vi | medium | 1 | 1 | 1 | 1, 11 | Variant tests semantic recall |

## 4. Nhận xét kỹ thuật cho đội phát triển RAG

- **Giá trị của Parent-Document & Metadata Retrieval:** So sánh `Exact chunk_id` với `parent_id` và cấu hình `text + metadata` cho thấy tác động trực tiếp của cấu trúc phân cấp tài liệu (`section_path` + `document_title`) khi tìm kiếm trong kho `82,604` chunks.
- **Các ca cần Dense / Hybrid Embedding (`BM25 rank > 10`):** `GOLD-02-008, GOLD-02-010` là các ca kiểm thử tốt để đo độ nhạy ngữ nghĩa khi từ khóa bề mặt không trùng khớp trực tiếp.
- **Kiểm soát Hallucination:** Mỗi mẫu đều đính kèm `key_points`, `evidence_clean` và `must_not_claim` sẵn sàng cho pipeline chấm tự động bằng LLM-as-a-Judge.
