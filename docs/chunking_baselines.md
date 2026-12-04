# Chunking Baselines: CH02 Fixed-size 512

Nguồn: toàn bộ 380 `structured_content.json` trong `data/mineru/`. Script đầu tiên hỗ trợ **fixed_size**, mặc định 512 token, overlap 0. Sliding Window và Recursive chưa được triển khai; CLI từ chối chúng để tránh gán nhãn sai cấu hình. Chưa thực hiện Gold mapping, embedding, indexing hay retrieval evaluation.

## Chạy

Từ repository root, với Python >= 3.11:

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-baselines.txt
.venv/Scripts/python.exe -m unittest discover -s scripts -p test_baseline_chunks.py -v
.venv/Scripts/python.exe scripts/build_baseline_chunks.py
.venv/Scripts/python.exe scripts/build_baseline_chunks.py --validate-only
```

Output mặc định: `data/chunking_baselines/fixed_512/`. Script từ chối ghi đè thư mục đã tồn tại; chạy lại bằng `--validate-only` hoặc chọn thư mục mới trong `data/chunking_baselines/` bằng `--output-dir`. Các cỡ fixed khác có thể chọn qua `--chunk-size 256` hoặc `800`, nhưng nhiệm vụ này chỉ tạo 512. `--expected-documents` mặc định 380, không bỏ qua tài liệu lỗi và không công bố build chưa hoàn tất. Chẩn đoán build lỗi được giữ trong thư mục ẩn `.fixed_512-building-*`.

## Nguồn có thẩm quyền và tiền xử lý

ID/title lấy từ bảng documents của `data/chunked/chunk_stats.json`, đối chiếu với ID/title trong các Child hiện hữu. Văn bản đầu vào chỉ được đọc từ MinerU; không cắt lại text của `chunks.jsonl`.

Tái sử dụng trực tiếp `flatten_pages`, `filter_blocks`, `update_heading_stack`, `normalize_block` trong `src/chunk_dataset.py`. Loại header/footer/page_number/index; giữ heading, text, bảng, công thức, caption/footnote và code đúng cách Adaptive đang chuẩn hóa. Chỉ nối các block đã chuẩn hóa một lần theo thứ tự nguồn bằng một dấu cách khi `continues_prev=true`, còn lại hai ký tự newline. Không dùng section/page làm ranh giới chia baseline. Không gọi thuật toán Adaptive hoặc lặp header bảng; việc lặp header ở Adaptive thuộc bước chia bảng, không thuộc tiền xử lý chung.

`preprocessing_audit.json` ghi kiểm tra config, số block raw/kept/excluded trên cả corpus và mức khớp nguyên block với Child đã lưu. Các block bị chia/ghép không nhất thiết xuất hiện nguyên vẹn trong một Child. Repository không lưu hash phiên bản tiền xử lý tại thời điểm sinh Adaptive; vì vậy báo cáo phân biệt kết quả đo hiện tại với điều không thể chứng minh về phiên bản lịch sử, không tuyên bố tất cả chuỗi đầu vào Adaptive giống từng byte.

## Quy tắc token và Unicode

Tokenizer `cl100k_base`; chuỗi giống special token trong nguồn được coi là văn bản thường (`disallowed_special=()`). Cửa sổ danh nghĩa lấy 512 token của toàn văn chuẩn hóa; không xét câu, đoạn, trang hay mục. Token BPE có thể chia giữa các byte của một ký tự. Script lùi điểm cuối tới ranh giới UTF-8 hợp lệ và kiểm tra lại số token của text độc lập không vượt 512. Không decode với replacement và không sửa nội dung để ép đủ 512.

Do đó, **512 là giới hạn tối đa**: chunk cuối và một số chunk khác có thể ngắn hơn do Unicode hoặc do token hóa lại. Mức lùi được ghi trong `boundary_adjustment_tokens`; các chunk ngắn không bị che giấu. `token_count` luôn bằng số token của chính text chunk sau encode; `source_token_count = token_end - token_start` là số token trong luồng toàn văn và có thể khác. Các khoảng token nguồn liên tiếp, không trùng và không thiếu.

Nối mọi text chunk theo thứ tự phải bằng chính xác toàn văn chuẩn hóa, gồm cả whitespace/separator. Text chunk không bị `.strip()`, không chèn lại dấu xuống dòng giữa chunk và không nhân đôi header bảng. Đây là chủ đích cần giữ khi đánh giá kích thước và ánh xạ Evidence.

## Schema và offset

`chunks.jsonl` chứa ID dạng `<doc_id>_FIXED512_C000001`, giữ nguyên **toàn bộ Document ID hiện hữu**, không rút ngắn về tiền tố như ví dụ minh họa. Không tạo Parent ID giả cho fixed-size.

- `char_start`, `char_end`: offset Unicode code point theo Python, 0-based, half-open `[start,end)` trên trường `text` của tài liệu tương ứng trong `documents.jsonl`. Không phải byte offset, UTF-16 offset, hoặc offset trên PDF/raw MinerU.
- `token_start`, `token_end`: khoảng 0-based half-open trên token stream của toàn văn chuẩn hóa.
- `page_start`, `page_end`, `page_indices`: chỉ số trang **0-based**. Có cả trang của metadata gắn với chunk; xem `source_blocks` để biết block cụ thể. Số trang PDF = page index + 1.
- Mỗi `source_blocks` giữ page_idx/source_index/type/bbox gốc, `block_char_start/end` là toàn khoảng của block đã chuẩn hóa; `char_start/end` là phần giao block–chunk trên toàn văn; `chunk_char_start/end` là phần giao tương đối trong text chunk. Một block dài có thể thuộc nhiều chunk với các khoảng khác nhau.
- Heading có thể trải qua nhiều section trong một chunk; trường `section_paths` lưu mọi đường dẫn liên quan.
- Ảnh không có caption vẫn được bảo toàn với anchor `char_start == char_end`, `metadata_only=true`. Anchor ở ranh giới thuộc cửa sổ bắt đầu tại đó; anchor cuối tài liệu thuộc chunk cuối. Metadata này không phải bằng chứng text. Image path giữ tương đối so với thư mục tài liệu MinerU.
- `images`, `tables`, `equations` là metadata của các block liên quan; khi một bảng/công thức trải qua nhiều chunk, metadata có thể lặp nhưng text không lặp.

`documents.jsonl` chứa toàn văn chuẩn hóa, SHA-256 của nguồn/toàn văn và vị trí mọi block, phục vụ truy vết độc lập. `chunk_stats.json` chứa thống kê, histogram token, từng tài liệu, tên tokenizer và phiên bản Python/tiktoken, hash mã nguồn và các file được bảo vệ. `errors.jsonl` rỗng khi build thành công. `--validate-only` đọc lại MinerU, tái tạo các chunk và metadata theo thứ tự, đối chiếu từng record và checksum đầu ra, cùng SHA-256 dữ liệu được bảo vệ.

## Tính bất biến và bước sau

Script chỉ ghi vào thư mục con riêng của `data/chunking_baselines/`. Hash trước/sau kiểm tra data/chunked, Gold gốc/processed/splits và toàn bộ release gold_eval_v1.0, 380 nguồn MinerU cùng mã nguồn chuẩn hóa. Các file này không bị sửa. Bộ fixed không có ánh xạ Gold sẵn: bước tiếp theo sẽ tạo mapping riêng, dùng quote và provenance trên toàn văn; không sửa Gold đã đóng băng.
