# QUY TRÌNH ĐÁNH GIÁ TẬP DỮ LIỆU CHO DỰ ÁN `RAG-Dataset-Builder`

> **Đối tượng áp dụng:** Kho dữ liệu RAG đa thể loại môn Trí tuệ Nhân tạo tại `D:\CNTT2311\NCKH\AI\RAG-Dataset-Builder`.  
> **Nguyên tắc cốt lõi (theo `road_map.md`):** *Luôn giữ phiên bản cũ để benchmark — Không kết luận chunk size tối ưu nếu chưa đo — Mọi so sánh thực nghiệm phải có kiểm định thống kê.*

---

## 0. HIỆN TRẠNG TẬP DỮ LIỆU CƠ SỞ (VERIFIED BASELINE SNAPSHOT)

Toàn bộ số liệu dưới đây được kiểm chứng trực tiếp từ hệ thống tệp, `data/chunked/chunk_stats.json`, `errors.jsonl`, `reports/` và `data/evaluation/gold/`:

| Thành phần | Hiện trạng kiểm chứng thực tế | Nguồn đối chứng |
| :--- | :--- | :--- |
| **Tài liệu gốc (`data/01_raw/`)** | `309` tệp PDF (trong đó còn `152` tệp mang tiền tố `DOC `, chưa chuẩn hóa `EN_`/`VI_`) | Quét `data/01_raw/**/*.pdf` |
| **Kho bổ sung (`TLieu-timthem/`)** | `65` tệp PDF tài liệu bổ sung chưa rà soát trùng lặp trước khi hợp nhất (tách riêng `2` tệp thống kê `thong_ke_tai_lieu.csv`/`.xlsx`) | Quét `TLieu-timthem/` |
| **Danh mục đổi tên (`metadata/`)** | `338` bản ghi (chưa khớp 1:1 với `309` PDF gốc và `380` thư mục MinerU) | `metadata/document_rename_catalog.json` |
| **Tài liệu MinerU (`data/mineru/`)** | `380` tài liệu (`structured_content.json` + `.md`), còn `28` thư mục tiền tố `DOC `; `failed_count: 0` khi chunk | `data/mineru/`, `chunk_stats.json` |
| **Báo cáo audit Parser (`reports/`)** | Báo cáo hiện có mới phủ `318` tệp `.md` (theo cây cũ `data/02_parsed`) và `319` tệp `structured_content.json` — **cũ hơn tập `380` docs hiện tại** | `reports/mineru_markdown_validation.csv`, `mineru_structured_content_audit.csv` |
| **Lọc nhiễu khối (`Block Filtering`)** | `524.010` raw blocks $\rightarrow$ giữ `431.230` (loại `92.780`: `41.439` `page_number`, `39.652` `header`, `10.901` `footer`, `788` `index`) | `data/chunked/chunk_stats.json` |
| **Child Chunks (`chunks.jsonl`)** | `82.604` chunks (`cl100k_base`: `min=1`, `max=800`, `avg=342.51` tokens; `17.976` `< 200` tokens [`21.76%`]; `6.716` `< 50` tokens [`8.13%`]) | `data/chunked/chunks.jsonl` |
| **Parent Chunks (`parents.jsonl`)** | `53.305` parents (`min=1`, `max=1.500`, `avg=530.89` tokens) | `data/chunked/parents.jsonl` |
| **Dữ liệu đa phương thức** | `16.715` chunks có ảnh (`has_image`), `4.758` có bảng (`has_table`), `20.058` có công thức (`has_equation`) | `data/chunked/chunk_stats.json` |
| **Cảnh báo phân đoạn (`errors.jsonl`)** | `464` cảnh báo (`390` `oversized_source_block_split`, `67` `table_header_not_detected`, `7` `metadata_only_block_without_text_neighbor`), `0` crash | `data/chunked/errors.jsonl` |
| **Tập kiểm thử vàng (`gold/`)** | `30` câu hỏi (`10` từ `08_guides`, `20` từ `09_dai-hoc-quoc-te`; `15` VI / `15` EN; mỗi câu có `query_variants` và `key_points`) | `data/evaluation/gold/README.md` |

---

## TỔNG QUAN LUỒNG ĐÁNH GIÁ 5 GIAI ĐOẠN

```mermaid
flowchart TD
    R0["data/01_raw (309) + TLieu-timthem (65 PDF) + data/mineru (380)"] --> G1["GĐ 1: Chuẩn hóa Naming, Dedup & Re-Audit 380 Docs MinerU"]
    G1 -->|PASS 380/380| G2["GĐ 2: Kiểm định Parent–Child (82.604/53.305) & 464 Warnings"]
    G1 -->|Còn file DOC / Lỗi parse| F1["Chuẩn hóa Catalog & Re-parse MinerU"]
    G2 -->|PASS toàn vẹn| G3["GĐ 3: Mở rộng Tập Vàng (Dev / Held-out Test + Unanswerable)"]
    G2 -->|Phát hiện lỗi chunk vụn| F2["Tạo Phiên bản B & Giữ nguyên Phiên bản A để so sánh"]
    G3 -->|Đủ độ phủ 9 thể loại| G4["GĐ 4: Benchmark Retrieval (Span-based) + Kiểm định Thống kê"]
    G4 -->|Chứng minh cải thiện p < 0.05| G5["GĐ 5: Đánh giá Đầu cuối (LLM-Judge hiệu chuẩn + Weighted Kappa)"]
```

---

## GIAI ĐOẠN 1: ĐÁNH GIÁ DỮ LIỆU GỐC & KẾT QUẢ BÓC TÁCH MINERU

### 1.1. Đồng bộ Naming Convention, Catalog & Chống trùng lặp
* **Khắc phục lệch đồng bộ hiện tại:** Rà soát và đối khớp 3 nguồn: `data/01_raw/` (`309` PDFs), `metadata/document_rename_catalog.json` (`338` mục) và `data/mineru/` (`380` thư mục).
* **Chuẩn hóa tên tệp còn tồn đọng:** Chuyển toàn bộ `152` tệp PDF trong `01_raw` và `28` thư mục trong `mineru` đang mang tiền tố `DOC ...` về đúng quy ước `<NGÔN_NGỮ>_<LOẠI>_<MÃ_SỐ>_<TÊN>` (`EN/VI`, `BK/TX/PP/TH/TR/SL/LN/GD/UM`).
* **Chống trùng lặp 2 tầng (trước khi nạp `TLieu-timthem/`):**
  * *Tầng nhị phân:* Quét **SHA-256** trên toàn bộ `data/01_raw/` và `65` tệp PDF trong `TLieu-timthem/` để loại bỏ tệp trùng tuyệt đối.
  * *Tầng ngữ nghĩa/văn bản:* Chạy **MinHash + Jaccard similarity** ($\ge 0.85$) trên văn bản trích xuất giữa các tài liệu cùng chủ đề (ví dụ giáo trình nội bộ và slide quốc tế) để phát hiện bản in trùng hoặc phiên bản tái bản.

### 1.2. Nâng cấp & Chạy lại Kiểm định Parser trên đủ `380` tài liệu (`data/mineru/`)
* **Làm rõ giới hạn hiện có của `scripts/validate_markdown.py` & `validate_dataset.py`:**
  * Hiện tại `validate_dataset.py` mặc định trỏ vào `data/02_parsed`, chưa trỏ vào `data/mineru/`; các báo cáo CSV hiện tại mới phản ánh `318`/`319` tệp cũ.
  * Hiện tại `validate_markdown.py` mới kiểm tra: page markers tăng tuần tự, heading `#{1,6}` vs `#{7,}`, đóng mở code fence, `$$` và `\(`/`\)`, đếm `[FIGURE:]`, và đối khớp số cột giữa dòng header với dòng `|---|` của bảng. Script **chưa kiểm tra**: (a) file ảnh `images/page_X_image_Y.jpg` có tồn tại vật lý trên đĩa hay không, (b) số cột của các dòng thân bảng Markdown, (c) cân bằng công thức inline `$...$`, (d) tính hợp lệ phân cấp của `section_path` trong `structured_content.json`, (e) **chất lượng OCR công thức toán học** và (f) **lỗi font Tiếng Việt (TCVN3/VNI/Mojibake)**.
* **Hành động bắt buộc ở GĐ 1:**
  1. Bổ sung kiểm tra toàn vẹn vật lý & cấu trúc: link ảnh trên đĩa, số cột từng hàng bảng, inline `$...$`, schema `structured_content.json`.
  2. **Kiểm định chất lượng OCR Công thức (`20.058` chunks `has_equation`) & Slide nhiều ảnh (`06_slide-bai-giang`):**
     * Kiểm tra cú pháp LaTeX nội khối: cân bằng `\left`/`\right`, `\begin{...}`/`\end{...}`, loại bỏ công thức rỗng (`$$ $$`) hoặc ký tự rác do lỗi nhận dạng ký hiệu toán học.
     * Thống kê các trang **Image-Only / Sparse-Text** trong `06_slide-bai-giang` (`2.290` chunks) và `16.715` chunks có ảnh để gắn cờ các trang thiếu caption/text mô tả phục vụ bước bổ sung VLM-captioning hoặc Multimodal Retrieval.
  3. **Kiểm định vệ sinh Tiếng Việt (Vietnamese Encoding & Diacritic Hygiene):** Quét các giáo trình/slide tiếng Việt (`VI_TX`, `VI_SL`) để phát hiện văn bản lỗi bảng mã cũ (TCVN3/VNI, ký tự Latin-1 lai ghép, tỷ lệ từ tiếng Việt hợp lệ bất thường hoặc mất dấu hàng loạt) ngoài chuẩn Unicode NFC thông thường.
  4. Chạy lại `python scripts/validate_dataset.py --root data/mineru --report reports/mineru_markdown_validation_v2.csv` cho đủ **380/380** tài liệu (`0` failure, `0` broken image links).

---

## GIAI ĐOẠN 2: ĐÁNH GIÁ CHẤT LƯỢNG PHÂN ĐOẠN PARENT–CHILD (`data/chunked/`)

Đây là giai đoạn kiểm định đầu ra cốt lõi của `src/chunk_dataset.py`.

### 2.1. Kiểm định toàn vẹn quan hệ Parent–Child & Schema (`100%` bản ghi)
Viết và chạy script kiểm định trên toàn bộ `chunks.jsonl` (`82.604` dòng) và `parents.jsonl` (`53.305` dòng):
1. **Toàn vẹn khóa ngoại 2 chiều:**
   * Mọi `chunk.parent_id` đều tồn tại trong `parents.jsonl`.
   * Tập `parent.child_ids` khớp 100% với danh sách `chunk_id` trỏ tới `parent_id` đó (`0` orphan chunk, `0` orphan parent, `0` trùng `chunk_id`/`parent_id`).
2. **Toàn vẹn Metadata & Tọa độ `bbox`:**
   * Mọi chunk có đủ trường bắt buộc, `page_start <= page_end`, `token_count` khớp khi đếm lại bằng `cl100k_base`, tọa độ `bbox` trong `source_blocks` thuộc đoạn `[0, 1]`.
   * Cờ `has_image`, `has_table`, `has_equation` nhất quán 100% với độ dài các mảng `images`, `tables`, `equations`.

### 2.2. Kiểm định phân bố độ dài Token & Nhóm `< 50` tokens
| Chỉ số cần kiểm định | Hiện trạng đo được | Đánh giá & Hướng xử lý khoa học |
| :--- | :--- | :--- |
| **Chunk vượt trần `> 800` tokens** | **`0 / 82.604` (`0.00%`)** | **Đạt tuyệt đối** |
| **Chunk trong khoảng chuẩn `[200, 800]`** | **`64.628 / 82.604` (`78.24%`)** | Ổn định (`avg = 342.51` tokens) |
| **Chunk dưới `min_tokens` (`< 200`)** | **`17.976 / 82.604` (`21.76%`)** | Tỷ lệ cao do biên section và trang bìa/mục lục |
| **Chunk siêu ngắn (`< 50` tokens)** | **`6.716 / 82.604` (`8.13%`)** | **Trọng điểm rà soát:** Ví dụ `EN_BK_001_..._C000001` (`28` tokens — trang bìa) |

* **Phân tích phân tầng `6.716` chunks `< 50` tokens:** Lấy mẫu phân tầng để định lượng tỷ lệ: *(i)* trang bìa / lời cảm ơn / tiêu đề cụt (`below_min_unmergeable_or_section_boundary`), *(ii)* chú thích ảnh/bảng đứng lẻ, *(iii)* nội dung tri thức thực sự. Không xóa/gộp cảm tính mà tạo **Phiên bản B** để đối chứng A/B ở Giai đoạn 4, giữ nguyên **Phiên bản A** làm mốc chuẩn.

### 2.3. Kiểm định `464` cảnh báo trong `errors.jsonl`
* **`oversized_source_block_split` (`390` ca):** Lấy mẫu kiểm tra các bảng và đoạn văn `> 800` tokens bị chia cắt (đặc biệt trong sách dày như `EN_BK_003`, `EN_BK_012`, `EN_BK_013`) xem tiêu đề cột có được bảo toàn sang các mảnh tiếp theo hay bị mất ngữ cảnh.
* **`table_header_not_detected` (`67` ca):** Kiểm tra khả năng hiểu nghĩa bảng khi thiếu dòng header chuẩn.
* **`metadata_only_block_without_text_neighbor` (`7` ca):** Rà soát 7 khối ảnh đơn độc xem có cần giữ làm metadata hay lọc khỏi chỉ mục dense text retrieval.

### 2.4. Kiểm định cân bằng độ phủ theo 9 thể loại (`chunks.jsonl`)
| Thể loại tài liệu | Số child chunks | Tỷ trọng | Vai trò trong kho dữ liệu |
| :--- | :---: | :---: | :--- |
| `02_giao-trinh` | 33.468 | 40.52% | Chủ lực (Giáo trình học thuật) |
| `01_sach` | 28.729 | 34.78% | Chủ lực (Sách chuyên khảo) |
| `04_luan-van-do-an` | 6.108 | 7.39% | Bổ trợ chuyên sâu |
| `09_tai-lieu-dai-hoc-quoc-te` | 5.650 | 6.84% | Học liệu chuẩn quốc tế (Cornell, MIT, UCB, UMD) |
| `07_tai-lieu-hoc-tap-notes` | 2.881 | 3.49% | Trung bình |
| `06_slide-bai-giang` | 2.290 | 2.77% | Trung bình (giàu hình ảnh, ít văn bản) |
| `05_bao-cao-ky-thuat` | 1.250 | 1.51% | Ít |
| `03_bai-bao-khoa-hoc` | 1.131 | 1.37% | Ít |
| `08_tai-lieu-huong-dan-guides` | 1.097 | 1.33% | Ít |

---

## GIAI ĐOẠN 3: KIỂM ĐỊNH, CHỐNG THIÊN KIẾN & MỞ RỘNG TẬP VÀNG (`data/evaluation/gold/`)

### 3.1. Siết chặt kiểm định Tập Vàng hiện tại (`scripts/build_gold_eval.py`)
Hiện tại `build_gold_eval.py` đã kiểm tra tự động: tồn tại `chunk_id`, khớp `doc_id`, `evidence in chunk["text"]`, `len(key_points) >= 3`, có `document_title`, và cân bằng `15 VI / 15 EN`. Cần bổ sung thêm **2 kiểm tra còn thiếu** để khớp 100% đặc tả:
1. **Strict Schema Check:** Kiểm tra tường minh sự tồn tại và kiểu dữ liệu của đủ **14 trường** trong `README.md` (`id`, `doc_id`, `chunk_id`, `document_title`, `question`, `query_variants`, `key_points`, `answer`, `evidence`, `page`, `question_type`, `difficulty`, `language`, `source_file`).
2. **Automated No-Leakage Check:** Tính độ trùng lặp n-gram (ví dụ **ROUGE-L / Jaccard 3-gram**) giữa `question` / `query_variants` và `evidence`; cảnh báo nếu độ trùng từ nguyên văn vượt ngưỡng cho phép (ví dụ $> 0.45$), bắt buộc paraphrase hoặc hỏi tổng hợp.

### 3.2. Khắc phục Thiên kiến Phủ, Thiên kiến Tuần hoàn (Circularity) & Tách Dev/Test
* **Vấn đề 1 — Lệch độ phủ:** `30` câu Gold hiện tại mới nằm ở `08_guides` (`10`) và `09_dai-hoc-quoc-te` (`20`), đại diện **8.17%** số chunks, trong khi **`01_sach` + `02_giao-trinh` chiếm 75.30% kho (`62.197` chunks)** lại chưa có câu Gold nào.
* **Vấn đề 2 — Thiên kiến tuần hoàn (Circular Evaluation) & Data Leakage:** Các câu Gold viết bằng cách đọc trực tiếp một chunk đơn lẻ trong `chunks.jsonl` dễ bị thiên vị về đúng ranh giới chunk của Phiên bản A. Đồng thời, dùng chung 1 tập câu hỏi để vừa tinh chỉnh chunker vừa báo cáo kết quả cuối cùng sẽ gây **overfitting**.
* **Kế hoạch mở rộng chuẩn NCKH (Tổng cộng `120` câu hỏi = `30` hiện có + `90` bổ sung mới gồm `70` có đáp án và `20` bất khả đáp):**
  1. **Viết câu hỏi độc lập với ranh giới chunk (`chunk-blind authoring`):** Với `90` câu bổ sung mới (`70` có đáp án + `20` bất khả đáp), người biên soạn đọc trực tiếp từ **tài liệu PDF/Markdown gốc** để đặt câu hỏi theo nhu cầu người học, ghi nhận `(doc_id, page, evidence)` trước khi ánh xạ sang chunk; trong `70` câu có đáp án mới bắt buộc có **15–20 câu Multi-hop / Cross-chunk** (thông tin trải qua $\ge 2$ đoạn/trang) và **15–20 câu chuyên biệt về Bảng (`has_table`) & Công thức (`has_equation`)**.
  2. **Phân bổ đại diện đủ 9 thể loại (`100` câu có đáp án):**
     * `02_giao-trinh` (VI & EN): `30` câu | `01_sach` (VI & EN): `25` câu.
     * `09_dai-hoc-quoc-te`: `20` câu (đã có) | `08_guides`: `10` câu (đã có).
     * `03_bai-bao`, `04_luan-van`, `05_bao-cao`, `06_slide`, `07_notes`: mỗi nhóm `3` câu (`15` câu).
  3. **Bổ sung tập câu hỏi Âm / Bất khả đáp (`20` câu Unanswerable / Adversarial):** Gồm `10` câu ngoài phạm vi kho (out-of-corpus AI topics mới không có trong 380 tài liệu) và `10` câu bẫy chi tiết sai lệch (near-miss) để đo tỷ lệ từ chối ảo giác (**Abstention Accuracy**).
  4. **Tách cứng 2 tập độc lập (phân tầng 30/70 đồng nhất cho cả Answerable và Unanswerable):**
     * **`Dev Set` (`36` câu = `30` Answerable + `6` Unanswerable):** Dùng để tinh chỉnh ngưỡng lọc `< 50` tokens và siêu tham số RRF.
     * **`Held-out Test Set` (`84` câu = `70` Answerable + `14` Unanswerable):** Niêm phong độc lập, chỉ mở khóa chạy đánh giá cuối cùng.

---

## GIAI ĐOẠN 4: BENCHMARK TRUY XUẤT THỰC NGHIỆM & KIỂM ĐỊNH THỐNG KÊ

*(Xây dựng script độc lập `scripts/eval_retrieval_baseline.py` để đánh giá khách quan trước khi tích hợp Vector DB).*

### 4.1. Thiết lập So sánh A/B Công bằng (Chunk-ID-Agnostic Evaluation)
* **Nguyên tắc sống còn khi so sánh Phiên bản A (`82.604` chunks) vs Phiên bản B (sau tinh chỉnh `< 50` tokens):**
  * Khi thay đổi logic gộp/lọc, các `chunk_id` sẽ thay đổi. **Tuyệt đối không** dùng `chunk_id` tĩnh của Phiên bản A để chấm cho Phiên bản B.
  * Mọi phiên bản chunking đều phải được chấm trên cùng một chuẩn **Evidence-Span Alignment** (quy đổi đồng nhất hệ quy chiếu trang `gold_page_idx = gold.page - 1` vì `chunks.jsonl` dùng `page_start`/`page_end` 0-based còn `gold/*.jsonl` dùng `page` 1-based):
    * **Đối với câu hỏi Single-chunk:** Một kết quả ở Top-$k$ là **Hit** khi đúng `doc_id`, giao thoa vùng trang (`page_start - 1 <= gold_page_idx <= page_end + 1`), và chứa nguyên văn `gold.evidence` (sau chuẩn hóa khoảng trắng) hoặc đạt token containment $\ge 0.85$.
    * **Đối với câu hỏi Multi-chunk / Oversized Split:** Đo **Bounded Top-$k$ Union Coverage ($k \le 5$)** — chỉ hợp nhất văn bản các chunks thuộc đúng `doc_id` và vùng trang hợp lệ trong phạm vi $k \in \{3, 5\}$ (không mở rộng lên $k=10$ để tránh thổi phồng Recall giả), tính đạt khi bao phủ $\ge 0.85$ `gold.evidence` **VÀ** bắt buộc báo cáo kèm **Context Evidence Density** (`matched_evidence_tokens / total_retrieved_tokens`) để phạt tình trạng nhồi ngữ cảnh nhiễu.
* **Ma trận 3 Baseline trên Held-out Test Set (`70` Answerable + `14` Unanswerable = `84` câu):**
  1. **Baseline 1 — BM25 (Lexical Search):** Kiểm chứng khả năng khớp thuật ngữ chính xác.
  2. **Baseline 2 — Dense Child Retrieval:** Nhúng `chunks.jsonl` bằng mô hình đa ngôn ngữ (ví dụ `BAAI/bge-m3` hoặc `Qwen/Qwen3-Embedding-0.6B`).
  3. **Baseline 3 — Hybrid (Dense + BM25 RRF) + Parent–Child (Small-to-Big):** Truy tìm trên child chunk, trả ngữ cảnh mở rộng theo `parent_id` trong `parents.jsonl`.

### 4.2. Chỉ số đo lường, Phân lớp & Kiểm định Thống kê
* **Các lát cắt phân tích bắt buộc:**
  * Tổng thể trên tập Answerable: `Hit Rate@1, @3, @5, @10`, `MRR@5`, `Recall@5`, `NDCG@10`.
  * **Cross-Lingual Recall Gap:** Chênh lệch hiệu năng giữa nhóm câu hỏi `vi` truy vấn tài liệu gốc `en` so với nhóm `en` $\rightarrow$ `en`.
  * **Query Robustness:** Độ ổn định giữa câu hỏi chính `question` và các biến thể `query_variants`.
  * **Multimodal Slice:** So sánh riêng độ chính xác trên tập câu hỏi liên quan đến `has_table` và `has_equation`.
* **Kiểm định ý nghĩa thống kê (Statistical Significance):**
  * Mọi chỉ số chính phải báo cáo kèm **Khoảng tin cậy 95% (95% Bootstrap CI, $B = 1.000$ lần lấy mẫu lặp)**.
  * Khi kết luận Phiên bản B thắng Phiên bản A hoặc Hybrid thắng BM25/Dense, bắt buộc kiểm định **McNemar's test** (cho chỉ số nhị phân `Hit@k`) và **Paired Bootstrap / Wilcoxon signed-rank test** (cho `MRR`, `NDCG`) với ngưỡng ý nghĩa **$p < 0.05$**.
* **Ngưỡng mục tiêu định hướng (được hiệu chỉnh lại sau Pilot Run trên `Dev Set`):** Kỳ vọng `Hit@5 >= 80%`, `MRR@5 >= 0.65`, `Cross-Lingual Gap <= 15%` (làm mốc tham chiếu định lượng, kiểm chứng thực tế qua Dev Set).

---

## GIAI ĐOẠN 5: ĐÁNH GIÁ ĐẦU CUỐI & THẨM ĐỊNH KHOA HỌC (NCKH)

### 5.1. Đánh giá tự động bằng LLM-as-a-Judge có Hiệu chuẩn (Calibrated RAGAS / Rubric)
Tận dụng trường `key_points` và `answer` trong tập Gold để đánh giá hệ thống đầu cuối trên `Held-out Test Set`:
* **Chỉ số đo lường:**
  1. **Context Recall (`key_points` coverage):** Tỷ lệ ý cốt lõi (`key_points`) có mặt trong Top-5 Parent chunks trả về.
  2. **Context Precision:** Mức độ ưu tiên xếp hạng các ngữ cảnh đúng ở vị trí đầu (kiểm chứng xem chunk `< 50` tokens có gây nhiễu Top-1..3 không).
  3. **Faithfulness & Abstention Accuracy:** Độ trung thực bám sát `evidence` trên **`70` câu Answerable** thuộc Held-out Test và **tỷ lệ từ chối đúng (Abstention Accuracy)** trên **`14` câu Unanswerable/Adversarial** thuộc Held-out Test (không bịa đặt câu trả lời khi không có bằng chứng).
  4. **Rubric Answer Score:** Điểm khớp các `key_points` so với `answer` chuẩn.
* **Kiểm soát thiên kiến của LLM-Judge (Bắt buộc cho bài báo NCKH):**
  * Cố định model giám khảo, `temperature = 0`, giữ nguyên prompt công khai trong phụ lục mã nguồn.
  * Tách rõ 2 chế độ chấm: *(a) Pointwise Rubric/Faithfulness* (chấm điểm độc lập từng câu trả lời theo `key_points`, kèm hướng dẫn chuẩn hóa độ dài để **chống Verbosity Bias**) và *(b) Pairwise A/B Comparison* (hoán vị ngẫu nhiên 2 chiều thứ tự cặp câu trả lời A–B / B–A để **chống Position Bias**).
  * **Hiệu chuẩn người–máy:** Tính tương quan **Spearman $\rho$** và **Quadratic Weighted Kappa ($\kappa_w$)** giữa điểm Pointwise LLM-Judge và điểm chấm tay của chuyên gia trên cùng một tập mẫu kiểm định; chỉ công bố điểm LLM-Judge khi đạt $\rho \ge 0.75$.

### 5.2. Thẩm định thủ công bởi Hội đồng / Nhóm Nghiên cứu (Human Audit)
* **Thiết kế lấy mẫu khoa học (`N = 90` mẫu):** Áp dụng **Lấy mẫu phân tầng hỗn hợp (Hybrid Stratified Sampling)** trên 9 thể loại — bảo đảm mỗi thể loại thiểu số (`03`, `05`, `06`, `07`, `08`) có ít nhất `5` mẫu, phần còn lại phân bổ tỷ lệ theo dung lượng thực tế (`01_sach` và `02_giao-trinh` chiếm ~`55` mẫu).
* **Quy trình chấm độc lập:**
  * Tối thiểu **2 người chấm độc lập** (blind review, không biết thuộc Phiên bản A hay B) chấm theo **thang thứ bậc 1–5** cho 3 tiêu chí: *(1) Độ sạch sau lọc `header/footer/page_number`*, *(2) Độ toàn vẹn bảng biểu & công thức LaTeX*, *(3) Tính mạch lạc của cặp Parent–Child*.
  * Mọi trường hợp chênh lệch $\ge 2$ điểm giữa 2 người chấm được chuyển qua **người phân xử thứ 3 (Adjudicator)** để chốt điểm đồng thuận.
* **Chỉ số đồng thuận (Inter-Annotator Agreement):** Do thang `1–5` là dữ liệu thứ bậc (ordinal), sử dụng **Quadratic Weighted Cohen's Kappa ($\kappa_w$)** (thay vì unweighted $\kappa$), yêu cầu **$\kappa_w \ge 0.75$** trước khi đưa số liệu vào báo cáo/bài báo NCKH.

---

## BẢNG CHECKLIST NGHIỆM THU & LỘ TRÌNH THỰC THI (`RAG-Dataset-Builder`)

> **Tách bạch Trạng thái Công bố Khoa học:** Bảng dưới đây phân định rõ giữa **(A) Phần đã có dữ liệu/công cụ thực thi trong repo** và **(B) Phần quy trình thiết kế mở rộng cần hoàn tất trước khi công bố kết quả NCKH**, bảo đảm tính minh bạch tuyệt đối trước Hội đồng.

| Giai đoạn | Hạng mục kiểm định | Công cụ / Script thực hiện | Ngưỡng đạt (DoD) | Trạng thái thực tế (`[Đã có]` / `[Cần chạy]`) |
| :---: | :--- | :--- | :---: | :--- |
| **1** | Đồng bộ Naming & Dedup SHA-256 + MinHash | Script audit `01_raw` (`309`), `TLieu-timthem` (`65` PDF), `mineru` (`380`) | `0` tệp trùng, `0` thư mục `DOC ` | `[Cần chạy]` Còn `152` raw & `28` mineru tên `DOC ` |
| **1** | Nâng cấp Validator (ảnh, bảng, `$...$`, LaTeX OCR, font VI) | `scripts/validate_dataset.py --root data/mineru` + `validate_markdown.py` | `0` failures trên đủ **`380` docs** | `[Đã có]` CSV cũ `318`/`319` — `[Cần chạy]` bản v2 cho `380` |
| **2** | Toàn vẹn `chunks.jsonl` $\leftrightarrow$ `parents.jsonl` | Script audit 2 chiều, `bbox`, flags, `cl100k_base` | `100%` khớp, `0` orphan | `[Đã có]` `chunks`/`parents`/`stats` — `[Cần chạy]` audit 2 chiều |
| **2** | Phân tích `17.976` `< 200` tok (`6.716` `< 50`) & `464` warnings | Soát `errors.jsonl` (`390` oversized, `67` header, `7` img) & lập bản B | Định lượng nhiễu, giữ bản A đối chứng | `[Đã có]` Định lượng (`8.13% < 50` tok) — `[Cần tạo]` bản B |
| **3** | Siết Schema 14 trường & No-Leakage tập Gold | Mở rộng `scripts/build_gold_eval.py` (thêm n-gram leakage check) | `100%` pass 14 trường + No-Leakage | `[Đã có]` 30 câu pass `evidence` — `[Cần bổ sung]` check 14 trường |
| **3** | Mở rộng Tập Vàng & tách Dev / Held-out Test | Bổ sung từ PDF gốc phủ đủ `01`–`09` + Multi-chunk + Unanswerable | `120` câu (`36` Dev / `84` Test) | `[Đã có]` `30` câu (`08`,`09`) — `[Cần mở rộng]` `90` câu mới |
| **4** | Benchmark Retrieval (Span-based, $k \le 5$, Density) + Stat Test | `scripts/eval_retrieval_baseline.py` (BM25 vs Dense vs Parent-Child) | 95% CI, McNemar/Bootstrap $p < 0.05$ | `[Lộ trình thực thi]` Chưa có script retrieval trong repo |
| **5** | LLM-Judge hiệu chuẩn & Human Audit ($\kappa_w$) | RAGAS (`key_points`) + Chấm mù `90` mẫu bởi $\ge 2$ chuyên gia | Judge $\rho \ge 0.75$, Human $\kappa_w \ge 0.75$ | `[Lộ trình thực thi]` Sẽ chạy sau khi chốt kết quả GĐ 4 |

### Thứ tự ưu tiên triển khai thực tế (Execution Order)
1. **Mốc 1 (Kiểm định tĩnh — chạy ngay trên dữ liệu có sẵn):** Nâng cấp `validate_markdown.py` (ảnh, LaTeX OCR, font VI) + chạy audit 2 chiều `chunks.jsonl` $\leftrightarrow$ `parents.jsonl` + chạy dedup SHA-256/MinHash trên `01_raw` (`309`) & `TLieu-timthem` (`65` PDFs).
2. **Mốc 2 (Chuẩn hóa Benchmark — chống thiên kiến):** Hoàn thiện bộ `120` câu Gold từ PDF gốc (tách cứng `36` Dev / `84` Test) và chạy script kiểm định 14 trường + No-Leakage.
3. **Mốc 3 (Thực nghiệm A/B & Thẩm định NCKH):** Xây dựng `scripts/eval_retrieval_baseline.py`, chốt Phiên bản A vs B trên `Dev`, đo kết quả cuối + `p < 0.05` trên `Held-out Test`, rồi thực hiện `Human Audit (N=90)` và hiệu chuẩn `LLM-Judge`.
