# All Embedding Pipeline

TASK-03 chuẩn bị một private package, Notebook Kaggle và các CLI để vector hóa năm dataset cùng bốn tập query. Dữ liệu chunk, Gold và Evidence Mapping là đầu vào bất biến. Sau khi có output hợp lệ từ Kaggle, script import sẽ tạo catalog embedding cho TASK-04.

## Chuẩn bị trên Windows

Chạy từ repository root với môi trường Python có NumPy.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py scripts/prepare_embedding_package.py
& $py scripts/prepare_embedding_package.py --validate-only
~~~

Package bàn giao ở `artifacts/kaggle/rag_embedding_all_v2/`. Upload file `artifacts/kaggle/rag_embedding_all_v2.zip` dưới dạng **Private Dataset** trên Kaggle. Notebook cần import riêng từ `notebooks/embed_all_datasets.ipynb`. Các thư mục và ZIP mang tên `rag_embedding_all` hoặc `rag_embedding_all_v1` là bản nháp còn được lưu sau khi lệnh dọn bị bộ kiểm tra tự động từ chối.

Script đối chiếu cấu hình, checksum chunk và mapping readiness. Document input dẫn xuất có đúng hai trường `chunk_id,text`, giữ thứ tự và text gốc. Query input chỉ có ID, text câu hỏi, language, split và original_question_id cho variant. Source checksum, derived-input checksum và checksum thứ tự ID nằm trong package manifest.

Package gồm năm document input, bốn query input, mã engine, requirements, resolved configuration và provenance đã rút gọn. Khi có artifact embedding tương thích, package mang theo các vector, ID mapping và manifest đã kiểm định để tái sử dụng.

## Revision và cấu hình

Cấu hình gốc `configs/chunking_experiments.json` tiếp tục có model_revision=null. Cấu hình dẫn xuất `configs/embedding_runtime.json` cố định revision đã xác nhận `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`. Cache metadata chính thức trong `configs/embedding_model_metadata.json` cho phép chuẩn bị package với revision này sau khi đã xác minh nguồn.

Model dùng last-token pooling, document prompt rỗng và query prompt lấy nguyên từ `config_sentence_transformers.json` tại commit đã cố định. Cùng prompt tiếng Anh được áp dụng cho cả hai ngôn ngữ. Mô hình hỗ trợ chiều 1.024 và context 32K. [Model card Qwen](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)

Engine sử dụng Transformers và PyTorch với left padding, SDPA, Float16 trên CUDA, inference mode và chuẩn hóa L2 bằng Float32. CPU được chọn chủ động dùng Float32. Khoảng sai số norm tuyệt đối là 1e-4. Token preflight dùng tokenizer riêng của Qwen, add_special_tokens=True và truncation=False. Query prompt được nối một lần ở bước tạo input cho tokenizer/encoder.

Nếu tìm thấy Fixed 512 đã hoàn tất, script kiểm tra cấu hình và nguồn, rồi kế thừa revision phù hợp của artifact đó trước khi resolve metadata. Các artifact khác chỉ được reuse khi toàn bộ contract khớp. Revision, input, dimensions, pooling, normalization, dtype hoặc checksum sai được ghi là incompatible. Checkpoint lịch sử thiếu bằng chứng về các hàng đã commit cần một run mới.

Trong checkout hiện tại, embedding cũ gồm 82.604 Adaptive vector có context_enriched=True và thiếu manifest xác nhận revision/input. Fixed 512 embedding hoàn chỉnh chưa hiện diện. Vì thế package hiện đưa cả năm dataset vào hàng chờ. Báo cáo chi tiết ở `reports/embedding_comparison/existing_embeddings_audit.json`.

## Tạo Dataset và Notebook trên Kaggle

1. Mở Kaggle Datasets, tạo Dataset mới, đặt quyền **Private**, upload ZIP package và lưu version.
2. Tạo Notebook mới và dùng chức năng import để mở `embed_all_datasets.ipynb`.
3. Dùng **Add Input** để thêm đúng private package. Nếu thêm nhiều package, điền một phần đường dẫn duy nhất vào `PACKAGE_HINT` ở cell cấu hình.
4. Chọn **Accelerator → GPU T4 x2** nếu tài khoản và môi trường hiện tại cung cấp lựa chọn này. Bật Internet để tải model/dependencies khi cache chưa có.
5. Kiểm tra `NUM_GPUS=2`, `INITIAL_BATCH_SIZE=16`, `SHARD_SIZE=2048`, `RUN_PILOT=True` và `RUN_MODE="full"` trong cell đầu.
6. Kiểm tra quota cùng runtime hiển thị trên tài khoản. `MAX_RUNTIME_MINUTES=600` và buffer 30 phút là cấu hình của pipeline. Điều chỉnh cho phiên hiện tại trước khi lưu.

Accelerator của interactive session và của version được lưu cần được kiểm tra trong Save Version/Advanced Options. Các lựa chọn tài nguyên và quota phụ thuộc môi trường Kaggle hiện tại. [Kaggle GPU guidance](https://www.kaggle.com/page/GPU-tips-and-tricks)

Notebook tạo virtual environment có quyền đọc system site-packages và cài dependencies trước khi chạy engine qua subprocess. PyTorch CUDA đang có trong image được giữ lại khi đáp ứng requirements. Mã inference chạy ngoài kernel Notebook nên dependency installation hoàn tất trước khi engine import thư viện.

Cell discovery cũng kiểm tra các artifact complete được gắn thêm qua Input. Artifact có schema embedding_v1 và cùng config, source checksum, derived input cùng thứ tự ID sẽ được tái sử dụng. Các trường cấu hình khác nhau được in ra để rà soát. Với Fixed 512 ở revision khác, hãy mang artifact đã xác minh về Local trước khi chuẩn bị package để pipeline có thể kế thừa revision phù hợp.

## Pilot và chạy qua đêm

Cell pilot mặc định kiểm tra 500 document chunk trên cả hai GPU, lấy mẫu xác định theo phân bố độ dài của năm dataset. Các probe tiếng Việt/Anh cố định được encode trên cả hai replica trước khi giao shard. Cosine tương ứng phải ít nhất 0,9999 và sai số tuyệt đối lớn nhất không vượt 0,005.

Để so sánh batch size, chỉnh `PILOT_BATCH_SIZES=[16,32,64]` hoặc thêm 128 trong cell đầu. Notebook đọc throughput và OOM từ các pilot. Ưu tiên các lượt không OOM, rồi throughput cao hơn. Batch thực tế được chọn cho full run được in ra. Pilot dùng document input. Các query của Test được vector hóa theo cấu hình đã cố định khi full run.

Khi muốn chạy riêng pilot, đặt `RUN_MODE="pilot"` rồi Save Version. Đọc `gpu_worker_stats.json`, `runtime_stats.json` và `embedding_comparison.json` trong output. Kiểm tra hai worker có tên GPU đúng, probe đạt, dimensions/norm đúng và số hàng hoàn thành khớp.

Để chạy đầy đủ, đặt `RUN_MODE="full"`, chọn **Save Version → Save & Run All**, xác nhận accelerator của version và theo dõi log của version đang chạy. Save & Run All khởi tạo một phiên sạch và chạy từ đầu xuống cuối. Quick Save lưu snapshot notebook cùng các lựa chọn lưu output hiện có. Interactive session là môi trường làm việc đang mở trong editor. [Kaggle Notebook documentation](https://www.kaggle.com/docs/notebooks)

## Scheduler, batch và checkpoint

Một worker được spawn trên mỗi GPU đã chọn, mỗi worker giữ một bản sao đầy đủ của model suốt vòng xử lý shard. Parent điều phối queue chung bằng cách giao shard tiếp theo cho worker rảnh. Mỗi shard có khoảng hàng và khoảng byte, checksum input, checksum ID, config fingerprint và thư mục checkpoint riêng.

Mỗi batch thành công được kiểm tra shape, Float32, finite, nonzero, norm rồi ghi vào tệp NPY riêng. Sau fsync và kiểm định readback, manifest batch được commit atomically. Các tệp chưa được checkpoint tham chiếu được giữ như dữ liệu chưa commit. Khi OOM, worker giảm batch rồi chạy lại đúng phần chưa hoàn tất. Nếu batch 1 vẫn lỗi, shard được ghi failed.

Trước soft deadline, parent ngừng giao shard mới và worker dừng tại biên batch. Run có thể là complete, partial hoặc failed. `resume_manifest.json` lưu đầy đủ kế hoạch và trạng thái. Một shard complete được kiểm SHA-256 trước khi bỏ qua. Những hàng chưa commit được xử lý lại.

Merge dùng memory-mapped NPY, đặt từng batch vào đúng global row_index. Các source shard liên tục, không thiếu và không trùng. Mỗi artifact chỉ được công bố khi vector, ID mapping và checksum đều qua validation. Shard nguồn tiếp tục được giữ để phục hồi và kiểm toán.

## Lưu output và resume qua phiên mới

Output chính ở `/kaggle/working/rag_embedding/full/` và ZIP cuối ở `/kaggle/working/rag_embedding_output.zip`. Giữ `run_manifest.json`, `resume_manifest.json`, resolved config, replica probes, checkpoints, documents và queries. Notebook Output đã lưu có thể được thêm làm Input ở version tiếp theo. [Kaggle Notebook documentation](https://www.kaggle.com/docs/notebooks)

Nếu run partial, tạo version tiếp theo với cùng package và shard size, dùng **Add Input** để gắn output đã lưu của version trước. Notebook tự tìm run tương thích, ưu tiên bản có nhiều hàng commit hơn và xác minh lại trước khi restore. Có thể dùng `RESUME_HINT` để chọn rõ một đường dẫn. Resume chấp nhận cả thư mục và ZIP. Một phiên bị chấm dứt trước khi lưu output cần được kiểm tra xem checkpoint thực tế nào còn tồn tại.

CLI tương đương trên Linux/Kaggle.

~~~bash
python scripts/embed_all_datasets.py --package /path/to/package --output /path/to/run --num-gpus 2
python scripts/embed_all_datasets.py --package /path/to/package --output /path/to/run --resume
python scripts/embed_all_datasets.py --package /path/to/package --output /path/to/new_run --resume-from /path/to/previous/run
python scripts/embed_all_datasets.py --package /path/to/package --output /path/to/run --validate-only
python scripts/embed_all_datasets.py --package /path/to/package --dry-run
python scripts/embed_all_datasets.py --package /path/to/package --output /path/to/pilot --pilot --limit 500
python scripts/embed_all_datasets.py --package /path/to/package --methods fixed_256 sliding_512_64
python scripts/embed_dataset.py --package /path/to/package --method fixed_512 --no-queries
python scripts/embed_queries.py --package /path/to/package --output /path/to/query_run --split all --include-variants
~~~

Chạy `--num-gpus 1` để dùng một GPU. Thiếu GPU được báo lỗi rõ ràng. `--device cpu` chọn CPU Float32 chủ động cho kiểm tra kỹ thuật hoặc workload được người dùng chỉ định. `--validate-only` kiểm artifact offline. Khi tất cả artifact đã hoàn thành và có token-preflight metadata phù hợp, reuse có thể hoàn tất mà không nạp model.

## Tải và import về Local

Từ version đã chạy, mở Output và tải `rag_embedding_output.zip`. Có thể tải thư mục run thay cho ZIP. Chạy từ repo root.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py scripts/import_embedding_artifacts.py --source artifacts/kaggle_outputs/rag_embedding_output.zip --validate-only
& $py scripts/import_embedding_artifacts.py --source artifacts/kaggle_outputs/rag_embedding_output.zip
~~~

Importer xác minh cấu hình, source dataset, derived input, thứ tự ID và vector. Các artifact complete trong một partial run có thể được import. Checkpoint chưa merge tiếp tục phục vụ resume. Artifact có checksum trùng được bỏ qua. Artifact khác checksum/cấu hình làm lệnh trả lỗi để người dùng kiểm tra hoặc chọn `--destination` mới. Giải nén ZIP được kiểm tra path traversal, đường dẫn tuyệt đối, drive Windows và symlink.

Document output ở `data/embeddings/<dataset>/embeddings.npy`, `chunk_ids.jsonl`, `manifest.json`. Query output ở `data/embeddings/queries/{dev,test,dev_variants,test_variants}/`, dùng `question_ids.jsonl` chứa đúng loại ID của từng tập.

`data/embeddings/embeddings_manifest.json` được tạo khi import, bao gồm vector path, ID mapping, dimension, dtype, model revision, normalization, validation và checksums. `ready_for_task04=true` đòi hỏi đủ năm document artifact cùng bốn tập query hợp lệ. Mỗi run cũng có `embeddings_manifest.json` và query manifest để phân phối độc lập.

## Kiểm thử và trạng thái thực tế

Unit tests dùng Mock Encoder và Mock Tokenizer trong thư mục tạm. Mock artifacts có cờ test_only_mock và importer production từ chối chúng. Bộ kiểm thử gồm hai tiến trình spawn, completion đảo thứ tự, OOM, corruption, cross-session resume, runtime stop, package privacy, ZIP safety và notebook thực thi tuần tự trên fixture.

Tokenizer Qwen thật đã được dùng để preflight toàn bộ input tại revision cố định. GPU integration và Kaggle acceptance run chờ thực hiện trên môi trường có accelerator. Thống kê GPU trong báo cáo local giữ pending/not_measured. Báo cáo inference thực tế được Notebook ghi vào output sau khi chạy.
