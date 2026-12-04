# All Chunking Pipeline

TASK-01 chuẩn bị năm dataset để so sánh chunking trên cùng 380 tài liệu MinerU tiếng Việt và tiếng Anh. Điểm xuất phát cho pipeline sau là `configs/chunking_experiments.json` và `data/chunking_baselines/datasets_manifest.json`. Tất cả đường dẫn trong cấu hình và manifest tính từ repo root.

| ID | Dataset | Quy tắc | Người đánh giá |
|---|---|---|---|
| CH01 | fixed_512 | Fixed tối đa 512, overlap 0. Dùng bản đã công bố | Trưởng nhóm |
| CH02 | fixed_256 | Fixed tối đa 256, overlap 0 | learncnttctut |
| CH03 | sliding_512_64 | Cửa sổ tối đa 512, overlap mục tiêu 64, stride mục tiêu 448 | minhthuy70 |
| CH04 | recursive_512_64 | Tối đa 512, ưu tiên separator tự nhiên, overlap mục tiêu 64 | NhutCNTT |
| CH05 | adaptive_child | Child hiện có, soft min 200, target 500, max 800 | tzaan-sc |

Tên CH02 trong thống kê Fixed 512 lịch sử tương ứng với CH01 của nhóm thực nghiệm này. Manifest mới ghi nguồn gốc của tên đó. CH05 tham chiếu trực tiếp Child. Pipeline đọc Parent để xác minh liên kết.

## Chạy và tiếp tục

Từ repo root, dùng Python 3.11+ với tokenizer trong `requirements-baselines.txt`. Môi trường cần có corpus, registry Adaptive, Fixed 512 và bộ artifact kiểm định của repo. Trên Windows có thể thay `python` bằng `.\.venv\Scripts\python.exe`. Trên Kaggle cần giải nén workspace vào nơi có quyền ghi để build. Các lệnh độc lập sau dùng cùng CLI.

~~~bash
python -m pip install -r requirements-baselines.txt
python scripts/build_all_chunks.py --dry-run
python scripts/build_all_chunks.py
python scripts/build_all_chunks.py --validate-only
python scripts/build_all_chunks.py --config configs/chunking_experiments.json
python scripts/build_all_chunks.py --methods CH01
python scripts/build_all_chunks.py --methods CH02
python scripts/build_all_chunks.py --methods CH03
python scripts/build_all_chunks.py --methods CH04
python scripts/build_all_chunks.py --methods CH05
python scripts/build_all_chunks.py --methods fixed_256 sliding_512_64
python -m unittest discover -s scripts -p "test_*.py" -v
~~~

Dry-run đối chiếu danh mục nguồn và hiển thị phương pháp sẽ build hoặc xác minh. Validate-only đọc lại MinerU, JSONL, manifest, checksum và thực hiện validation trong bộ nhớ. Log kết quả được in ra stdout. Chạy đầy đủ để công bố catalog và báo cáo năm phương pháp. Chạy riêng một phương pháp chỉ chuẩn bị hoặc kiểm định dataset được chọn.

Sau lỗi, chạy lại **cùng lệnh**. Dataset đã công bố được đối chiếu checksum, cấu hình và nội dung. Dataset chưa công bố được build trong staging mới. Lượt chạy giữ staging cũ để điều tra. Nếu thư mục đích đã có dữ liệu dở dang nhận dạng được, pipeline chuyển nó sang tên ẩn `.NAME-incomplete-…` trước khi công bố bản đã kiểm định. Checksum sai, cấu hình khác hoặc tệp không rõ nguồn gốc khiến lệnh trả mã lỗi. Hãy xác minh artifact gốc hoặc chọn dataset có ID, tên và đường dẫn mới cho một thực nghiệm khác. Khóa hệ điều hành ngăn hai lượt build đồng thời công bố vào cùng workspace.

## Nguồn và quy ước chung

1. Đọc từng `structured_content.json` theo thứ tự đường dẫn ổn định. Đối chiếu đúng tập đường dẫn, ID và tiêu đề từ registry Adaptive.
2. Gọi `preprocess` và `document_record` của builder Fixed 512. Các hàm trong `src/chunk_dataset.py` làm phẳng trang, loại header/footer/page_number/index, chuẩn hóa heading, bảng, LaTeX, code, ảnh và caption. Giữa hai block có nội dung, thêm một dấu cách khi `continues_prev` đúng, hoặc hai newline ở trường hợp còn lại. Đối chiếu hash văn bản từng tài liệu với thống kê lịch sử của CH01.
3. Token hóa toàn văn một lần bằng `cl100k_base`. Chuỗi giống special token được đọc như văn bản thường. Với từng token, đếm byte mở đầu code point UTF-8 để lập chỉ mục những ranh giới vừa là ranh giới BPE vừa là ranh giới ký tự. Chỉ cắt tại các vị trí này. Encode riêng lát cắt và lùi điểm cuối khi cần để giữ đúng giới hạn.
4. CH02–04 dùng chung luồng token, block spans và metadata. Mỗi dataset có `chunks.jsonl`, `documents.jsonl`, `chunk_stats.json`, `errors.jsonl` và `dataset_manifest.json`. Bản sao `documents.jsonl` đồng cấp phục vụ hợp đồng đọc hiện tại của mapper. Nguồn xây dựng từng bản là MinerU.
5. Kiểm tra từng tài liệu, đọc lại byte staging để đối chiếu hash, xác minh EOF, nguồn và số lượng. Chỉ công bố các thư mục sau khi validation của các dataset được chọn và đối chiếu SHA-256 sau chạy đều đạt.

### Ranh giới Fixed và Sliding

Fixed lấy tối đa S token từ điểm kết thúc trước. Mỗi điểm kết thúc phải an toàn và có số token độc lập ≤ S. Nối text theo thứ tự sẽ tái tạo nguyên văn, kể cả separator. CH01 đã công bố 326 chunk ngắn hơn 512 trước cuối tài liệu.

Với Sliding, gọi `start` và `end` là các chỉ số trên token stream của cửa sổ trước. Điểm bắt đầu mới là ranh giới an toàn đầu tiên tại hoặc sau `max(start + 1, end - 64)`. Điểm cuối mới tiến xa hơn điểm cuối trước. Khi cửa sổ hiện tại đã phủ hết nguồn, tài liệu kết thúc ngay. Các trường `actual_overlap_tokens` và `actual_stride_tokens` lưu kết quả thực tế; ở chunk đầu, overlap bằng 0 và stride là null.

### Ranh giới Recursive

CH04 chọn trực tiếp trên source spans. Trong vùng vừa với cửa sổ, thử lần lượt các loại separator, chọn vị trí hợp lệ xa nhất của loại đầu tiên giúp phủ thêm nội dung.

| Ưu tiên | Điểm cắt |
|---|---|
| Paragraph | Hai newline trở lên, kể cả khoảng trắng ngang giữa chúng. Bao ngoài block bảng/công thức/code vừa cửa sổ cũng là ranh giới ưu tiên |
| Line | Newline LF hoặc CRLF |
| Sentence | Sau chuỗi dấu câu `. ! ? … 。 ！ ？` cùng dấu ngoặc/nháy đóng, trước khoảng trắng hoặc EOF |
| Word | Trước hoặc sau cụm whitespace nếu trùng ranh giới token an toàn |
| Token | Ranh giới BPE an toàn gần nhất trong giới hạn |

Giữ nguyên mọi separator trong text nguồn. Điểm cắt nằm ở một trong hai phía của separator trắng hoặc sau dấu câu. Khi phần còn lại vừa cửa sổ, giữ nguyên đến EOF. Với overlap, thử lần lượt cùng các loại separator, chọn điểm đầu tiên từ vị trí mục tiêu đến trước điểm cuối cũ. Nếu không có, dùng vị trí token an toàn. Bỏ bớt overlap khi cần đủ chỗ cho block tiếp theo hoặc để tiến triển. Bảng, công thức và code vừa toàn bộ giới hạn được bảo vệ theo khoảng nguồn mở rộng ra hai ranh giới token an toàn. Mọi vị trí cắt bên trong block cấu trúc được thống kê theo Doc ID, số trang, source index, loại block và character offset trong `comparison.json`. Thuật toán dùng dấu câu chung cho tiếng Việt và tiếng Anh, do đó chữ viết tắt có dấu chấm cũng có thể là điểm cắt.

### Schema và metadata

- `chunk_id` gồm nguyên Doc ID, tag phương pháp/kích thước và số thứ tự trong tài liệu, bắt đầu từ 1. `doc_id`, `document_title` và `source_path` truy về đúng một tài liệu. Các baseline có danh sách `section_paths`.
- `text` là lát cắt chính xác trên trường `text` trong `documents.jsonl` cùng Doc ID. `char_start,char_end` đếm Unicode code point của Python. `token_start,token_end` đếm token của toàn văn. Cả hai đều 0-based, half-open. `source_token_count = token_end - token_start`; `token_count` là số token khi encode riêng `text`. Hai số có thể khác nhau.
- `source_blocks` lưu nguyên reference với page_idx, source_index, bbox, type, khoảng đầy đủ của block, phần giao tuyệt đối và phần giao tương đối trong chunk. Anchor metadata-only ở vị trí x thuộc các cửa sổ chứa x, ở EOF thuộc chunk cuối. `images`, `tables`, `equations` tổng hợp từ các block thực sự giao cửa sổ. `page_start,page_end,page_indices` là page index 0-based. Trang PDF bằng page index + 1.
- `boundary_adjustment_tokens` đo mức lùi từ điểm cuối danh nghĩa, có thể do ngữ nghĩa ở CH04. Các cờ `unicode_start_adjusted`, `unicode_end_adjusted` cho biết vị trí token mục tiêu không an toàn. `boundary_kind` cho biết quy tắc chọn điểm cuối. Stride và overlap đo trên luồng token nguồn.
- CH05 giữ schema Adaptive gốc với `chunk_id,parent_id,doc_id,text,source_blocks,page_start,page_end`. CH05 thiếu offset trên canonical text; tham chiếu Parent–Child được xác minh hai chiều. Quy tắc chia/ghép và lặp header bảng của Adaptive gây khác biệt nội dung tại biên. Manifest mô tả khả năng truy vết riêng.

## Đọc kết quả và dùng ở giai đoạn sau

Đọc lần lượt các entry có `validation_status=passed` trong catalog. Kiểm SHA-256 của `chunks_path`, lấy cấu hình, tokenizer, schema và `offset_capabilities`. Hash inventory nguồn tính trên bảng đường dẫn repo và SHA-256 của 380 JSON MinerU, tuần tự hóa JSON UTF-8 khóa sắp xếp. Manifest riêng của CH02–05 có thêm hash các tệp liên quan. Catalog giữ digest JSON của manifest đó. CH01 có entry trong catalog chung.

Khi đăng ký dataset lần đầu, `build_status` giữ nguồn gốc build hoặc reuse từ manifest riêng, kể cả khi tiếp tục sau lỗi công bố. `run_action=existing` cho biết lượt chạy đã đọc và xác minh một dataset hoàn chỉnh. `runtime` của baseline mới ghi phiên bản tạo dữ liệu. `verification_runtime` trong catalog ghi phiên bản thực hiện lần kiểm định hiện tại.

Với Evidence Mapping, đọc `chunks_path`, `documents_path`, `stats_path` của CH01–04. `documents.jsonl` giữ source hash, canonical text và block spans. `chunk_stats.json` giữ output hashes, normalizer hash và ba hash Adaptive mà `map_gold_evidence.py` đọc. Với CH05, dùng nhãn Child gốc và reference nguồn theo schema native. Với Embedding sau này, đọc ID và trường `text` của Child hoặc baseline theo manifest. Model revision trong config là null cho tới khi artifact Fixed 512 cung cấp revision đã xác nhận. Workspace này có notebook embedding lịch sử đọc `chunk_id` và `text`; `scripts/embed_dataset.py` được nhắc trong yêu cầu chưa có trong checkout.

Trong `reports/chunking_comparison/`, CSV/Markdown cho bảng so sánh, JSON cho chi tiết theo tài liệu, ngôn ngữ và chín nhóm tài liệu. Thời gian từng phương pháp tách phần xử lý/ghi chunk và phần validation/thu thống kê khỏi thời gian tiền xử lý dùng chung. Coverage kiểm tra hợp khoảng nguồn của từng tài liệu. Các số liệu chưa xác định được cho Adaptive dùng `not_available`. Kích thước vector và phần dữ liệu FAISS Flat là ước tính theo số chiều và kiểu lưu.

Để thêm cấu hình cùng họ phương pháp, chọn ID, tên dataset và output_dir riêng trong config rồi chạy thử bằng `--methods`. Với thuật toán mới, bổ sung vào selector, quy tắc ID, kiểm tra cấu hình và kiểm thử chuyên biệt trong `scripts/chunking_strategies.py`, `scripts/build_all_chunks.py` và `scripts/test_build_all_chunks.py`. Dataset phải vượt qua hợp đồng chung về token, metadata, offset và hợp khoảng trước khi bổ sung vào catalog dùng chung.
