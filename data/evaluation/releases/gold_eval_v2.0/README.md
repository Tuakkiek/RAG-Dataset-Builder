# Gold Evaluation V2 — phân tầng theo số child chunks

## Mục tiêu và phạm vi

Bản V2 là một benchmark ứng viên gồm 150 câu hỏi được xây dựng từ 9 JSONL của V1 và `chunks.jsonl` trong `chunk_stats.zip` (82.604 child chunks). Không thay đổi corpus, embeddings, index hay parent chunks. Không sử dụng ranking CH01–CH05 để chọn câu hoặc sửa nhãn. Phân bổ câu hỏi theo phương pháp phần dư lớn nhất Hamilton: 52, 61, 2, 11, 3, 4, 5, 2, 10. Sách và giáo trình chiếm 113/150 câu (75,33%) so với 62.197/82.604 chunks (75,30%). Trong từng nhóm, đây là mẫu chọn có chủ đích từ đoạn văn có thông tin rõ ràng, không phải mẫu ngẫu nhiên xác suất đồng đều trên tất cả chunk.

- 83 câu mới từ sách và giáo trình; 65 câu giữ lại nội dung V1; 2 câu V1 được chỉnh lại (A* theo phạm vi phát biểu của tài liệu, và Value Iteration theo lời giải đề thi Fall 2013). Evidence của câu Horn clause cũng được mở rộng từ cùng chunk.
- 75 câu tiếng Việt và 75 câu tiếng Anh. Mỗi câu có đúng một variant được viết lại cùng ngôn ngữ và cố gắng giữ đủ phạm vi, tạo 300 query. Chọn một variant thay vì hai để giữ quy mô 300 query và tăng khả năng so sánh ghép cặp.
- DEV 30 (15 VI, 15 EN), TEST 120 (60 VI, 60 EN). Phân bổ theo nhóm bằng Hamilton; DEV ưu tiên câu V1. Toàn bộ 83 câu mới nằm trong TEST. Hai nhóm rất nhỏ (03, 08) không có DEV theo làm tròn tỷ trọng; không nên tối ưu riêng các nhóm này bằng TEST. Đây là question-level split, không phải document holdout. Vì V1 đã từng được đánh giá, phần TEST có câu V1 không phải holdout hoàn toàn độc lập; có thể báo cáo riêng 83 câu mới, nhưng chúng cũng cần được đóng băng trước thử nghiệm.
- Các câu dùng 117 tài liệu phân biệt. Tỷ lệ theo loại tài liệu là mục tiêu chính, không phải tỷ lệ theo chủ đề, độ khó, hay tần suất nhu cầu của sinh viên.

## Files

- `gold_evaluation_v2.jsonl`: 150 bản ghi chuẩn UTF-8, một bản ghi mỗi dòng. Đây là file chính.
- `01_sach.jsonl` ... `09_tai-lieu-dai-hoc-quoc-te.jsonl`: bản tách 9 nhóm, cùng các bản ghi như file chính; không nhập đồng thời cả file chính và 9 file nhóm.
- `queries.jsonl`: 300 query với ID duy nhất, `question_id`, `query_family` (`primary`/`variants`), `split`, `language`, `category`.
- `gold_mapping.jsonl`: nhãn source chunk tạm thời theo question ID và các ứng viên tương đương cần duyệt.
- `review_queue.jsonl`: 24 câu ưu tiên rà soát: ứng viên evidence trùng lặp, nhiều gold chunks, hoặc câu đã sửa cần kiểm định lại.
- `split_manifest.json`: 30/120 question IDs và seed; variants cùng split với primary.
- `distribution.csv`: phân bổ V1/V2, corpus và DEV/TEST.
- `validation_summary.json`: thống kê và kiểm tra kỹ thuật, gồm SHA-256 file ZIP nguồn.
- `checksums.json`: SHA-256 các file phát hành (trừ chính manifest checksum).

## Schema và tích hợp

`id` và `question_id` cùng là ID V2, `legacy_id` truy vết câu V1; câu mới có null. `question`, `answer`, `query_variants`, `language` dùng trực tiếp cho đánh giá. `origin`: `new_v2`, `reused_v1`, `revised_v1`. `chunk_id` là chunk nguồn chính, `relevant_chunk_ids` là danh sách nhãn nguồn ban đầu; `candidate_equivalent_chunk_ids` là ứng viên trùng đoạn evidence sau chuẩn hóa Unicode/case/dấu câu/khoảng trắng, không mặc định là relevance đã duyệt. `evidence` là danh sách object có `doc_id`, `chunk_id`, `parent_id`, `pages`, `quote`, `source_path`, `pdf_path` (null nếu không có đường dẫn PDF xác minh được). `pages` và `page_start`/`page_end` trong evidence đều 1-based; chunk gốc dùng page_idx 0-based. Với câu mới, pages là phạm vi chunk, không khẳng định chính xác vị trí từng dòng trên PDF. `source_path` là đường dẫn thực trong corpus structured_content; không tự đoán tên PDF. `reasoning_type` chỉ phản ánh số chunk được gán (single_chunk/multi_chunk), không phải xác nhận mức suy luận. `evidence_type` dựa trên các cờ modality của chunk, không khẳng định câu hỏi đòi hỏi hình/bảng/công thức. `evidence_language` suy từ thư mục nguồn, `difficulty` kế thừa hoặc gán heuristic, `question_type` phân loại sơ bộ. Cần duyệt trước khi dùng các nhãn này làm kết luận nghiên cứu.

Schema V2 thống nhất theo evidence list; các script V1 có thể cần adapter. Không tự động dùng child IDs cho mọi CH nếu mỗi phương pháp có cách chunk khác nhau. Với CH01–CH05, xây dựng lại mapping từ đoạn evidence/trang/ID nguồn theo từng cấu hình, dùng shared metrics engine của dự án. Không trộn nhãn V1 và V2 hoặc tái sử dụng split manifest V1 cho V2.

## Kiểm định và hạn chế

Đã kiểm tra sau khi sửa: 150 ID câu hỏi duy nhất, 300 query text duy nhất sau chuẩn hóa, mọi relevant child chunk ID tồn tại, mọi evidence quote khớp ít nhất một chunk được gán sau chuẩn hóa, mọi trang evidence giao với phạm vi trang chunk. Phát hiện 13 câu có ứng viên chunk khác chứa toàn đoạn evidence chuẩn hóa; chưa duyệt tương đương ngữ nghĩa đầy đủ, nhất là câu source-specific. Các nhãn hiện tại là `provisional_source_labels` và `annotation_status=needs_independent_review` — đây không phải qrels đầy đủ hoặc xác nhận độc lập bởi chuyên gia. Không dùng candidate IDs làm gold tự động. Với câu có nhiều evidence, cần phân biệt các nhóm evidence bổ sung bắt buộc và các chunk thay thế tương đương trước khi tính Recall/Coverage; không buộc tìm cả các bản sao nếu một bản sao đã đủ bằng chứng. Không có PDF gốc và ranking từng query để kiểm tra ảnh gốc, thực hiện pooling hoàn chỉnh hoặc đo mức tăng Retrieval; không khẳng định Hit@5 sẽ tăng. Nhiều câu mới ưu tiên đoạn văn rõ ràng, thiên về câu hỏi text có evidence đơn; không đảm bảo tỷ lệ hình/bảng/multi-hop đại diện corpus.

## Quy trình chạy

1. Giữ nguyên V1 và kết quả CH01–CH05 đã freeze.
2. Kiểm tra `review_queue.jsonl`, duyệt đầy đủ câu/đáp án/variant/evidence, đặc biệt các ứng viên trùng và nhóm nhiều chunk. Dùng pooling cân bằng top-K từ các hệ thống, đánh giá ẩn tên phương pháp và không bổ sung nhãn chỉ nhằm tăng chỉ số.
3. Đóng băng V2, mapping theo CH, DEV/TEST, checksum. Chỉ dùng DEV để chọn cấu hình; đánh giá TEST sau đó. Nếu sửa V2 sau khi nhìn TEST, cần phiên bản mới và holdout mới để xác nhận.
4. Chạy lại cùng cấu hình CH01–CH05 trên V2. Báo cáo V1/V2 riêng vì thành phần câu hỏi thay đổi. Trên V2 báo cáo primary/variants cùng question IDs, 83 câu mới riêng, VI/EN và nhóm nguồn. Với nhóm 2–5 câu chỉ diễn giải mô tả; nếu cần kết luận riêng, dùng V1 như tập bổ sung hoặc tạo benchmark cân bằng nhóm riêng.
