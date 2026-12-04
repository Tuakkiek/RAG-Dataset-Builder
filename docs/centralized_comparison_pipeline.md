# TASK-06 — Centralized Local Comparison

## Luồng chính và trạng thái

Một người vận hành: trưởng nhóm import embedding từ Kaggle, xây năm IndexFlatIP, chạy Dev, duyệt freeze thủ công, chạy Test và tạo Comparison trên Local.
Không cần Experiment Package, Member Submission, Member ZIP Import, Member Identity Validation hoặc thu thập báo cáo thủ công.
Packaging, standalone evaluation, member package validation và notebook Kaggle CPU của TASK-05 vẫn là tùy chọn reproducibility.

TASK-01/02 đã hoàn tất. TASK-03 đang chờ xác nhận Full Embedding Kaggle và import; TASK-04 chưa có index thật tại Local.
TASK-05 đã có mã nguồn và được giữ lại, bổ sung giải phóng native index trước phương pháp tiếp theo và khóa kế hoạch thống kê trước Test.
TASK-06 có mã nguồn Comparison và kiểm thử fixture. Chưa có kết quả nghiên cứu thật; full_evaluation_pending và full_comparison_pending.
Tình trạng kiểm thử hiện tại, checksum bảo vệ và các TASK được ghi tại reports/centralized_implementation/implementation_status.json.
Không coi experiment_packaging_pending là cản trở nghiên cứu.

Mô hình/revision, 380 tài liệu, 382.455 chunk, Gold v1.0, các split, 855 lượt mapping và năm công thức metric được giữ nguyên.
Không dùng Adaptive context_enriched cũ. Các trường evaluator trong config cũ chỉ là metadata lịch sử, giữ để bảo toàn checksum của các artifact đã phát hành.

## Tái sử dụng TASK-05 và schema Local thực tế

Hai lệnh không cần chỉ định --methods đã chạy lần lượt CH01–CH05:

    python scripts/evaluate_retrieval.py --split dev --output-dir reports/retrieval_evaluation/dev
    python scripts/evaluate_retrieval.py --split test --freeze artifacts/evaluation_freeze/freeze_manifest.approved.json --output-dir reports/retrieval_evaluation/test

Không cần run_all_evaluations.py trùng chức năng. Engine đọc sẵn query embeddings, dùng FAISS CPU một thread, không tải Qwen, không GPU và không gọi Internet trong Evaluation.
Native index trước được hủy trước khi mở index sau; không giữ năm index trong RAM cùng lúc. Query embeddings nhỏ được mmap dùng chung.

Cấu trúc được giữ nguyên để tương thích:

    reports/retrieval_evaluation/
      dev/
        per_query.jsonl
        summary.json
        metrics.csv
        run_manifest.json
      test/
        per_query.jsonl
        summary.json
        metrics.csv
        run_manifest.json

Schemas là retrieval_run_v1 và retrieval_results_v1. Mỗi dòng JSONL có experiment_id, name, split, query_family, query_id, question_id, language, category, ranking và metrics.
Ranking có rank, chunk_id, row_index, score; độ dài min(10, số chunk).

| Split | Primary mỗi phương pháp | Tổng primary năm phương pháp | Variants bổ sung | Tổng dòng JSONL |
|---|---:|---:|---:|---:|
| Dev | 30 | 150 | 150 | 300 |
| Test | 120 | 600 | 600 | 1.200 |

TASK-06 đọc trực tiếp hai thư mục này. Schema gốc được giữ, không tạo cây CH01–CH05 mới hoặc di chuyển artifact.
Primary và variants được tách khi báo cáo. Không dùng 1.200 dòng Test như 1.200 Gold Questions độc lập.
Để so sánh chính thức, dùng hai lượt --split dev và --split test riêng. Kết quả --split all hoặc các bộ standalone vẫn dùng được độc lập, không là nguồn mặc định của CLI Comparison này.

## Input Validation và Shared Metrics

scripts/comparison_inputs.py kiểm định:

- Đủ năm phương pháp, đúng Question/Variant IDs, không thiếu/trùng/cross-split.
- Checksums của run manifest và cả ba tệp kết quả, bundle/config/protocol/code giống artifact hiện tại.
- Test có freeze được duyệt thủ công, đúng payload và CPU FAISS/thread policy.
- Đúng tên phương pháp, metadata Gold, quan hệ variant → original Question ID.
- Ranking đủ top-10, không ID/hạng trùng, đúng Chunk ID ↔ embedding row, điểm hữu hạn và thứ tự tie đã freeze.
- Tính lại từng metric bằng scripts/retrieval_metrics.py từ ranking và Gold Mapping theo đường dẫn manifest thực tế, kể cả CH01 fixed_512_adapter/.
- So khớp metric đã báo cáo và summary với kết quả tính lại, sai khác tối đa 1e-12.
- Giữ nguyên checksum các Evaluation Results nguồn trước/sau xuất báo cáo.

Comparison không xây index, không embedding lại và không chạy lại search. Kiểm tra ranking là kiểm tra cấu trúc và binding, không chứng minh lại toàn bộ top-k bằng một lượt FAISS search mới.
Nguồn mean trong summary hoặc CSV không thay thế việc kiểm định per-query IDs/rankings/Gold.
Fixture chỉ tồn tại trong TemporaryDirectory, luôn research_eligible=false và báo cáo đánh dấu rõ không phải nghiên cứu.

## Kế hoạch thống kê khóa trước Test

ANALYSIS_PLAN nằm trong scripts/comparison_statistics.py và được thêm vào payload protocol của freeze.
Freeze vẫn là bản draft → trưởng nhóm duyệt thủ công → kiểm tra trước Test. Không có API tự phê duyệt.
Do chưa có freeze chính thức tại thời điểm đổi kế hoạch, phần bổ sung này không sửa bản release hoặc phê duyệt cũ.

Các thiết lập được định trước:

| Thiết lập | Giá trị |
|---|---|
| Baseline | CH01 |
| Official metrics | Hit@5, Recall@5, MRR@10, nDCG@10, Evidence Coverage@5 |
| Đơn vị phân tích chính | Gold Question ID; primary |
| Paired bootstrap | 10.000 lần, percentile, NumPy quantile linear |
| Seed gốc | 20261203; seed từng đối chiếu dẫn xuất SHA256 từ split/family/metric/method |
| Pointwise CI | 95% |
| Hiệu chỉnh đa đối chiếu | Bonferroni: 4 phương pháp × 5 metric = 20, CI 99,75% cho mỗi primary split |
| Win/Tie/Loss | So delta với epsilon 1e-12 |
| Variants | Bổ sung; resample theo cụm original Question ID |
| Tuning | Dev only; không thay thiết lập sau khi xem Test |
| Overall Score | Không tạo |

Mỗi bootstrap resample các cặp cùng Question ID, giữ cùng hàng của CH01 và phương pháp so sánh. Với nhiều variants trên cùng câu hỏi, resample cả cụm, giữ các biến thể đi cùng nhau.
CI có thể suy biến khi mẫu rất nhỏ hoặc mọi delta bằng nhau; metadata ghi question_clusters, query_count và degenerate.
CI bootstrap không phải p-value và không tự tạo kết luận nhân quả. Nhóm nhỏ ở phân tích language/category/evidence được báo số lượng.
Nếu sửa kế hoạch hoặc code sau freeze, tạo đợt freeze mới trước khi chạy Test mới; không tối ưu từ kết quả Test đã quan sát.
Nếu sửa kế hoạch/code sau lượt Dev đầu tiên, chạy Dev lại vào output mới trước freeze để binding của Dev và Test cùng phiên bản.
Truyền --dev-results đường dẫn Dev mới khi chạy Comparison; kết quả Dev cũ được giữ nguyên.

## Phân tích và đầu ra

    reports/comparison/
      comparison_manifest.json
      validation_summary.json
      executive_summary.md
      final_report.md
      dev/
      test/
      figures/
      resources/
      publication/

Mỗi split có analysis.json và các CSV:

- overall_metrics: năm macro means tách primary/variants.
- language và category: mean theo nhóm cùng query count.
- evidence_structure, document_structure, relevant_chunk_structure, evidence_roles: phân nhóm cấu trúc evidence, giữ unclassified, không suy diễn AND/OR.
- recall_ceiling: trung bình min(5, số relevant chunk) / số relevant chunk; cùng Recall@5 quan sát và ceiling gap.
- per_query_primary và per_query_variants: kết quả từng query và context size.
- per_query_comparisons: năm delta trên mỗi cặp phương pháp/CH01/query.
- error_analysis: no-hit, source coverage bằng 0 hoặc chưa đủ, hạng relevant đầu tiên trong top-10; chỉ mô tả quan sát, không tự gán nguyên nhân.

Language/category dùng nhãn của Gold; câu hỏi nhiều tài liệu vẫn giữ category đã gán, đồng thời có phân nhóm multiple_documents riêng.

publication/ có CSV và LaTeX cho bảng metric, bảng delta/cải thiện tương đối, Win/Tie/Loss và CI so với CH01.
Baseline bằng 0 làm cải thiện tương đối không xác định (null), không sinh infinity hoặc phần trăm giả.
figures/ có PNG và SVG xuất bằng Matplotlib cho năm metric riêng và CI delta; không tạo biểu đồ Overall Score.
final_report.md có bảng điểm, giá trị cao nhất quan sát theo từng metric, delta/CI và giới hạn diễn giải; không mặc định CH05 tốt nhất.

resources/ ghi kích thước index/ID, payload document vector, số chunk/dimension, độ dài chunk và metadata máy.
Retrieved Context Size là tổng ký tự text và token_count đã lưu của top-5/top-10, giữ overlap như khi ghép các chunk.
Token_count là đơn vị của chunking dataset (cl100k_base trong cấu hình hiện tại), không phải tokenization Qwen mới. Thiếu token_count được ghi null, không ước lượng bằng vector giả hoặc quy đổi ký tự tùy ý.

Schema TASK-05 hiện không đo retrieval latency/peak RAM. Báo cáo ghi null/not_measured; không lấy thời gian Comparison làm latency.
Metadata CPU, physical RAM, OS, số CPU logic, FAISS/thread trong lượt Evaluation được ghi để truy nguyên môi trường.
Muốn so sánh latency chính thức cần quy trình đo riêng được định trước: warmup, repetitions, cache/thread/hardware giống nhau. Luồng hiện tại không đưa ra kết luận latency.

Output ghi vào staging, kiểm tra lại nguồn/freeze rồi publish. Không ghi đè nguồn Evaluation hoặc output khác binding.
Lượt chạy lại cùng input chỉ reuse khi checksums output còn khớp. Dùng thư mục mới cho đợt khác.

## Toàn bộ lệnh Git Bash trên Local

Sau khi tải và lưu ZIP **output Full Embedding** của Kaggle (ZIP có run_manifest.json), chạy:

    cd /d/RAG-Dataset-Builder
    source .venv/Scripts/activate
    python -m pip install -r requirements-comparison.txt

Đặt đường dẫn output thực của Kaggle. Tên dưới đây là vị trí ví dụ, không phải ZIP input rag_embedding_all_v2.zip:

    EMBEDDING_OUTPUT=/d/Downloads/rag_embedding_output.zip
    python scripts/import_embedding_artifacts.py --source "$EMBEDDING_OUTPUT" --validate-only
    python scripts/import_embedding_artifacts.py --source "$EMBEDDING_OUTPUT"

Kiểm định import phải đủ 5 document artifacts và 4 query artifacts: 382.455 + 300 embeddings, đúng revision/IDs/dimension/L2/text policy.
Sau đó build index từ vector đã nhập:

    python scripts/build_all_indexes.py
    python scripts/build_all_indexes.py --validate-only

Development Evaluation:

    python scripts/evaluate_retrieval.py --split dev --dry-run
    python scripts/evaluate_retrieval.py --split dev --output-dir reports/retrieval_evaluation/dev

Tùy chọn xem phân tích Dev trước freeze, trong output riêng:

    python scripts/compare_experiments.py --split dev --output-dir reports/comparison_dev

Trưởng nhóm kiểm tra Dev và kế hoạch thống kê, tạo draft:

    python scripts/prepare_evaluation_freeze.py
    cp artifacts/evaluation_freeze/freeze_manifest.draft.json artifacts/evaluation_freeze/freeze_manifest.approved.json
    notepad.exe "$(cygpath -w "$PWD/artifacts/evaluation_freeze/freeze_manifest.approved.json")"
    date -u +"%Y-%m-%dT%H:%M:%SZ"

**Dừng để duyệt thủ công.** Trong bản sao approved, giữ nguyên payload/payload_sha256 và sửa status thành approved, approval gồm approved_by (tên thật), approved_at_utc (ISO-8601 UTC) và payload_sha256 giống cấp ngoài cùng.
Bản sao chưa duyệt vẫn là draft và Test sẽ bị chặn. Chi tiết mẫu JSON nằm trong docs/all_retrieval_evaluation_pipeline.md.

Sau khi phê duyệt hợp lệ:

    python scripts/evaluate_retrieval.py --split test --freeze artifacts/evaluation_freeze/freeze_manifest.approved.json --dry-run
    python scripts/evaluate_retrieval.py --split test --freeze artifacts/evaluation_freeze/freeze_manifest.approved.json --output-dir reports/retrieval_evaluation/test
    python scripts/compare_experiments.py --dry-run
    python scripts/compare_experiments.py

Báo cáo cuối nằm tại reports/comparison/final_report.md, executive_summary.md và publication/.
Nếu freeze nằm ở vị trí khác, truyền --freeze cho cả Test Evaluation và compare_experiments.py.
Để đọc output Local khác, dùng --dev-results và --test-results. Không nhận member submissions trong luồng chính.

Kiểm thử toàn bộ, giữ nguyên 231 kiểm thử đã có và bổ sung các ca centralized/comparison:

    python scripts/run_evaluation_checks.py --output-dir reports/centralized_implementation

Không chạy Evaluation/Comparison thật khi input chưa đủ. --dry-run ở repo hiện tại trả pending và không tạo kết quả nghiên cứu.

## Tùy chọn còn được giữ

Chỉ khi cần chia sẻ/tái lập độc lập:

    python scripts/package_all_experiments.py --freeze artifacts/evaluation_freeze/freeze_manifest.approved.json --output-dir artifacts/experiments

Standalone CLI --package, member validation và notebooks/evaluate_retrieval.ipynb giữ nguyên chức năng.
Không cần thực hiện lệnh này để có Comparison hoặc hoàn thành nghiên cứu.
