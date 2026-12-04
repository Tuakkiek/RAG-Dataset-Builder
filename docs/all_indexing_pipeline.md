# All Vector Indexing Pipeline

Trạng thái bàn giao TASK-04 là `implementation_complete` và `full_indexing_pending`. Mã nguồn và fixture tests đã hoàn tất. Document Embedding thực tế đang được tạo trên Kaggle và cần import về Local trước khi xây index.

## Chạy bằng Git Bash sau khi import TASK-03

Từ Git Bash trên Windows, chạy lần lượt.

~~~bash
cd /d/RAG-Dataset-Builder

./.venv/Scripts/python.exe -m pip install -r requirements-indexing.txt

./.venv/Scripts/python.exe scripts/build_all_indexes.py --dry-run
./.venv/Scripts/python.exe scripts/build_all_indexes.py
./.venv/Scripts/python.exe scripts/build_all_indexes.py --validate-only
~~~

Lệnh build mặc định xử lý toàn bộ năm phương pháp từ config trung tâm và dataset manifest. Các vector dự kiến sau khi import thành công gồm CH01 55.409, CH02 110.623, CH03 63.234, CH04 70.585 và CH05 82.604, tổng cộng 382.455 vector.

Nếu chưa import, thực hiện bước TASK-03 với ZIP output đã tải về rồi chạy các lệnh trên.

~~~bash
./.venv/Scripts/python.exe scripts/import_embedding_artifacts.py \
  --source artifacts/kaggle_outputs/rag_embedding_output.zip --validate-only

./.venv/Scripts/python.exe scripts/import_embedding_artifacts.py \
  --source artifacts/kaggle_outputs/rag_embedding_output.zip
~~~

FAISS CPU 1.16.0 và NumPy là dependencies của indexing. Engine tái sử dụng bộ đọc/kiểm định artifact của TASK-03, nên inference libraries và GPU phục vụ Embedding có thể hoạt động độc lập với bước indexing.

## Input Validation

Các đầu vào gồm ba manifest/config và các artifact mà chúng tham chiếu.

- `configs/chunking_experiments.json`.
- `configs/embedding_runtime.json`.
- `data/chunking_baselines/datasets_manifest.json`.
- `data/embeddings/embeddings_manifest.json`.
- Manifest, ma trận vector và ID mapping của từng Document Embedding.
- Dataset chunk gốc của từng phương pháp.

Preflight yêu cầu đủ năm Document Embedding trong aggregate manifest do importer TASK-03 tạo ra. Kiểm tra toàn bộ input diễn ra trước khi tạo thư mục index. `--methods` vẫn sử dụng preflight chung cho đủ năm bộ.

Validation đối chiếu checksum config/catalog, tên và ID thực nghiệm, trạng thái complete/passed, source checksum, số hàng, dimensions, model revision đã cố định và toàn bộ cấu hình embedding dùng chung. Model revision, document input field, pooling, prompt, dtype và normalization phải khớp runtime config.

Mỗi ma trận phải có đúng shape `[chunk_count, dimension]`, dtype Float32, các giá trị finite, vector khác zero và L2 norm trong atol=1e-4. Từng row_index và Chunk ID được kiểm tra với dataset nguồn. SHA-256 của input dẫn xuất `chunk_id,text` được tái tính để xác minh text thuần và thứ tự nguồn.

Các artifact context_enriched hoặc test_only_mock bị từ chối. Engine chỉ đọc đường dẫn đã đăng ký trong imported embedding catalog. Các tệp legacy dưới `data/embeddings/qwen3_text/` tiếp tục là dữ liệu lịch sử riêng. Query embeddings có vai trò phục vụ bước tìm kiếm/đánh giá tiếp theo, còn năm index được xây từ Document Embeddings.

## IndexFlatIP và cosine

Mỗi phương pháp có một CPU `faiss.IndexFlatIP(d)`. Các vector được add tuần tự theo thứ tự embedding, theo batch mặc định 8.192 hàng. Vì embedding đã chuẩn hóa L2, inner product được sử dụng cho cosine similarity theo cấu hình thực nghiệm. [FAISS metric documentation](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances)

Engine giữ nguyên từng giá trị Float32 của vector đầu vào. FAISS ID là chỉ số hàng liên tiếp từ 0. Tệp `chunk_ids.jsonl` được sao chép nguyên byte từ embedding ID mapping. Consumer dùng row ID do FAISS trả về để lấy Chunk ID ở cùng hàng.

Một phương pháp được xử lý tại một thời điểm. Ma trận NPY được đọc bằng memory map và add theo batch, giúp giới hạn lượng dữ liệu phụ trong RAM. `IndexFlatIP` giữ toàn bộ vector trong RAM. Phần dữ liệu chính của một index có kích thước xấp xỉ `n × d × 4` byte, ngoài header và ID mapping.

## Serialization và validation

FAISS được ghi/đọc qua Python IO callbacks để dùng được đường dẫn Unicode trên Windows và Linux. Các API serialize/deserialize của FAISS đọc và ghi index CPU. [FAISS index IO](https://github.com/facebookresearch/faiss/wiki/Index-IO,-cloning-and-hyper-parameter-tuning)

Checksum của index được xác minh trước khi gọi native reader. Sau khi đọc lại, engine kiểm tra IndexFlatIP, inner-product metric, is_trained, dimension và ntotal. Toàn bộ vector được reconstruct theo batch và phải giống từng giá trị Float32, đúng vị trí hàng trong ma trận đầu vào.

Tối đa ba vector document được chọn theo vị trí xác định làm structural smoke probes. Top-k score được so với phép nhân NumPy cùng dữ liệu, atol=1e-5. Các trường hợp điểm bằng nhau được kiểm tra bằng score, vì thứ tự row ID trong nhóm tie có thể khác. Các probe xác minh cấu trúc index và serialization.

## Cấu trúc output

Sau khi build thành công, output mặc định có dạng sau.

~~~text
data/indexes/
├── fixed_512/
│   ├── index.faiss
│   ├── chunk_ids.jsonl
│   └── index_manifest.json
├── fixed_256/
├── sliding_512_64/
├── recursive_512_64/
├── adaptive_child/
├── indexes_manifest.json
└── indexing_summary.json
~~~

Manifest riêng lưu config index, fingerprint đầu vào, checksum embedding/ID/source, model config, count, dimension, runtime FAISS/NumPy, checksum engine và kết quả validation. `indexes_manifest.json` tập hợp đường dẫn, checksum và trạng thái của năm bộ. Các đường dẫn output trong catalog tính từ thư mục index root.

## Resume và chạy riêng

~~~bash
# Tiếp tục sau lỗi
./.venv/Scripts/python.exe scripts/build_all_indexes.py --resume

# Xử lý một phương pháp
./.venv/Scripts/python.exe scripts/build_all_indexes.py --methods CH02

# Entry point cho một index
./.venv/Scripts/python.exe scripts/build_index.py --method fixed_512

# Kiểm định một phương pháp
./.venv/Scripts/python.exe scripts/build_all_indexes.py --methods CH02 --validate-only

# Chọn output mới cho input/cấu hình khác
./.venv/Scripts/python.exe scripts/build_all_indexes.py --output-dir data/indexes_v2
~~~

Một index hoàn chỉnh được kiểm định rồi reuse. Build mới ghi vào staging ẩn và chỉ công bố sau khi validation thành công. Staging lỗi được lưu cùng failure.json. Chạy lại tạo staging mới cho phần chưa hoàn tất.

Index đã công bố nhưng checksum hoặc input binding khác làm lệnh trả lỗi. Có thể chọn output mới sau khi xác định thay đổi hợp lệ. Nếu thư mục đích dở dang xuất hiện từ thao tác sao chép ngoài pipeline, engine giữ thư mục đó và yêu cầu output mới. Các index còn lại vẫn được xử lý khi một phương pháp lỗi; lệnh tổng thể trả mã lỗi và ghi rõ failed status.

Catalog tổng hợp được tạo lại từ các index riêng đã được xác minh. Chạy subset giữ các entry có trước và đánh dấu pending cho phương pháp chưa có index. Default run chỉ báo complete khi đủ năm bộ. Validate-only kiểm định artifact và catalog tại chỗ với output qua stdout.

Các tham số `--root`, `--embeddings-dir`, `--output-dir` và `--batch-size` cho phép chọn workspace, input/output và kích thước batch. Output phải là thư mục index riêng, có vị trí tách khỏi các đầu vào được bảo vệ.

## Kiểm thử

~~~bash
./.venv/Scripts/python.exe -m unittest discover -s scripts -p "test_vector_indexing.py" -v
./.venv/Scripts/python.exe -m unittest discover -s scripts -p "test_build_all_indexes.py" -v
./.venv/Scripts/python.exe -m unittest discover -s scripts -p "test_*.py" -v
~~~

Các fixture vector nhỏ được tạo trong TemporaryDirectory. Kiểm thử dùng FAISS CPU thật, bao gồm serialization đường dẫn Unicode, so sánh NumPy, reconstruct toàn bộ vector, tie/single-row, ID order, checksum, revision, norm/dtype/dimension, thiếu input, context-enriched, resume, subset và validation offline. Fixture integration chạy cả CLI một index và CLI năm index.

Trong giai đoạn bàn giao mã nguồn, kiểm tra repo bằng dry-run ghi nhận thiếu imported embedding aggregate và trả `full_indexing_pending`, indexes_built=0. Trạng thái implementation cùng kiểm thử và checksum đầu vào nằm tại `reports/indexing/implementation_status.json`.
