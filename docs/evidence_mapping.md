# Gold Evidence Mapping

Script: `scripts/map_gold_evidence.py`. Nguồn Gold duy nhất là release bất biến `data/evaluation/releases/gold_eval_v1.0/`, không dùng nhãn làm việc có thể thay đổi. Không chỉnh Gold, chunk, PDF/MinerU hoặc split.

## Chạy

```powershell
.venv/Scripts/python.exe -m unittest discover -s scripts -p "test_*.py" -v
.venv/Scripts/python.exe scripts/map_gold_evidence.py --gold-release data/evaluation/releases/gold_eval_v1.0 --chunks data/chunking_baselines/fixed_512/chunks.jsonl --method fixed_512 --output-dir data/evaluation/mappings/fixed_512
.venv/Scripts/python.exe scripts/map_gold_evidence.py --validate-only
```

CLI từ chối ghi đè một mapping đã tồn tại. Chọn output mới dưới `data/evaluation/mappings/` cho một run mới. `--dev-only --output-dir data/evaluation/mappings/<pilot_name>` dùng để kiểm tra quy tắc trên 30 câu Dev trước khi chạy toàn tập. Pilot là dữ liệu riêng; không thay đổi Dev/Test gốc. Các báo cáo tương ứng sinh ở `reports/evidence_mapping/<output_directory_name>/`.

## Hợp đồng đầu vào cho phương pháp Chunking khác

Engine không biết chunk dài 512 token hay stride bằng bao nhiêu. Cần cung cấp `chunks.jsonl`, `documents.jsonl`, `chunk_stats.json` cùng thư mục theo schema baseline hiện tại: Document ID ổn định; text chunk là lát cắt `[char_start,char_end)` của toàn văn chuẩn hóa; source_path, page_indices, source_blocks và khoảng giao block/chunk phải chính xác. documents.jsonl giữ toàn văn, block spans và SHA-256 từng MinerU. chunk_stats.json có output_sha256, runtime.normalizer_sha256 và protected_sha256_before của Adaptive. Đây là source-map adapter contract cho fixed/sliding/recursive tương lai, không phải tuyên bố đã tạo các bộ chunk đó.

Chunk có overlap hoặc gap vẫn dùng được: phần giao được hợp nhất để tính coverage; gap tạo coverage nhỏ hơn 1 và cảnh báo. Không tự tạo target Parent ID. Target IDs duy nhất, giữ nguyên ID từ file chunk; method là tên cấu hình thực nghiệm do CLI cung cấp, config thực tế cũng được lưu trong mapping_manifest.json. Cả corpus target được kiểm hash; các chunk của tài liệu chứa Evidence được kiểm tra text và provenance từng record. Không dùng token_index*512 để suy offset.

## Định vị

1. Đọc `quote` nguyên văn và kiểm nó là substring của Adaptive Child, đúng Doc/Parent và trang. Không dùng quote_clean để tìm nguồn.
2. Đọc MinerU và tái tạo canonical document bằng chính `preprocess` của build_baseline_chunks.py; đối chiếu toàn record với documents.jsonl. Offset là Unicode code point theo Python, 0-based, half-open. PDF page = page_idx + 1.
3. Tìm mọi exact occurrence, chỉ nhận khi các block chạm vào span đều nằm trong source_blocks của Child và tập page indices khớp Evidence. Khi còn nhiều vị trí trong cùng block, dùng nguyên văn Child làm ngữ cảnh; nếu vẫn còn nhiều vị trí thì báo ambiguity, không chọn occurrence đầu tiên.
4. Nếu exact không có candidate hợp lệ, cho phép NFC trên chuỗi base+combining marks và gom whitespace, giữ positional map ngược về nguồn gốc. Không casefold, bỏ dấu, xóa Markdown, sửa số liệu, toán tử hay công thức. Không gom whitespace khi quote có code fence hoặc span chạm block code, vì thụt dòng có thể là cú pháp. Các kiểu Unicode khác chưa hỗ trợ chắc chắn sẽ rơi về manual, không tự sửa nghĩa.
5. Nếu quote không liên tục, dựng lại chuỗi của các source block mà Child thực sự tham chiếu, theo thứ tự nguồn. Mỗi ký tự nội dung phải được xác nhận khớp exact hoặc NFC/whitespace exact và ánh xạ về offset. Joiner ảo giữa các block có thể được kiểm tra như whitespace nhưng không tính vào source spans/coverage. Không dùng cùng trang hoặc cùng block làm chứng cứ duy nhất.
6. Candidate mơ hồ/không xác minh được vào manual_review_required.jsonl với lý do, spans/candidate chunk chưa xác nhận; không thêm chúng vào relevant labels. Không dùng embedding, BM25, reranker hay similarity score.

## Schema đầu ra và cách dùng

Mỗi hàng gold_mapping có Question ID, split, câu hỏi/đáp án nguyên bản, nhãn Adaptive gốc, relevant_chunk_ids mới và evidence_mappings. Mỗi Evidence giữ original_evidence, quote, index, Child/Parent gốc, vai trò, phương pháp match, proof nội dung, source blocks/spans, phần giao từng chunk và coverage. Trường original_parent_id chỉ truy vết Adaptive, không phải target Parent.

`source_spans`/`covered_spans` cùng hệ tọa độ canonical document; một Evidence có thể gồm nhiều khoảng không liên tục. `source_character_count` tính hợp các khoảng được xác minh, có thể khác độ dài quote do whitespace/NFC hoặc joiner ảo. `quote_character_count` giữ độ dài quote gốc để kiểm toán. Không tính phần văn bản nằm giữa các khoảng rời và không cộng trùng overlap. Mỗi chunk có coverage riêng; không cộng coverage các chunk khi chúng overlap. Coverage toàn Evidence dùng union.

`status=complete` chỉ khi nội dung/vị trí được chứng minh và coverage=1. `partial`/`unmapped` có vị trí nguồn nhưng thiếu chunk bao phủ; `needs_manual_review` chưa xác định vị trí chắc chắn. `match_type=single_chunk/cross_chunk` phân biệt cách Evidence giao target chunks. Cấp câu có mapping_status, all_source_locations_verified, evidence_mean_coverage (tính cả Evidence chưa xác minh bằng 0), verified_source_coverage và verified_source_union_by_doc (union theo tài liệu). Không dùng verified_source_coverage một mình để kết luận đầy đủ khi all_source_locations_verified=false.

Vai trò Evidence chỉ kế thừa quyết định review đã có, khớp Question ID/Child ID/quote. Không có quyết định thì unclassified. Supporting/alternative được lưu cùng lý do và phạm vi đã rà soát; không suy mọi Evidence là đồng thời bắt buộc hoặc alternative thay toàn đáp án. evidence_groups để trống nếu dữ liệu chưa định nghĩa quan hệ AND/OR rõ ràng. Tương lai cần retrieval metrics có nhận biết vai trò; tập nhãn hợp thông thường không tự mô tả đủ điều kiện trả lời.

Query Variants giữ ID, index, query và kế thừa toàn mapping của câu gốc, không định vị quote lại. Dev/Test mapping dùng ID và thứ tự trong release. Nếu hai split cùng relevant target chunk thì báo chunk/cặp câu và phần giao Evidence nguồn riêng, không xóa nhãn hay chia lại split. Mapping Coverage khác Retrieval Evidence Coverage: nhiệm vụ này chưa có danh sách chunk do mô hình truy xuất.

## Kiểm định và khả năng tái lập

Manifest lưu SHA-256 release, target, canonical documents, MinerU, Adaptive/Parent, role decisions, mã nguồn, cấu hình, normalization/offset/coverage policy và hash mọi output (trừ chính manifest). Thời gian chạy là trường không xác định; nội dung JSONL và mapping_stats phải xác định. `--validate-only` tái tính tất cả mapping và so record/stats/checksum, kiểm dữ liệu bảo vệ trước/sau. Các output chính: gold/dev/test mapping, ba file query-variant mapping, stats, errors, manual list và manifest. Báo cáo có report.md, mapping_details.jsonl, verification_runs.json; log kiểm thử và rules_frozen.json bổ sung hồ sơ thực nghiệm.

Test Gold cũ trước đây thiếu fixture do bản upload tạm data/evaluation/split_manifest.json đã bị gỡ. Test làm việc hiện đọc manifest gốc trong release, xác minh bằng checksum release rồi giữ nguyên kiểm tra seed 42/ID/thứ tự. Không sửa, xóa hay skip test; bản test bên trong release vẫn bất biến.
