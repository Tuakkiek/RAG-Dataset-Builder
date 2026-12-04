# TASK-07 — Gold Evaluation V2 Migration và Re-evaluation

> Cập nhật hiện hành: Gold V2 đã phát hành theo bulk acceptance rõ ràng của trưởng nhóm, không phải independent review từng câu. Mapping CH01–CH05 và package Query Embedding đã hoàn tất. Dùng [hướng dẫn bulk release và Kaggle](gold_v2_bulk_release.md); các mô tả pending/review thủ công bên dưới phản ánh quy trình trước quyết định mới. Không cần quay lại duyệt từng câu.

## Trạng thái và giới hạn phê duyệt

Đã triển khai pipeline V2 bằng cách tái sử dụng TASK-02, TASK-03, TASK-04, Retrieval/Shared Metrics Engine và Comparison của V1.
Mọi mã nguồn đã nằm trong Freeze V1 được giữ nguyên byte để V1 tiếp tục tái lập được. Không sửa các CLI V1 chỉ để thêm cờ version, vì việc đó sẽ làm sai checksum mã nguồn trong freeze đã được duyệt.

Các CLI mới có namespace V2 riêng. scripts/evaluate_gold_release.py là bộ chọn rõ gold_eval_v1.0 hoặc gold_eval_v2.0; nó chuyển tới engine tương ứng, không viết lại retrieval.

Gold V2 hiện chưa được phê duyệt. Chưa tạo release_manifest.json/checksums.json chính thức, query vectors V2, freeze được duyệt hoặc Evaluation Results V2 thật.
Implementation/test fixture không thay thế việc chuyên gia duyệt nhãn. Các bước bị chặn do dữ liệu/phê duyệt được báo rõ, không tự duyệt hoặc tự sửa benchmark.

Báo cáo hiện hành:

- reports/gold_v2_migration/current_audit.json.
- reports/gold_v2_migration/audit_pages_corrected/audit_summary.json.
- reports/gold_v2_migration/audit_pages_corrected/review_150_questions.jsonl.
- reports/gold_v2_migration/audit_pages_corrected/review_report.md.
- reports/gold_v2_migration/audit_pages_corrected/annotation_issues.json.
- reports/gold_v2_migration/v1_reuse_validation.json.
- reports/gold_v2_migration/protected_inventory_before.json và protected_inventory_after.json.
- reports/gold_v2_migration/implementation_status.json và tests_final/.

Audit audit_final và các audit trước đó được giữ làm lịch sử trước sửa trang. Báo cáo sửa trang và kiểm tra bảo toàn V1 hiện hành nằm tại reports/gold_v2_review_preparation/. Hướng dẫn thao tác đơn giản bằng giao diện Local: [gold_v2_manual_review.md](gold_v2_manual_review.md).

## Kết quả khảo sát dữ liệu hiện có

Đã đọc toàn bộ tám tệp nguồn V2, không nhập chín file tách nhóm được README nhắc tới nhưng không có trong thư mục thực tế.
Có 150 Question IDs V2, 300 Query IDs/text, 75 VI/75 EN, 30 Dev/120 Test, mỗi câu đúng một variant cùng split.
Origin: 83 new_v2, 65 reused_v1, 2 revised_v1. Các câu reused giữ nguyên chính xác question/answer V1; legacy IDs được kiểm tra và chỉ dùng truy vết.
Test gồm 83 câu mới và 37 câu có nguồn gốc V1. Có 117 source documents và phân bổ 9 nhóm 52/61/2/11/3/4/5/2/10.

Có 150 evidence records trong V2 hiện tại. Sau sửa theo yêu cầu người phụ trách, 150/150 qua canonical alignment cùng trang được khai báo, không còn lỗi kỹ thuật.

**GOLD-V2-09-004** đã được đối chiếu trực tiếp PDF trang 3–4, Structured Content và canonical source span [562,909), tương ứng page_idx [2,3]. evidence.pages được sửa từ [3] thành [3,4]; page_start giữ 3, page_end từ 5 thành 4. Câu hỏi, đáp án, variant và split giữ nguyên; sáu tệp raw V2 còn lại ngoài Gold và validation_summary không đổi byte. Bằng chứng trước/sau nằm tại reports/gold_v2_review_preparation/page_correction.json.

Tất cả 150 câu vẫn needs_independent_review. Hồ sơ rà soát đầy đủ 150 câu, ưu tiên 24 câu trong Review Queue.
Có 13 câu với candidate_equivalent_chunk_ids và 10 câu có nhiều source relevant IDs nhưng hiện mỗi câu chỉ có một quote.
Không suy ra rằng các source IDs bổ sung là evidence bắt buộc hoặc các candidate là Gold.

## Adapter và source alignment

- Giữ nguyên Question ID GOLD-V2-*; không dùng split hoặc ID câu hỏi V1.
- Primary raw Query ID có hậu tố -P. Adapter dùng question_id không hậu tố làm embedding key như engine V1 và lưu ánh xạ đầy đủ.
- Variant raw Query ID có hậu tố -V1 nghĩa là biến thể thứ nhất của câu V2, không phải Gold V1. Giữ ID này làm variant_id, original_question_id trỏ tới câu V2.
- Question/answer/variant không được sửa trong adapter. Query input là đúng văn bản trong queries.jsonl.
- Evidence list được giữ thành nhiều evidence records, không gộp hoặc bỏ quote.
- pages chuyển từ 1-based sang page_indices 0-based đúng một lần. page_start/page_end có thể rộng hơn pages và phải bao được chúng.
- Canonical document được đối chiếu lại Structured Content SHA và source-map TASK-01.
- Kiểm tra child/doc/parent/source path, parent membership, quote literal trong child, source blocks và PDF path đã khai báo.
- Định vị bằng implementation TASK-02; không nới sang case/punctuation/HTML stripping để ép quote khớp.
- Trang thực sự bị quote chạm tới phải nằm trong pages đã khai báo. Thiếu trang là blocker, không tự mở rộng pages.

## Duyệt Gold và các quyết định annotation

Audit chỉ tạo hồ sơ và template pending, không ghi approval thật.
Đã tạo đủ 150 human_reviews pending, human_approval đúng schema nhưng chưa duyệt và bảng HTML/CSV tại artifacts/gold_v2_review/. scripts/review_gold_v2.py cung cấp giao diện Local, lưu từng quyết định sau thao tác của bạn, sửa evidence có kiểm định toàn bộ 150 câu và tách bước phê duyệt cuối. Không có nút duyệt hàng loạt hoặc gọi thực nghiệm tự động.

Mỗi dòng human_reviews phải có:

- question_id, question_fingerprint không đổi so với audit.
- decision=approved, tên người duyệt thực tế và approved_at_utc.
- question_answer_variant_checked=true, evidence_pages_source_checked=true sau khi thực sự rà soát.
- evidence_policy=source_character_union để giữ nguyên Evidence Coverage V1.
- Quyết định đầy đủ cho từng additional source label và từng candidate, cùng lý do.

Hợp đồng hiện tại hỗ trợ các evidence bổ sung cần được phủ theo hợp ký tự nguồn. Nó không biểu diễn quan hệ “một trong nhiều đoạn thay thế là đủ” trên các source locations/documents khác nhau.

Các trường hợp:

1. Source ID bổ sung chỉ để truy vết, không yêu cầu retrieval: người duyệt có thể ghi provenance_only_not_required và nêu lý do.
2. Source ID là evidence bổ sung bắt buộc: bổ sung quote/source metadata phù hợp vào raw evidence list bằng quyết định annotation của người phụ trách, rồi audit/review lại. Pipeline từ chối đoán evidence từ toàn bộ child.
3. Candidate không phải Gold hoặc không đủ điều kiện tương đương: người duyệt ghi exclude_from_gold cùng lý do.
4. Candidate thực sự là evidence thay thế tương đương: pipeline chặn phát hành theo metric contract hiện tại. Cần quyết định annotation/metric contract mới được duyệt trước Test; không tự thêm vào R rồi bắt retrieval tìm cả bản sao.

Nếu cần pooling, lấy cùng top-K và cùng số lượng từ CH01–CH05, khử trùng theo source location, ẩn tên phương pháp và randomize thứ tự cho người duyệt. Lưu judgement log trước Test.
Không chọn pool hoặc nhãn nhằm ưu tiên CH05. Tác vụ này chưa chạy pooling hoặc sửa công thức metric.

Top-level human_approval phải ghi source_fingerprint đúng audit, status=approved, tên/thời điểm UTC và SHA-256 của toàn bộ human_reviews.jsonl.
Không có CLI tự phê duyệt. release_gold_v2.py chỉ xác minh phê duyệt đã được người phụ trách điền và kiểm tra mọi câu/label decision trước khi phát hành.

Nếu sửa raw annotation, giữ ID/split theo thiết kế đã thống nhất và cập nhật các tệp liên quan cho nhất quán, gồm review_queue nếu câu được sửa nằm trong queue.
Chạy audit ở output mới, dùng fingerprint/template mới và duyệt lại. Không tái sử dụng review cũ bằng Legacy ID.
Không sửa câu/đáp án/split vì đã xem ranking Test.

## Release và Mapping V2

Sau khi hết lỗi và có phê duyệt Gold hợp lệ, release tạo thêm adapter/, release_manifest.json và checksums.json trong gold_eval_v2.0.
Bước release giữ nguyên tám input provisional tại snapshot được con người phê duyệt; metadata phê duyệt nằm ở lớp release riêng. Sửa metadata trang được thực hiện trước bước duyệt/release, có bản sao và audit riêng. Checksums không tự chứa checksum của chính nó.
Adapter chứa các split chuẩn, canonical spans, ID normalization và human review records.

map_gold_v2.py tái sử dụng evidence_mapping_engine.align và adaptive_evidence_adapter.
CH01–CH04 dùng canonical char ranges của dataset riêng; CH05 được căn chỉnh child vào cùng hệ tọa độ nguồn.
Không dùng Adaptive Child IDs cho CH01–CH04. Mọi primary/variant, Dev/Test được kiểm tra đầy đủ, coverage phải đạt 1 trên evidence được duyệt.
Các nhãn cuối được suy từ source intersections của từng phương pháp, không sao chép candidate IDs.

Output chính thức: data/evaluation/mappings_v2/. Preview chỉ được ghi trong reports/gold_v2_migration/ và không đủ điều kiện Evaluation.
Khi còn lỗi alignment, cả preview đầy đủ cũng bị chặn thay vì công bố mapping thiếu như kết quả hợp lệ.

## Query-only Embedding

Chỉ chuẩn bị bốn job query: dev 30, test 120, dev_variants 30, test_variants 120. Không có document job.
Package chỉ mang text/query IDs, cấu hình và mã embedding cần thiết; không mang corpus, document vectors, FAISS, Gold answers hoặc evidence.
Tái sử dụng nguyên mã TASK-03 và toàn bộ config từ V1 Document Embeddings: revision/tokenizer revision, Float16 inference, Float32 storage, last-token, L2, left padding, sdpa, không truncation, cùng instruction.

Ưu tiên tạo mới cả 300 query; không có fallback theo Legacy ID. Import kiểm tra exact input/source fingerprints, full config, ID/order, shapes/norms/checksums và đủ bốn artifact.
V1 embedding aggregate không được cập nhật. V2 chỉ ghi data/embeddings/queries_v2/queries_manifest.json và bốn thư mục con.

Local CPU chưa được hỗ trợ: code TASK-03 hiện chuyển inference sang Float32 trên CPU. Wrapper V2 từ chối CPU thay vì âm thầm đổi dtype.
Kaggle GPU giữ Float16. Pilot luôn tắt. Save & Run All trên notebook queries V2; không cần upload lại corpus.

## Index reuse, Evaluation và Freeze V2

Toàn bộ năm index hiện tại đã được kiểm định bằng TASK-04 validate-only: checksum, dimensions/counts, Chunk ID order, model/fingerprint, reconstruct từng vector, cùng FAISS CPU version.
Không build index và không Document Embedding job. discover V2 tiếp tục dùng validation gốc V1 rồi thay binding của Gold/Mapping/Query V2.
Các ràng buộc Gold V1 trong config/catalog được giữ nguyên cho artifact V1; V2 thêm binding tương thích có version riêng, không bypass kiểm định.

Namespace:

    data/evaluation/releases/gold_eval_v2.0/adapter/
    data/evaluation/mappings_v2/
    data/embeddings/queries_v2/
    artifacts/kaggle/gold_eval_v2_queries.zip
    artifacts/evaluation_freeze_v2/
    reports/retrieval_evaluation_v2/dev/
    reports/retrieval_evaluation_v2/test/
    reports/comparison_v2/

Freeze V2 dùng schema kỹ thuật evaluation_freeze_v1 của engine, thêm gold_version=gold_eval_v2.0 và bundle V2 riêng.
Version schema không đồng nghĩa version benchmark. Bundle khóa release/mapping/query/code V2, metadata origin và kế hoạch subgroup.
Approval V1 không thể cho phép Test V2. Mọi thay đổi V2 sau freeze làm kiểm tra checksum/payload thất bại.

Retrieval/metrics gọi nguyên engine V1: IndexFlatIP exact, top-10, một thread, tie-break float32 score rồi row ID, năm metric và source-character coverage không đổi.
Không parent expansion, hybrid hoặc reranking. Không ghi đè kết quả V1.
Dev V2 có 150 primary + 150 variants; Test V2 có 600 primary + 600 variants.

## Comparison V2

Tái sử dụng TASK-06, CH01 baseline, paired bootstrap 10.000 lần, seed 20261203, percentile CI 95%, Bonferroni 20 primary đối chiếu.
Phân tích chính là toàn bộ 120 Test Questions. Origin cohorts 83 new_v2 và 37 V1_origin là mô tả bổ sung, không thêm p-value/CI/tuyên bố ý nghĩa thống kê tùy ý.
Có language/category, evidence coverage/structure, error/context/resource analysis như V1.
Xuất thêm origin_cohorts_descriptive.csv/json và primary_variant_pairs.csv theo Question ID, giữ cả origin/legacy traceability.

Test V2 không hoàn toàn độc lập với V1. Không diễn giải chênh lệch điểm V1/V2 như cải thiện thuật toán vì thành phần benchmark thay đổi.
Latency/peak RAM vẫn not_measured khi không có phép đo thực; không tạo số giả từ thời gian Comparison.

## Lệnh Git Bash từ đầu đến cuối

Tại Local:

    cd /d/RAG-Dataset-Builder
    source .venv/Scripts/activate
    python scripts/review_gold_v2.py serve --port 8765

Mở http://127.0.0.1:8765 và thực hiện [quy trình duyệt từng nhãn](gold_v2_manual_review.md). Lỗi trang đã được sửa, nhưng đủ 150 câu vẫn cần duyệt độc lập, bao gồm các quyết định candidate/supplementary. Mẫu pending đã tạo sẵn, không sao chép template audit đè lên human files đang duyệt.

Chỉ sau khi tự xác nhận đủ 150 câu và bấm phê duyệt cuối trong giao diện, mở Git Bash thứ hai hoặc dừng server rồi chạy:

    python scripts/review_gold_v2.py check

Kết quả phải là ready_for_release. Approval phải giữ source_fingerprint hiện hành và SHA-256 đúng file review; giao diện ghi các trường này theo thao tác phê duyệt riêng của bạn. Không chạy release khi vẫn có quyết định chưa hoàn tất.

    python scripts/release_gold_v2.py \
      --approval artifacts/gold_v2_review/human_approval.json \
      --reviews artifacts/gold_v2_review/human_reviews.jsonl

**Các bước dưới đây là tài liệu cho giai đoạn sau; chưa thực hiện trong đợt sửa alignment/chuẩn bị duyệt này.** Chỉ tiếp tục sau phát hành Gold và theo kế hoạch được trưởng nhóm cho phép:

    python scripts/map_gold_v2.py
    python scripts/build_all_indexes.py --validate-only
    python scripts/prepare_query_embeddings_v2.py prepare

Lệnh index chỉ validate-only, tuyệt đối không cần build lại.

Upload artifacts/kaggle/gold_eval_v2_queries.zip thành private Kaggle Dataset, mở notebooks/embed_queries_v2.ipynb, chọn GPU T4 x2 và Run All.
Notebook chỉ có 300 query. Tải gold_v2_query_output.zip về Local.

Có thể chạy entry point tương đương trên Kaggle bằng Python đã cài requirements-embedding.txt:

    python /path/to/package/scripts/embed_queries_v2.py \
      --package /path/to/package \
      --output /kaggle/working/queries_v2_run \
      --num-gpus 2

Trở lại Git Bash Local, thay đường dẫn output tải về:

    QUERY_OUTPUT=/d/Downloads/gold_v2_query_output.zip
    python scripts/prepare_query_embeddings_v2.py import --source "$QUERY_OUTPUT" --validate-only
    python scripts/prepare_query_embeddings_v2.py import --source "$QUERY_OUTPUT"

Development V2, chọn version rõ ràng:

    python scripts/evaluate_gold_release.py --gold-release gold_eval_v2.0 --split dev --dry-run
    python scripts/evaluate_gold_release.py --gold-release gold_eval_v2.0 --split dev
    python scripts/prepare_evaluation_freeze_v2.py

Tạo bản sao freeze rồi **trưởng nhóm duyệt thủ công**:

    cp artifacts/evaluation_freeze_v2/freeze_manifest.draft.json artifacts/evaluation_freeze_v2/freeze_manifest.approved.json
    date -u +"%Y-%m-%dT%H:%M:%SZ"
    notepad.exe "$(cygpath -w "$PWD/artifacts/evaluation_freeze_v2/freeze_manifest.approved.json")"

Giữ nguyên payload và payload_sha256. Đổi status=approved, điền approval.approved_by/approved_at_utc/payload_sha256 như protocol V1, giữ gold_version V2.
Chỉ sau khi Gold approval và Freeze approval hợp lệ:

    python scripts/evaluate_gold_release.py \
      --gold-release gold_eval_v2.0 \
      --split test \
      --freeze artifacts/evaluation_freeze_v2/freeze_manifest.approved.json \
      --dry-run
    python scripts/evaluate_gold_release.py \
      --gold-release gold_eval_v2.0 \
      --split test \
      --freeze artifacts/evaluation_freeze_v2/freeze_manifest.approved.json
    python scripts/compare_experiments_v2.py --dry-run
    python scripts/compare_experiments_v2.py

Báo cáo ở reports/comparison_v2/final_report.md và publication/. V1 vẫn dùng nguyên các lệnh cũ, hoặc chọn --gold-release gold_eval_v1.0 qua dispatcher.
Không tạo lại Document Embeddings/FAISS, không import output query V2 qua importer aggregate V1.

Kiểm thử toàn bộ, không thay 275 test cũ:

    python scripts/run_evaluation_checks.py --output-dir reports/gold_v2_migration/tests_final

Fixture/native FAISS dùng TemporaryDirectory và research_eligible=false; không là kết quả nghiên cứu.
