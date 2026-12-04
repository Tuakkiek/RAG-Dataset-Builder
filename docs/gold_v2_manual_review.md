# Duyệt thủ công Gold Evaluation V2 trên Local

> Quy trình lịch sử: trưởng nhóm đã thay thế bước duyệt từng câu bằng bulk acceptance và Gold V2 đã phát hành. Không sử dụng công cụ này để sửa release. Bước hiện tại là [Query Embedding trên Kaggle](gold_v2_bulk_release.md).

## Trạng thái bàn giao

GOLD-V2-09-004 đã được đối chiếu PDF trang 3–4 và canonical source span `[562,909)` (page_idx `[2,3]`). Metadata evidence hiện là `pages=[3,4]`, `page_start=3`, `page_end=4`. Câu hỏi, đáp án, variant và split giữ nguyên. Audit sau sửa kiểm tra đủ 150/150 câu/evidence, không còn lỗi kỹ thuật; việc này chưa phải phê duyệt chuyên gia.

Đã tạo sẵn trong `artifacts/gold_v2_review/`:

| Tệp | Mục đích |
| --- | --- |
| `human_reviews.jsonl` | Đủ 150 câu, tất cả `decision=pending`, tên/thời điểm duyệt để trống, hai cờ kiểm tra đều false. |
| `human_approval.json` | Schema `gold_v2_approval_v1`, trạng thái `awaiting_human_approval`; tên, thời điểm và checksum review để trống. |
| `session_manifest.json` | Khóa fingerprint của tám input Gold V2 và đường dẫn audit tương ứng. |
| `review_table.html` | Bảng đọc đủ nội dung 150 câu, 24 câu trong Review Queue đứng đầu và được tô màu. |
| `review_table.csv` | Cùng nội dung, UTF-8 BOM; có thể mở bằng Excel. Đây là bản xuất để đọc, không nhập quyết định từ CSV. |

Bảng chứa câu hỏi, đáp án, variant, evidence quote, tài liệu nguồn/trang PDF, relevant IDs, candidate IDs và vấn đề cần quyết định. Tệp bảng không phải kết quả nghiên cứu và không cập nhật trạng thái duyệt trực tiếp; dùng giao diện để lưu quyết định.

## Mở công cụ

Chạy trong Git Bash:

```bash
cd /d/RAG-Dataset-Builder
source .venv/Scripts/activate
python scripts/review_gold_v2.py serve --port 8765
```

Giữ cửa sổ này mở, đợi dòng `Gold V2 review: http://127.0.0.1:8765`, rồi mở địa chỉ đó bằng trình duyệt. Nếu công cụ đang chạy sẵn, mở địa chỉ trực tiếp; chỉ chạy một phiên công cụ ghi review. Dừng bằng Ctrl+C. Mở lại bằng cùng lệnh để tiếp tục từ quyết định đã lưu.

Công cụ chỉ dùng Local CPU và thư viện đã có của repository; không tải Qwen, không gọi embedding, retrieval evaluation, comparison hay release. Chỉ lắng nghe tại `127.0.0.1`.

## Duyệt một câu

1. Nhập họ tên thật ở **Người duyệt thực tế**. Chọn câu trong danh sách, ưu tiên 24 câu đầu. Có thể lọc **24 câu trong Review Queue** hoặc **Chưa hoàn tất**.
2. Đọc cả **Câu hỏi**, **Đáp án**, **Variant**. Kiểm tra đáp án đúng với câu hỏi, variant giữ nguyên ý nghĩa và ngôn ngữ dự kiến.
3. Đọc từng evidence, mở **PDF tại trang…** và **Structured Content** để đối chiếu nguyên văn, nguồn và trang. Số trang là vị trí PDF tính từ 1; canonical `page_idx` tính từ 0. Nếu quote vượt trang, khai báo tất cả trang quote thực sự chạm tới. Relevant IDs là nhãn nguồn hiện có, chưa phải năm bộ mapping mới.
4. Mở ngữ cảnh từng candidate hoặc nhãn nguồn bổ sung nếu có và đưa ra quyết định theo bảng bên dưới. Không có lựa chọn nào được điền sẵn thay bạn.
5. Sau khi thực sự kiểm tra, đánh dấu hai ô xác nhận nội dung và nguồn. Chọn **Giữ hợp ký tự nguồn và công thức metric V1** nếu đồng ý với chính sách hiện tại. Chính sách này yêu cầu phủ hợp các quote bắt buộc; không biểu diễn quan hệ “đoạn A hoặc đoạn B là đủ”.
6. Nhập nhận xét/lý do, bắt buộc khi có candidate hoặc nhãn nguồn bổ sung. Nếu có nhiều nhãn, ghi rõ lý do cho từng Chunk ID trong cùng ô nhận xét.
7. Chọn **Lưu nháp** nếu chưa kết luận; **Cần sửa nhãn / nội dung** nếu còn lỗi hoặc bất đồng; chỉ chọn **Xác nhận đã duyệt câu này** khi đã kiểm tra xong và chấp nhận nhãn. Hộp xác nhận chỉ duyệt câu đang mở. Bấm **Câu chưa duyệt tiếp theo** để chuyển câu, sau khi đã lưu.

| Loại nhãn / kết luận của bạn | Thao tác chính xác |
| --- | --- |
| Relevant ID hiện có quote đúng | Đối chiếu quote và trang, đánh dấu hai mục kiểm tra rồi xác nhận câu nếu mọi phần khác đã đúng. |
| Relevant ID bổ sung chỉ để truy vết, không là evidence bắt buộc | Chọn **Chỉ truy vết, không phải evidence bắt buộc** (`provenance_only_not_required`), ghi lý do. |
| Relevant ID bổ sung chứa evidence bắt buộc còn thiếu | Chọn **Bắt buộc — cần thêm quote…**, lưu nháp; dùng phần sửa evidence để thêm nguyên văn quote và trang từ ID đó. Sau kiểm định, đối chiếu lại câu đã được đặt về chưa duyệt rồi xác nhận. Không lấy tự động toàn bộ child làm evidence. |
| Candidate không đủ điều kiện làm Gold | Chọn **Đã kiểm tra: không đưa vào Gold…** (`exclude_from_gold`) sau khi đối chiếu ngữ cảnh và ghi rõ lý do. |
| Candidate thực sự tương đương / là evidence thay thế | Chọn **Có thể tương đương…**, ghi lý do rồi **Cần sửa nhãn / nội dung**. Contract hiện tại chặn duyệt trường hợp này. Cần giải quyết thiết kế annotation/metric trước phát hành; không chọn loại bỏ chỉ để vượt kiểm tra. |
| Quote, trang hoặc nguồn đang gán sai | Dùng phần sửa evidence dưới đây; sau sửa phải kiểm tra và duyệt lại câu. |
| Câu hỏi/đáp án/variant, tập relevant IDs hoặc candidate IDs có lỗi | Ghi nội dung sửa mong muốn và ID liên quan, chọn **Cần sửa nhãn / nội dung**. Công cụ cố ý không sửa các trường này; cần một thay đổi annotation được kiểm định và đồng bộ riêng trước khi tiếp tục duyệt. |

Có 13 câu với 14 candidate IDs và 10 câu có nhãn nguồn bổ sung cần quyết định. Không mặc định candidate là Gold, không mặc định mọi nhãn bổ sung là bắt buộc. Việc lưu nháp hoặc đánh dấu cần sửa không tạo phê duyệt.

## Sửa evidence qua giao diện

Mở **Sửa evidence đã gán / thêm quote bắt buộc — không tự duyệt**. Chọn Chunk ID trong các relevant IDs hiện có, dán quote chính xác, nhập trang PDF tăng dần (ví dụ `3,4`). Có thể thêm hoặc bỏ một evidence record nhưng phải giữ ít nhất một record. Nhập lý do đối chiếu nguồn rồi bấm **Áp dụng sửa evidence và kiểm định lại** và tự xác nhận thao tác.

Công cụ đồng bộ bản ghi Gold và bản sao trong Review Queue nếu có, kiểm tra Queries/Mapping và tạo lại validation summary cùng audit đầy đủ 150 câu. Sửa không hợp lệ sẽ khôi phục các input V2 trước sửa. Sửa hợp lệ thay fingerprint; câu bị thay đổi trở về chưa duyệt, các câu không đổi giữ review của bạn. Phê duyệt tổng luôn trở về pending. Bảng HTML/CSV và session manifest được cập nhật, hành động có tên/ngày/lý do được lưu trong `review_events.jsonl`.

Không sửa JSONL hoặc raw Gold bằng trình soạn thảo khi server đang chạy. Nếu checksum thay đổi ngoài công cụ, công cụ dừng ghi để bảo vệ quyết định; dừng server và kiểm tra thay đổi trước khi mở lại. Nếu raw Gold được sửa ngoài công cụ, giữ phiên cũ làm lịch sử và chuẩn bị phiên mới, không sao chép nhãn approved sang fingerprint mới một cách tự động.

## Hoàn tất và phát hành sau khi bạn duyệt

Khi đủ 150/150 câu được xác nhận và không còn trường hợp cần sửa, tự đánh dấu ô xác nhận cuối ở cuối trang, bấm **Ghi phê duyệt cuối cùng của tôi** rồi xác nhận. Đây là bước riêng của bạn; công cụ ghi đúng schema, người duyệt, thời gian UTC thực tế, source fingerprint và SHA-256 của file review. Công cụ không tự chạy release.

Mở Git Bash thứ hai để kiểm tra (hoặc Ctrl+C dừng server trước):

```bash
cd /d/RAG-Dataset-Builder
source .venv/Scripts/activate
python scripts/review_gold_v2.py check
```

Hiện tại kết quả phải là `awaiting_human_review`, `approved=0`, `total=150`. Chỉ sau thao tác phê duyệt cuối của bạn, kết quả mới là `ready_for_release`. Nếu sửa review sau phê duyệt tổng, cần kiểm tra lại và thực hiện lại bước phê duyệt tổng.

**Chỉ khi `check` báo `ready_for_release` và bạn muốn phát hành Gold**, chạy:

```bash
python scripts/release_gold_v2.py \
  --approval artifacts/gold_v2_review/human_approval.json \
  --reviews artifacts/gold_v2_review/human_reviews.jsonl
```

Release kiểm định lại toàn bộ nguồn và phê duyệt trước khi tạo adapter, release manifest và checksums V2. Lệnh này không chạy embedding, Test Evaluation hoặc Comparison. Sau phát hành, công cụ không cho thay annotation; cần release version mới nếu phải sửa.

## Chuẩn bị lại hoặc kiểm tra mã nguồn

Mẫu hiện tại đã được chuẩn bị, không cần tạo lại. Lệnh sau kiểm tra lại audit và giữ nguyên quyết định nếu fingerprint vẫn khớp:

```bash
python scripts/review_gold_v2.py prepare \
  --audit-dir reports/gold_v2_migration/audit_pages_corrected
```

Nếu cần phiên mới sau thay đổi annotation bên ngoài, dùng thư mục mới, giữ phiên cũ:

```bash
python scripts/review_gold_v2.py prepare \
  --session artifacts/gold_v2_review/review_after_annotation_change
python scripts/review_gold_v2.py serve \
  --session artifacts/gold_v2_review/review_after_annotation_change --port 8765
```

Các lệnh `check`/release lúc đó phải dùng đúng `--session` hoặc hai đường dẫn human files của phiên mới. Không dùng audit/template trước sửa trang để duyệt snapshot hiện tại.

Kiểm thử riêng công cụ (toàn bộ dữ liệu thử nằm trong thư mục tạm, không duyệt Gold thật):

```bash
python -m unittest discover -s scripts -p 'test_gold_v2_review.py' -v
```

Audit hiện hành: `reports/gold_v2_migration/current_audit.json` và `reports/gold_v2_migration/audit_pages_corrected/`. Bằng chứng sửa trang, đối chiếu tệp và checksum V1/shared: `reports/gold_v2_review_preparation/`. Audit cũ được giữ làm lịch sử.
