# All Evidence Mapping Pipeline

TASK-02 ánh xạ cùng 171 Gold Evidence sang năm dataset được mô tả trong cấu hình chunking và dataset manifest. Mỗi thực nghiệm có 150 Gold Mapping, 30 Dev Mapping, 120 Test Mapping và 150 Query Variants Mapping. Các nhãn được định vị bằng nội dung và vị trí nguồn.

## Chạy

Từ repository root, dùng Python và tokenizer của TASK-01. Trên Windows có thể dùng môi trường hiện có.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py scripts/map_all_evidence.py --dry-run
& $py scripts/map_all_evidence.py
& $py scripts/map_all_evidence.py --methods CH02
& $py scripts/map_all_evidence.py --methods fixed_256 sliding_512_64
& $py scripts/map_all_evidence.py --resume
& $py scripts/map_all_evidence.py --validate-only
& $py scripts/map_all_evidence.py --validate-only --methods CH05
& $py scripts/map_all_evidence.py --config configs/chunking_experiments.json
& $py -m unittest discover -s scripts -p "test_*.py" -v
~~~

Tên phương pháp và Experiment ID đều được chấp nhận. Các đường dẫn artifact trong manifest tính từ repo root, nên cùng mã nguồn có thể dùng trên Windows, Linux và workspace Kaggle có quyền ghi. CLI có thể nhận catalog qua `--datasets-manifest`.

Khi chạy lại, pipeline kiểm checksum và tái tính mapping để đối chiếu. Dataset mapping hoàn chỉnh được tái sử dụng. Dataset chưa hoàn chỉnh được tạo trong staging mới, sau đó công bố bằng đổi tên thư mục. Thư mục đích dở dang được lưu dưới tên ẩn `.NAME-incomplete-…` để truy vết. Checksum, cấu hình hoặc thuật toán thay đổi làm lệnh trả lỗi. Một phương pháp thất bại được ghi trong `validation_summary.json`; các phương pháp độc lập khác tiếp tục xử lý. Chạy lại cùng lệnh hoặc thêm `--resume` để hoàn tất. Tệp `mapping_manifest.json` là dấu hiệu bộ mapping đã được công bố đầy đủ.

Dry-run kiểm cấu hình, checksum và liệt kê các thực nghiệm. Validate-only đọc nguồn và đối chiếu các artifact trong bộ nhớ, với kết quả qua stdout. Trạng thái thực nghiệm chứa mapping chưa giải quyết có `ready_for_evaluation=false`; lệnh toàn bộ trả lỗi nếu có bất kỳ thực nghiệm thất bại.

## Kiến trúc và nguồn dữ liệu

`configs/chunking_experiments.json` cùng `data/chunking_baselines/datasets_manifest.json` xác định dataset và checksum. Pipeline đối chiếu đủ năm entry, cấu hình, manifest riêng, số chunk và đúng tập 380 Document ID.

CH01 được đối chiếu với release, câu hỏi, câu trả lời, Evidence, quyết định review, MinerU, canonical documents và tất cả partition mapping. Kết quả tái tính phải khớp mapping lịch sử từng bản ghi. Các source spans đã được xác minh này trở thành nguồn chung của bước alignment cho CH02–05.

Các artifact dùng chung ở `data/evaluation/mappings/shared/` gồm `evidence_source_spans.jsonl`, `source_spans_manifest.json` và `localization_stats.json`. Mỗi Evidence có ID ổn định dạng `QuestionID_E000`, chỉ số Evidence, Doc ID, Child/Parent gốc, quote nguyên văn, page indices, source blocks, source spans, role, phương pháp và proof. Đây là dữ liệu dẫn xuất từ Gold v1.0.

`evidence_mapping_engine.py` tái sử dụng hàm union, intersection và các quy tắc của mapper cũ. Với CH02–04, mỗi chunk có khoảng ký tự thực tế. Bước alignment giữ tất cả chunk có giao dương với Evidence nguồn. Sliding và Recursive sử dụng offset trong dataset, kể cả khi stride hoặc overlap thay đổi.

## Adapter Adaptive Child

`adaptive_evidence_adapter.py` chọn mọi Child có reference đến ít nhất một block giao Evidence. Mỗi Child ứng viên được định vị bằng **toàn bộ text Child**, tập source blocks và các trang có text. Các trang chỉ có metadata ảnh được xử lý riêng khi kiểm tra nguồn. Việc định vị ưu tiên exact, normalized exact có kiểm soát, rồi source-block alignment từ mapper cũ.

Khi có nhiều occurrence, metadata và ngữ cảnh Child phải phân biệt được vị trí duy nhất. Một Child mơ hồ được đưa vào manual review và khiến thực nghiệm chưa ready. Các khoảng nguồn suy ra được lưu trong `adaptive_alignment.jsonl` với phương pháp, proof, source blocks và SHA-256 của text Child. Nhờ đó các chunk Adaptive có thể tham gia cùng phép tính coverage bằng canonical source spans.

Adapter đối chiếu nhãn suy ra với nhãn Child gốc theo từng câu hỏi. `adaptive_label_differences.json` lưu cả hai tập ID, ID thêm/thiếu và proof khi có khác biệt. Mọi giao nguồn hợp lệ vẫn được giữ theo quy tắc relevance chung. Metadata có Parent phục vụ xác minh quan hệ gốc.

## Schema dùng chung

CH02–05 có bộ tệp Gold, Dev, Test, Query Variants, Dev Query Variants, Test Query Variants, mapping stats, mapping errors, manual review và mapping manifest. CH01 được tham chiếu tại thư mục lịch sử `fixed_512/`. Thư mục dẫn xuất `fixed_512_adapter/` bổ sung schema dùng chung cho pipeline Evaluation. Catalog ghi cả đường dẫn lịch sử và adapter.

Schema kế thừa các trường từ mapper cũ.

- Cấp câu hỏi có `question_id`, `experiment_id`, `gold_version`, `chunking_method`, `split`, câu hỏi/câu trả lời gốc, ngôn ngữ, nhóm, nhãn Adaptive gốc, `relevant_chunk_ids`, `evidence_mappings`, `mapping_status` và hợp nguồn theo Doc ID.
- Mỗi Evidence có `evidence_id`, `evidence_index`, `original_evidence`, `doc_id`, role, `source_spans`, proof, `matched_chunks`, coverage, `minimum_chunks_for_full_coverage` và `repeated_covered_characters`.
- Mỗi matched chunk có ID, Doc ID, trang, `covered_spans`, `covered_characters`, coverage và `contains_full_evidence`. Với Adaptive có thêm proof alignment, với baseline có khoảng chunk.
- `match_type` kế thừa ý nghĩa lịch sử. `single_chunk` ở trường này cho biết có ít nhất một chunk chứa toàn bộ Evidence. Trường mới `alignment_type` phân biệt chính xác số chunk liên quan.

| alignment_type | Ý nghĩa |
|---|---|
| single_chunk | Chỉ một chunk giao Evidence |
| cross_chunk_required | Có nhiều chunk và cần kết hợp để phủ Evidence. Kiểm thêm status và số chunk tối thiểu để xác định có phủ đủ |
| multi_chunk_redundant | Có nhiều chunk liên quan và ít nhất một chunk chứa trọn Evidence |
| unresolved | Chưa có chunk giao được xác minh |

Character offsets đếm Unicode code point của Python, 0-based và half-open `[start,end)` trên `documents.jsonl` của canonical source. Page indices 0-based. PDF page bằng page index + 1. Source spans là hợp các đoạn trong cùng tài liệu và có thể không liên tục.

Số chunk tối thiểu dùng thuật toán tập phủ chính xác. Các điểm đầu/cuối chia Evidence thành các khoảng cơ sở. Quy hoạch động trên tập khoảng đã được phủ trả số chunk nhỏ nhất, hoặc null nếu chưa thể phủ đủ. Chi phí tăng theo số trạng thái phủ, nên phương pháp phù hợp với số matched chunk nhỏ của mỗi Evidence trong corpus hiện tại.

## Relevance và coverage

Binary relevance có cùng quy tắc cho cả năm thực nghiệm. Chunk relevant khi có giao ký tự thực sự với canonical Evidence đã xác minh. Một Evidence có thể có nhiều chunk chứa trọn. Tất cả ID hợp lệ được giữ trong nhãn và được loại trùng ở cấp câu hỏi.

Mapping Coverage của một Evidence bằng độ dài hợp các phần nguồn được matched chunk bao phủ, chia độ dài hợp source spans của Evidence đó. Hợp các khoảng đảm bảo giá trị nằm trong `[0,1]`.

Định nghĩa dùng cho Evidence Coverage@5 tương lai có phiên bản `labeled_source_character_union_v1`.

1. Nhóm source spans của toàn bộ Evidence đã gán nhãn theo Doc ID và lấy hợp từng nhóm.
2. Tổng độ dài các hợp đó là mẫu số.
3. Chọn các matched chunks có ID xuất hiện trong kết quả truy xuất. Lấy hợp covered spans theo Doc ID.
4. Lấy phần giao với hợp Gold nguồn, cộng độ dài giữa các tài liệu, rồi chia mẫu số.
5. Tính trung bình theo câu hỏi trên split được đánh giá.

Hàm `question_coverage(row, retrieved_ids)` thực hiện phép tính này trên mapping đã xác minh. Các fixture kiểm tra coverage 0, một phần, toàn bộ, nhiều chunk trùng nhau và Evidence ở nhiều tài liệu.

Định nghĩa này đo mức bao phủ tập Evidence đã gán nhãn. Role `unclassified` tiếp tục áp dụng cho 161 Evidence. Các role direct, supporting, alternative kế thừa quyết định review. Các nhóm điều kiện trả lời chỉ được bổ sung khi có quyết định đã xác minh.

Overlap làm tăng số Relevant Chunk ID đại diện cho cùng ký tự nguồn. Khi sau này tính Recall theo Chunk ID, mẫu số chứa các ID này. Evidence Coverage tính trên ký tự nguồn và vì vậy có thể đạt đủ khi chỉ truy xuất một trong các chunk chứa cùng toàn bộ Evidence.

## Dev/Test và Query Variants

Mỗi Query Variant kế thừa nguyên mapping từ Question ID gốc. Các tệp Dev/Test giữ nguyên thứ tự release. Báo cáo `dev_test_overlap.json` phân biệt tài liệu chung, chunk chung và phần Evidence nguồn chung, với các cặp Question ID liên quan. Việc đánh giá cả hai split sử dụng toàn corpus 380 tài liệu. Khi phân tích nguy cơ leakage, cần xét cách nhóm dùng Dev để chọn cấu hình.

## Manifest và TASK-03

`data/evaluation/mappings/mappings_manifest.json` có một entry mỗi thực nghiệm. Đọc `paths.gold_mapping`, `paths.dev_mapping`, `paths.test_mapping` và các đường dẫn Query Variants để lấy schema dùng chung. Kiểm `artifact_sha256`, `manifest_sha256`, Gold checksum, dataset checksum và shared source checksum trước khi dùng. `mapping_engine` ghi checksum các script cố định quy tắc. `mapping_status` mô tả build/reuse và `validation_status` cùng `ready_for_evaluation` mô tả khả năng sử dụng.

TASK-03 đọc cấu hình embedding từ config trung tâm, lấy `dataset_path`, `chunk_count`, `dataset_sha256`, `document_input_field` và các trạng thái kiểm định. Document Embedding đọc trường `text` của dataset chunk, tách khỏi các artifact nhãn đánh giá. Model revision tiếp tục chờ xác nhận từ artifact embedding Fixed 512.

Các checksum đầu vào trước/sau và báo cáo nằm trong `reports/evidence_mapping_comparison/`. Đầu vào TASK-01 có inventory bảo vệ được tạo trước TASK-02. Kiểm định lại chunking dùng đúng phạm vi inventory lịch sử đó vì các mapping mới làm tăng tập tệp ở `data/evaluation/`. Lượt kiểm định trực tiếp ban đầu đã kiểm tra đủ 380 tài liệu trước khi gặp khóa Windows trên tệp khóa của mapping chạy đồng thời. Lượt kiểm định tiếp theo dùng inventory lịch sử ở chế độ đọc để xác minh toàn bộ.
