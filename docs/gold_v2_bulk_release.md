# Gold V2: bulk acceptance của trưởng nhóm và chuyển sang Query Embedding

Gold V2 được chấp nhận theo chỉ thị trực tiếp của trưởng nhóm trong cuộc trò chuyện, không qua independent review từng câu. Danh tính lưu là vai trò “Trưởng nhóm nghiên cứu (người dùng trong cuộc trò chuyện này; chưa cung cấp họ tên)”; không suy đoán họ tên. Thời điểm UTC là thời điểm ghi quyết định vào hệ thống, không giả lập ngày rà soát.

## Contract phê duyệt

`human_approval.json` dùng schema mới `gold_v2_bulk_approval_v1`, `approval_mode=research_lead_bulk_acceptance`, `independent_review_performed=false`. Mỗi dòng `human_reviews.jsonl` dùng `decision=accepted_by_research_lead`; hai cờ human content/source checked giữ false. `technical_source_alignment_verified=true` chỉ biểu thị kiểm tra máy trên nguồn canonical, không biểu thị đánh giá chuyên gia.

Schema independent-review cũ vẫn được giữ với yêu cầu đủ từng cờ. Bulk schema yêu cầu chỉ thị rõ ràng của trưởng nhóm, hash của chỉ thị, hash input, đủ ID duy nhất, fingerprint từng câu, kiểm tra nguồn không lỗi, chính sách nhãn bảo thủ và checksum toàn bộ review. Release Manifest công bố chế độ phê duyệt. Các validator downstream hỗ trợ cả hai schema. Mã acceptance mới được đưa vào code hashes cho Freeze V2.

Chỉ thị được lưu tại `reports/gold_v2_bulk_release/authorization.txt`; hồ sơ pending trước thay đổi được lưu cùng thư mục với tiền tố `before_`. Không sử dụng giao diện duyệt từng câu cũ để sửa release đã phát hành.

## Chính sách nhãn

Không thêm candidate chưa xác minh vào Gold. Mọi candidate mang quyết định `exclude_unverified_candidate`; đây là loại bỏ vì chưa xác minh, không phải phán quyết chuyên gia rằng candidate sai.

Source relevant ID chưa có quote tường minh mang quyết định `exclude_without_explicit_evidence`. Nó không tự tạo một yêu cầu retrieval bổ sung. Tám raw input và các ID ban đầu giữ nguyên làm provenance. Danh sách `adapter/label_decisions.json` phân biệt evidence-backed IDs, candidate bị loại và source labels chưa có quote.

Nhãn CH01–CH05 dùng để chấm điểm được tính từ giao của chunks với canonical spans của quote đã xác minh. Nếu một chunk trong danh sách candidate ban đầu tình cờ cũng phủ chính evidence canonical đã chấp nhận, nó vẫn có thể được mapping chọn vì nguồn được xác minh; không có phép tự thêm candidate dựa trên tên/độ tương đồng. Không tạo quan hệ “một trong nhiều evidence thay thế là đủ”, không thay metric V1.

## Tệp cần mang sang Kaggle

- Package: `D:/RAG-Dataset-Builder/artifacts/kaggle/gold_eval_v2_queries.zip`.
- Notebook: `D:/RAG-Dataset-Builder/notebooks/embed_queries_v2.ipynb`.
- SHA-256 package: `artifacts/kaggle/gold_eval_v2_queries.zip.sha256`.

Package chứa đúng bốn query jobs: dev 30, test 120, dev_variants 30, test_variants 120; tổng 300. Không chứa corpus, document vectors, FAISS Index, đáp án hoặc evidence. Các model/revision/config giữ nguyên theo document embeddings đã có.

Upload ZIP thành private Kaggle Dataset, gắn vào notebook, chọn GPU T4 x2, bật Internet để cài dependencies và tải model nếu chưa cache, rồi Run All. `NUM_GPUS=2`, pilot luôn tắt. Nếu tên thư mục Kaggle đã bị đổi dấu gạch dưới thành gạch ngang, đặt `PACKAGE_HINT=""` trong cell đầu và chỉ gắn duy nhất package Query V2; notebook vẫn yêu cầu tìm đúng một manifest và kiểm tra gold version cùng bốn query jobs. Có thể giữ nguyên tên ZIP `gold_eval_v2_queries.zip` để bộ tìm package nhận ra.

Tải `/kaggle/working/gold_v2_query_output.zip` sau khi notebook báo complete, đủ 300 query. Không cần tải lại Document Embedding hay tự xây dựng Index.

## Lệnh Git Bash sau khi Kaggle hoàn tất

```bash
cd /d/RAG-Dataset-Builder
source .venv/Scripts/activate
QUERY_OUTPUT=/c/Users/ADMIN/Downloads/gold_v2_query_output.zip
python scripts/prepare_query_embeddings_v2.py import --source "$QUERY_OUTPUT" --validate-only
python scripts/prepare_query_embeddings_v2.py import --source "$QUERY_OUTPUT"
python scripts/evaluate_gold_release.py --gold-release gold_eval_v2.0 --split dev --dry-run
python scripts/evaluate_gold_release.py --gold-release gold_eval_v2.0 --split dev
python scripts/prepare_evaluation_freeze_v2.py
```

Thay `QUERY_OUTPUT` nếu file được tải về nơi khác. Import kiểm tra đủ bốn artifact, source fingerprints, config, checksum, thứ tự ID, dimensions và L2 norms. Các lệnh ở trên chưa chạy trong đợt phát hành/package này.

Sau Dev, trưởng nhóm duyệt Freeze V2 riêng. Bulk Gold acceptance không đồng nghĩa Freeze Approval. Tạo bản sao draft nếu chưa có approved file:

```bash
cp -n artifacts/evaluation_freeze_v2/freeze_manifest.draft.json artifacts/evaluation_freeze_v2/freeze_manifest.approved.json
date -u +"%Y-%m-%dT%H:%M:%SZ"
notepad.exe "$(cygpath -w "$PWD/artifacts/evaluation_freeze_v2/freeze_manifest.approved.json")"
```

Giữ nguyên `payload`, `payload_sha256`, `gold_version`. Chỉ khi thực sự đồng ý, đổi `status` thành `approved` và điền `approval` gồm `approved_by`, `approved_at_utc`, `payload_sha256` bằng đúng hash cấp trên. Bước này vẫn do trưởng nhóm quyết định.

Chỉ sau Freeze Approval V2 hợp lệ:

```bash
python scripts/evaluate_gold_release.py --gold-release gold_eval_v2.0 --split test \
  --freeze artifacts/evaluation_freeze_v2/freeze_manifest.approved.json --dry-run
python scripts/evaluate_gold_release.py --gold-release gold_eval_v2.0 --split test \
  --freeze artifacts/evaluation_freeze_v2/freeze_manifest.approved.json
python scripts/compare_experiments_v2.py --dry-run
python scripts/compare_experiments_v2.py
```

Khi báo cáo nghiên cứu, công bố Gold V2 được bulk accepted bởi trưởng nhóm và chưa được rà soát độc lập từng câu. Test V2 có câu nguồn gốc V1; chênh lệch điểm V1/V2 còn chịu ảnh hưởng thành phần benchmark.
