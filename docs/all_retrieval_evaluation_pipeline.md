# TASK-05 — Centralized Retrieval Evaluation trên Local

Trạng thái mã nguồn: implementation_complete. Kiểm thử dùng FAISS CPU thật trên fixture trong thư mục tạm.
Dữ liệu embedding đầy đủ đang chạy ở Kaggle, chưa import về Local. Chưa thực hiện Evaluation thật, chưa tạo freeze chính thức và chưa đóng gói bộ thực nghiệm chính thức.
Trạng thái nghiên cứu: full_evaluation_pending. Experiment Packaging là tùy chọn reproducibility, không phải điều kiện hoàn thành nghiên cứu.
Kết quả kiểm thử và checksum được ghi tại reports/evaluation/.

Kế hoạch hiện tại: trưởng nhóm trực tiếp chạy CH01–CH05 trên cùng máy Local, sau đó TASK-06 đọc kết quả Local để so sánh.
Không cần giao việc đánh giá, thu thập submission, nhập ZIP thành viên hoặc đồng bộ kết quả.
CLI hiện tại đã mặc định chạy đủ năm phương pháp; không cần thêm runner điều phối trùng chức năng.
Tài liệu TASK-06 và quy trình đến báo cáo cuối cùng: docs/centralized_comparison_pipeline.md.
Đợt thay đổi centralized được kiểm định tại reports/centralized_implementation/; báo cáo 231 kiểm thử TASK-05 trước đó vẫn được lưu.

## Phạm vi và đầu vào

Hệ thống đọc manifest thực tế của TASK-01..04, kiểm tra đầy đủ năm phương pháp trước mọi lượt Evaluation hoặc đóng gói.
Không suy đoán đường dẫn mapping. CH01 hiện được catalog chỉ định dùng fixed_512_adapter/.
CH05 dùng source spans đã căn chỉnh cùng hệ tọa độ nguồn. Evidence role chưa phân loại được giữ nguyên.

| ID | Phương pháp | Số chunk/index row | Người vận hành chính |
|---|---|---:|---|
| CH01 | fixed_512 | 55.409 | Trưởng nhóm |
| CH02 | fixed_256 | 110.623 | Trưởng nhóm |
| CH03 | sliding_512_64 | 63.234 | Trưởng nhóm |
| CH04 | recursive_512_64 | 70.585 | Trưởng nhóm |
| CH05 | adaptive_child | 82.604 | Trưởng nhóm |

Các trường evaluator lịch sử trong chunking config và member trong portable bundle được giữ để bảo toàn checksum/tương thích packaging.
Chúng không điều phối hoặc giới hạn Evaluation tập trung.

Các đầu vào bắt buộc:

- configs/chunking_experiments.json và configs/embedding_runtime.json.
- data/chunking_baselines/datasets_manifest.json và năm nguồn chunk nguyên bản.
- data/evaluation/mappings/mappings_manifest.json, mapping manifests, artifact checksums và shared/evidence_source_spans.jsonl.
- Gold release có trạng thái frozen tại data/evaluation/releases/gold_eval_v1.0/; kiểm tra tất cả checksum trong release_manifest.json.
- data/embeddings/embeddings_manifest.json với năm document artifacts và đủ dev, test, dev_variants, test_variants.
- data/indexes/indexes_manifest.json có ready_for_retrieval=true và đủ năm IndexFlatIP đã kiểm định.

Cấu hình embedding được đối chiếu với runtime và dữ liệu nguồn: Qwen/Qwen3-Embedding-0.6B, revision 97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3, dimension 1024, float32, L2, document input text thuần. Query prompt/config phải khớp với document artifacts. Kiểm tra cả checksum bản chiếu query text từ Gold, ID và thứ tự từng dòng, source checksum, dtype, kích thước, NaN/Inf và chuẩn vector.
Adaptive Embeddings cũ có context_enriched=True không đủ điều kiện.

Local tái sử dụng discover_inputs và validate_index của TASK-04 để đối chiếu toàn bộ vector trong index với document embedding, cùng ID/order và provenance. Không gọi build_index trong Evaluation hoặc đóng gói.
Bộ thành viên kiểm tra checksum trước khi đọc FAISS native, loại index, dimension, số hàng, IDs và vector norms; không cần giữ document embedding gốc.

## Mã nguồn

| Tệp | Vai trò |
|---|---|
| scripts/retrieval_metrics.py | Năm công thức metric duy nhất dùng chung Local/Kaggle |
| scripts/evaluation_inputs.py | Kiểm tra input, đọc mapping catalog, nhãn tối thiểu và portable bundle |
| scripts/retrieval_evaluation.py | CPU search, xếp hạng, tính metric, báo cáo, kiểm tra bộ thành viên |
| scripts/evaluate_retrieval.py | CLI Local hoặc member directory/ZIP |
| scripts/evaluation_protocol.py | Protocol cố định và kiểm tra phê duyệt |
| scripts/prepare_evaluation_freeze.py | Chỉ tạo draft sau khi đủ input hợp lệ |
| scripts/package_all_experiments.py | Tùy chọn đóng gói reproducibility sau freeze được duyệt |
| notebooks/evaluate_retrieval.ipynb | Tùy chọn kiểm chứng độc lập trên Kaggle CPU |
| requirements-evaluation.txt | FAISS CPU 1.16.0 và NumPy; không cần Qwen/Torch/Transformers |

## Công thức metric

Gọi R là tập Chunk IDs liên quan duy nhất trong mapping đã xác minh; T_k là tập top-k; r_i bằng 1 nếu chunk tại hạng i thuộc R, ngược lại bằng 0.

| Metric | Công thức cho một query |
|---|---|
| Hit@5 | 1 nếu R giao T_5 khác rỗng, ngược lại 0 |
| Recall@5 | số phần tử của R giao T_5 chia cho số phần tử R |
| MRR@10 | 1 / hạng chunk liên quan đầu tiên trong top-10; 0 nếu không có |
| nDCG@10 | tổng r_i / log2(i+1), i=1..10, chia IDCG gồm min(10, số phần tử R) chunk liên quan đứng đầu |
| Evidence Coverage@5 | số ký tự nguồn evidence được top-5 phủ, chia số ký tự nguồn evidence được gán nhãn |

Recall dùng toàn bộ R, không giới hạn mẫu số ở 5. nDCG dùng binary relevance; không tự suy ra graded relevance từ evidence role hoặc tỷ lệ coverage.
Coverage thực hiện hợp các khoảng [char_start, char_end) riêng cho từng Doc ID; gộp chồng lấn giữa chunk và giữa evidence, rồi lấy giao với hợp evidence nguồn. Không đếm lặp ký tự và không gộp hai tài liệu có cùng offsets. Đây là labeled_source_character_union_v1 của TASK-02.
Coverage đo phần evidence đã được gán nhãn, không suy diễn mức đầy đủ của cả câu trả lời hay quan hệ AND/OR giữa evidence.

Mỗi metric tổng hợp bằng macro average trên query. Báo cáo primary và variants tách riêng; variants kế thừa relevance/evidence từ question gốc và không vượt split.
Có breakdown theo language và category. Không trộn Dev vào Test hoặc gộp 150 primary với 150 variants thành một điểm chính.
Dữ liệu thực hiện có Dev 30 + 30 variants, Test 120 + 120 variants. Chạy đủ năm phương pháp/split all tạo 1.500 dòng kết quả query.
Schema gốc được giữ: per_query.jsonl chứa cả hai query_family. Chạy --split dev có 150 primary + 150 variants;
--split test có 600 primary + 600 variants. Các con số 150/600 của nghiên cứu là primary, không cộng variants vào mẫu chính.
TASK-06 xuất per_query_primary.csv và per_query_variants.csv riêng; không cần di chuyển kết quả vào các thư mục CH01–CH05.
Native FAISS Index được giải phóng trước khi mở phương pháp tiếp theo. Query vectors nhỏ được đọc qua mmap và dùng lại.

Retrieval dùng FAISS CPU IndexFlatIP trên vector L2 nên điểm inner product tương ứng cosine. Mỗi lần search một query, lấy điểm toàn bộ hàng, sắp giảm dần điểm float32 rồi tăng dần embedding row ID, giữ top-10.
Cách này xử lý nhất quán cả tie nằm ở ranh giới hạng 10. Giữ một thread search và FAISS 1.16.0.
CPU/NumPy khác bản có thể ảnh hưởng sai số float32 ở các điểm gần nhau; runtime được ghi trong run manifest, không cam kết bitwise giữa mọi phần cứng.

## Evaluation Freeze Protocol

1. Sau TASK-03/04, kiểm tra đầu vào và chạy Dev để quyết định protocol. Không dùng Test để điều chỉnh.
2. Tạo freeze_manifest.draft.json. Script chỉ ghi status=awaiting_human_approval, approval=null.
3. Trưởng nhóm đọc payload, kiểm tra config/model revision, split, mapping adapter, source spans, số hàng, checksums, năm metric, cutoffs, tie policy, phiên bản mã nguồn và analysis_plan thống kê.
4. Trưởng nhóm sao chép draft thành freeze_manifest.approved.json, tự sửa status và điền approval. Không có lệnh hay API tự phê duyệt.
5. Chỉ sau bước 4 mới chạy Test hoặc đóng gói bộ chính thức.

Payload khóa cả portable bundle cho năm phương pháp, query/label/index checksums và provenance của Gold/config/catalogs, cùng checksum mã nguồn, requirements và notebook.
Kế hoạch thống kê trong scripts/comparison_statistics.py cũng được khóa trước Test: baseline CH01, paired bootstrap 10.000 lần,
seed 20261203, CI percentile 95%, hiệu chỉnh Bonferroni cho 20 đối chiếu primary mỗi split, variants bootstrap theo Question ID gốc.
Năm công thức metric, cutoffs, model revision và thiết kế chunking được giữ nguyên. Không có phê duyệt freeze tự động.
Phần approval phải ghi lại đúng payload_sha256. Thay đổi dữ liệu, code, notebook hoặc protocol sau freeze làm kiểm tra thất bại. Tạo đợt freeze mới và dùng thư mục output mới nếu có thay đổi được chấp thuận.
Kiểm tra freeze là xác minh quy trình và tính toàn vẹn bằng checksum; danh tính người duyệt do nhóm quản lý, đây không phải chữ ký số.

Ví dụ phần metadata cần trưởng nhóm **tự điền trong bản sao approved**:

    "status": "approved",
    "approval": {
      "approved_by": "Họ tên trưởng nhóm thực tế",
      "approved_at_utc": "Thời điểm duyệt ISO-8601 UTC kết thúc bằng Z",
      "payload_sha256": "Chép chính xác payload_sha256 ở cấp ngoài cùng"
    }

Giữ nguyên schema_version, payload và payload_sha256 của draft. Chỉ xem timestamp hiện tại bằng date -u để điền, không tự tạo một phê duyệt thay người.
Script từ chối tên người duyệt trống, thời điểm thiếu timezone/không phải UTC/ở tương lai, checksum sai, bản draft, code hoặc input thay đổi. Cổng kiểm tra chạy trước search Test cả trong CLI lẫn Engine API.
Đọc/kiểm định integrity của input Test để chuẩn bị freeze không thực hiện search hoặc tạo kết quả Test.

## Lệnh Git Bash cho trưởng nhóm

Chạy tại repository sau khi đã import đầy đủ embedding từ Kaggle. Dùng Python 3.11–3.13.

    cd /d/RAG-Dataset-Builder
    source .venv/Scripts/activate
    python -m pip install -r requirements-evaluation.txt

Nếu chưa import output Kaggle, dùng CLI đã có của TASK-03, thay đường dẫn bằng output thực:

    python scripts/import_embedding_artifacts.py --source /d/Downloads/rag_embedding_output.zip --validate-only
    python scripts/import_embedding_artifacts.py --source /d/Downloads/rag_embedding_output.zip

Xây dựng toàn bộ năm index bằng TASK-04 rồi xác minh:

    python scripts/build_all_indexes.py --resume
    python scripts/build_all_indexes.py --validate-only

Kiểm tra readiness, chạy Dev và tạo draft:

    python scripts/evaluate_retrieval.py --split dev --dry-run
    python scripts/evaluate_retrieval.py --split dev --output-dir reports/retrieval_evaluation/dev
    python scripts/prepare_evaluation_freeze.py

Trưởng nhóm xem draft, tạo bản sao và mở để duyệt thủ công:

    cp artifacts/evaluation_freeze/freeze_manifest.draft.json artifacts/evaluation_freeze/freeze_manifest.approved.json
    notepad.exe "$(cygpath -w "$PWD/artifacts/evaluation_freeze/freeze_manifest.approved.json")"
    date -u +"%Y-%m-%dT%H:%M:%SZ"

Dừng ở đây để trưởng nhóm hoàn tất nội dung phê duyệt như hướng dẫn. Bản sao chưa sửa vẫn là draft và sẽ bị từ chối.
Sau khi trưởng nhóm lưu phê duyệt hợp lệ:

    python scripts/evaluate_retrieval.py --split test --freeze artifacts/evaluation_freeze/freeze_manifest.approved.json --dry-run
    python scripts/evaluate_retrieval.py --split test --freeze artifacts/evaluation_freeze/freeze_manifest.approved.json --output-dir reports/retrieval_evaluation/test
    python -m pip install -r requirements-comparison.txt
    python scripts/compare_experiments.py

Comparison đọc trực tiếp reports/retrieval_evaluation/dev và test, kiểm định IDs/config/freeze, tính lại metric và ghi reports/comparison/.
Đầu ra cuối gồm final_report.md, executive_summary.md, publication tables, figures và resource/error analysis.
Không bắt buộc chạy package_all_experiments.py trước hoặc sau Evaluation.

Chọn một phương pháp bằng --methods CH01 hoặc --methods fixed_512. Readiness vẫn yêu cầu đủ năm phương pháp.
Dùng --split all sau freeze để xuất Dev/Test trong cùng một lượt, vẫn tách nhóm báo cáo.
Dry-run không search query và không ghi artifacts; input thiếu trả trạng thái pending. Input có nhưng sai hợp đồng thì báo lỗi, không coi là sẵn sàng.

Để thay đổi protocol sau freeze, tạo draft trong thư mục mới, ví dụ:
python scripts/prepare_evaluation_freeze.py --output artifacts/evaluation_freeze_v2/freeze_manifest.draft.json
Sau duyệt, truyền đường dẫn approved mới qua --freeze cho cả Evaluation và đóng gói, cùng thư mục kết quả/gói mới.

## Tùy chọn reproducibility — năm bộ thực nghiệm độc lập

Phần này giữ lại khả năng đóng gói và kiểm chứng độc lập của thiết kế trước. Không thuộc luồng nghiên cứu chính.
Các bước giao bộ, chạy riêng và gửi ZIP bên dưới chỉ áp dụng nếu chủ động chọn chế độ này.

    python scripts/package_all_experiments.py --freeze artifacts/evaluation_freeze/freeze_manifest.approved.json --dry-run
    python scripts/package_all_experiments.py --freeze artifacts/evaluation_freeze/freeze_manifest.approved.json --output-dir artifacts/experiments

Sau freeze hợp lệ, artifacts/experiments/ chứa experiments_manifest.json, năm thư mục member_XX_CH0X_method/ và năm ZIP tương ứng. Catalog ghi assignment và SHA256.
Mỗi bộ có:

- Một index.faiss, chunk_ids.jsonl và index_manifest.json đúng phương pháp được giao.
- Bốn bộ query embeddings đã tính sẵn, ID metadata và manifests.
- Nhãn tối thiểu của phương pháp cho primary/variants, Dev/Test, giữ source spans, covered spans, relevant IDs và evidence role.
- evaluation_bundle.json cho đầy đủ năm phương pháp và freeze manifest đã duyệt để xác minh cùng đợt nghiên cứu.
- Mã nguồn metric/retrieval/protocol, requirements CPU, README và notebook.

Không cần tải model, document embedding gốc, PDF, chunk texts, raw Gold answers hoặc evidence quotations.
Manifest và labels chứa thông tin đánh giá Test; chỉ chia sẻ sau freeze và dùng Dataset Kaggle riêng tư. Thành viên không điều chỉnh hệ thống dựa trên Test.
Mỗi bộ chỉ cho phép chạy phương pháp được giao. Hệ thống kiểm tra checksum các tệp được đóng gói và frozen code trước khi chạy.
Thư mục kết quả phải nằm ngoài bộ đầu vào. Kết quả cũ chỉ được reuse khi binding, checksum và nội dung đều khớp; trường hợp khác dùng output mới.
Đóng gói ghi qua staging và chỉ publish toàn bộ sau kiểm tra lại input/freeze. Không thay thế bộ cũ khác freeze.

Git Bash cho thành viên, chạy trong thư mục đã giải nén:

    python -m venv .venv
    source .venv/Scripts/activate
    python -m pip install -r requirements-evaluation.txt
    python scripts/evaluate_retrieval.py --package . --split all --output-dir ../results_member_01_CH01

Thay tên output theo bộ được giao. Có thể dùng --package /d/path/member_01_CH01_fixed_512.zip thay cho thư mục.
Không chạy các script embedding hoặc build_all_indexes ở bộ thành viên.

## Tùy chọn reproducibility — Notebook Kaggle CPU

1. Đưa một ZIP/thư mục bộ đã duyệt lên private Dataset rồi attach vào Notebook.
2. Mở notebooks/evaluate_retrieval.ipynb, chọn Accelerator=None.
3. Nếu attach nhiều bộ, đặt PACKAGE_HINT khớp duy nhất member/ID. SPLIT mặc định all; Test vẫn yêu cầu freeze hợp lệ.
4. Run All. Notebook chỉ cài FAISS CPU/NumPy, dùng vectors/index sẵn có và xuất ZIP kết quả ở /kaggle/working/.
5. Gửi ZIP kết quả cho trưởng nhóm.

Nếu Kaggle không có Internet, chuẩn bị wheel Dataset bằng máy kết nối mạng phù hợp Linux/Python của Kaggle rồi đặt WHEELHOUSE. Không cần Hugging Face model cache.
Notebook từ chối nhiều bộ không rõ assignment và ZIP không an toàn. Không chèn fake inputs hoặc tạo index để bù input thiếu.

## Đầu ra và kiểm thử

Mỗi lượt thành công có per_query.jsonl (top-10 IDs/row/score và năm metric), summary.json (primary/variants riêng và breakdown), metrics.csv và run_manifest.json (binding/code checksums, runtime CPU và output checksums).
Kết quả fixture có research_eligible=false và chỉ tồn tại trong thư mục tạm của test, không phải kết quả nghiên cứu.

Kiểm thử đầy đủ:

    python -m unittest discover -s scripts -p 'test_*.py' -v

Để ghi đồng thời log và kết quả JSON phân nhóm unit/integration/regression:

    python scripts/run_evaluation_checks.py

Runner dạng tệp hỗ trợ các kiểm thử hồi quy tạo tiến trình con trên Windows.

Kiểm thử mới:

    python -m unittest discover -s scripts -p 'test_retrieval_metrics.py' -v
    python -m unittest discover -s scripts -p 'test_evaluation_protocol.py' -v
    python -m unittest discover -s scripts -p 'test_retrieval_evaluation.py' -v

Bao gồm công thức kiểm tra tay, cutoff 5/10, denominator Recall/nDCG, overlap/multi-document coverage, tie boundary, đối chiếu NumPy với FAISS thật, freeze trước search, corruption, semantic corruption với checksum vẫn đúng, source-coordinate alignment, variants, output protection, reuse, năm bộ chạy độc lập và notebook CPU theo thứ tự cell.
Mô phỏng phê duyệt chỉ nằm trong test helper bị giới hạn vào thư mục hệ thống tạm với model fixture_encoder.
