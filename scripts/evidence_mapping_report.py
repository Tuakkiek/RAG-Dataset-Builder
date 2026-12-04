"""Comparison artifacts for deterministic evidence mappings."""
import csv
import io

from chunking_report import atomic_text, dump

FIELDS = [("questions","Gold Questions"),("evidence_count","Gold Evidence"),("evidence_complete","Mapped Evidence"),
          ("coverage_mean","Mapping Coverage Mean"),("coverage_min","Mapping Coverage Min"),
          ("single_match","Evidence in Single Chunk"),("multiple_matches","Evidence Mapped to Multiple Chunks"),
          ("cross_chunk_required","Evidence Requiring Multiple Chunks"),("full_chunk_match","Evidence with Full Chunk Match"),
          ("redundant_full_matches","Evidence with Multiple Full Matches"),("unique_relevant_chunks","Unique Relevant Chunk IDs"),
          ("total_relevant_chunk_labels","Total Question-level Chunk Labels"),("relevant_chunks_mean","Relevant Chunks per Question"),
          ("overlap_affected","Evidence with Duplicate Character Coverage"),("repeated_covered_characters","Repeated Covered Characters"),
          ("ambiguous","Ambiguous Mapping"),("unresolved","Unresolved Mapping")]


def write_report(folder, stats, overlaps, result):
    dump(folder/"comparison.json",dict(datasets=stats,resources=result["timings"],coverage_definition="labeled_source_character_union_v1"))
    dump(folder/"dev_test_overlap.json",overlaps)
    names = list(stats)
    rows = [["Metric",*names]]
    for key,title in FIELDS:
        rows.append([title,*[round(stats[n][key],6) if isinstance(stats[n][key],float) else stats[n][key] for n in names]])
    rows.append(["Dev/Test Shared Chunks",*[len(overlaps[n]["shared_chunk_ids"]) for n in names]])
    rows.append(["Validation Status",*[stats[n]["validation"]["status"] for n in names]])
    buf = io.StringIO(newline="")
    csv.writer(buf,lineterminator="\n").writerows(rows)
    atomic_text(folder/"comparison.csv",buf.getvalue())
    text = ["# So sánh Evidence Mapping", "", "| "+" | ".join(rows[0])+" |",
            "|"+"|".join(["---"]*len(rows[0]))+"|"]
    text += ["| "+" | ".join(map(str,r))+" |" for r in rows[1:]]
    text += ["", "Mỗi phương pháp dùng cùng 171 vị trí Evidence từ CH01 đã xác minh lại với Gold release và MinerU. "
             "CH01 giữ nguyên mapping gốc, thư mục fixed_512_adapter cung cấp các trường bổ sung cho hợp đồng dùng chung.",
             "", "Single Chunk đếm Evidence có đúng một matched chunk. Multiple Chunks đếm Evidence có nhiều matched chunk. "
             "Requiring Multiple Chunks chỉ đếm trường hợp cần ít nhất hai chunk để phủ toàn bộ. "
             "Số chunk tối thiểu được tính chính xác bằng quy hoạch động tập phủ trên các đoạn nguồn cơ sở.",
             "", "Relevance dùng giao ký tự dương với Evidence đã xác minh. Mọi chunk hợp lệ đều được giữ. Coverage lấy hợp các khoảng, "
             "nhóm theo Doc ID. Repeated Covered Characters bằng tổng phần giao từng chunk trừ độ dài hợp. "
             "Các nhãn unclassified, direct, supporting và alternative giữ nguyên quyết định review.",
             "", "Overlap có thể tạo thêm Relevant Chunk ID cho cùng nội dung Evidence. Vì thế Recall dựa trên ID có mẫu số phụ thuộc "
             "số chunk trùng nội dung. Evidence Coverage sau này đo phần ký tự nguồn có trong kết quả truy xuất. "
             "Sự khác nhau về số nhãn và ranh giới cần được tính đến khi phân tích hai chỉ số.",
             "", "Adaptive được đối chiếu toàn bộ text Child với các block nguồn mà Child tham chiếu. "
             "Trang có ảnh metadata-only được loại khỏi ràng buộc định vị text. Mọi Child cùng block Evidence là ứng viên kiểm tra, "
             "kể cả Child chưa có trong nhãn Gold gốc. Bảng adaptive_label_differences.json lưu các tập nhãn gốc và suy ra.",
             "", "Dev/Test dùng chung toàn corpus. dev_test_overlap.json ghi riêng tài liệu chung, chunk chung và phần Evidence nguồn chung "
             "cùng cặp Question ID liên quan. Thành phần và thứ tự các tập kế thừa release.",
             "", "Chi tiết theo ngôn ngữ, chín nhóm tài liệu, split, role và phân phối số chunk tối thiểu nằm trong comparison.json."]
    if all(n in stats for n in ("fixed_512","fixed_256","sliding_512_64","recursive_512_64","adaptive_child")):
        text += ["", "## Ranh giới Evidence", "",
                 f"Fixed 256 có {stats['fixed_256']['cross_chunk_required']} Evidence cần nhiều chunk, Fixed 512 có {stats['fixed_512']['cross_chunk_required']}. "
                 f"Sliding có {stats['sliding_512_64']['full_chunk_match']} Evidence có một chunk chứa trọn, Recursive có {stats['recursive_512_64']['full_chunk_match']}, "
                 f"Adaptive có {stats['adaptive_child']['full_chunk_match']}. "
                 f"Sliding có {stats['sliding_512_64']['redundant_full_matches']} Evidence được nhiều chunk chứa trọn và Recursive có {stats['recursive_512_64']['redundant_full_matches']}.",
                 "", "Các số liệu phản ánh cấu trúc nhãn và mức độ phân mảnh Evidence trong dataset. "
                 "Kết quả truy xuất thực tế sẽ cần được đo sau khi có Embedding và Index."]
    atomic_text(folder/"report.md","\n".join(text)+"\n")
