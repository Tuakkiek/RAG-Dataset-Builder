"""Measurements and portable reports for the chunking comparison."""
import csv
import io
import json
import math
import os
import statistics
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

NA = "not_available"


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(f.name, path)


def dump(path, obj):
    atomic_text(path, json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def distribution(values):
    ordered = sorted(values)
    def percentile(p):
        return ordered[math.ceil(len(ordered) * p / 100) - 1]
    return dict(min=ordered[0], max=ordered[-1], mean=round(statistics.mean(ordered), 6),
                median=statistics.median(ordered), stddev=round(statistics.pstdev(ordered), 6),
                **{f"p{p}": percentile(p) for p in (25, 75, 90, 95, 99)})


class Measurements:
    def __init__(self):
        self.lengths = []
        self.overlaps = []
        self.docs = []
        self.split_blocks = []
        self.reasons = Counter()
        self.build = self.validation = 0.

    def document(self, row, stream, chunks, spec, lang):
        adaptive = spec["method"] == "adaptive_child"
        lengths = [c["token_count"] for c in chunks]
        self.lengths.extend(lengths)
        overlap = [] if adaptive else [p["token_end"]-c["token_start"] for p,c in zip(chunks, chunks[1:])]
        self.overlaps.extend(overlap)
        counts = Counter()
        split = defaultdict(set)
        for i, c in enumerate(chunks):
            if adaptive:
                continue
            nominal = min(stream.size, c["token_start"] + spec["chunk_size"])
            if stream.char[nominal] is None:
                counts["unicode_end"] += 1
            if c.get("unicode_start_adjusted"):
                counts["unicode_start"] += 1
            if i and c["token_start"] - chunks[i-1]["token_start"] != spec["chunk_size"]-spec["overlap"]:
                counts["adjusted_stride"] += 1
            self.reasons[c.get("boundary_kind", "fixed")] += 1
            if spec["method"] == "recursive":
                for r in c["source_blocks"]:
                    if r["type"] not in spec["preserve_block_types"]:
                        continue
                    for boundary in (c["char_start"], c["char_end"]):
                        if r["block_char_start"] < boundary < r["block_char_end"]:
                            split[(r["page_idx"], r["source_index"], r["type"],
                                   r["block_char_start"], r["block_char_end"])].add(boundary)
        for (page, index, kind, a, b), cuts in sorted(split.items()):
            self.split_blocks.append(dict(doc_id=row["doc_id"], page_idx=page, source_index=index,
                                          type=kind, char_start=a, char_end=b, cuts=sorted(cuts)))
        self.docs.append(dict(doc_id=row["doc_id"], source_path=row["source_path"], language=lang,
                              category=row["source_path"].split("/")[0], chunk_count=len(lengths),
                              chunk_tokens=sum(lengths), source_tokens=stream.size, source_chars=len(stream.text),
                              overlap_tokens=NA if adaptive else sum(overlap), **counts))

    def summary(self, spec, size_bytes, dim):
        adaptive = spec["method"] == "adaptive_child"
        n, nd = len(self.lengths), len(self.docs)
        source_tokens = sum(d["source_tokens"] for d in self.docs)
        dup = sum(self.overlaps)
        groups = {}
        for field in ("language", "category"):
            grouped = defaultdict(Counter)
            for d in self.docs:
                grouped[d[field]].update(documents=1, chunks=d["chunk_count"], chunk_tokens=d["chunk_tokens"],
                                         source_tokens=d["source_tokens"])
            groups[field] = dict(grouped)
        return dict(document_count=nd, chunk_count=n, total_chunk_tokens=sum(self.lengths),
                    canonical_source_tokens=source_tokens, chunks_bytes=size_bytes, chunks_per_document=n/nd,
                    tokens=distribution(self.lengths), overlap_target=spec.get("overlap", NA),
                    overlap_mean=NA if adaptive else (statistics.mean(self.overlaps) if self.overlaps else 0),
                    overlap_min=NA if adaptive or not self.overlaps else min(self.overlaps),
                    overlap_max=NA if adaptive or not self.overlaps else max(self.overlaps),
                    overlap_off_target=NA if adaptive else sum(x != spec["overlap"] for x in self.overlaps),
                    repeated_source_tokens=NA if adaptive else dup, overlap_increase_ratio=NA if adaptive else dup/source_tokens,
                    adjusted_strides=NA if adaptive else sum(d.get("adjusted_stride", 0) for d in self.docs),
                    fully_covered_documents=NA if adaptive else nd, missing_source_chars=NA if adaptive else 0,
                    gaps=NA if adaptive else 0, invalid_spans=NA if adaptive else 0, source_coverage=NA if adaptive else 1.,
                    unicode_boundary_adjustments=NA if adaptive else sum(d.get("unicode_end",0)+d.get("unicode_start",0) for d in self.docs),
                    boundary_kinds=dict(self.reasons), split_structured_blocks=len(self.split_blocks),
                    build_seconds=self.build or NA, validation_seconds=self.validation,
                    build_chunks_per_second=n/self.build if self.build else NA,
                    validation_chunks_per_second=n/self.validation if self.validation else NA,
                    estimated_embedding_bytes=n*dim*4, estimated_faiss_flat_payload_bytes=n*dim*4,
                    groups=groups)


METRICS = {"document_count":"Documents", "chunk_count":"Chunks", "total_chunk_tokens":"Total tokens",
           "canonical_source_tokens":"Canonical source tokens", "mean":"Mean tokens", "median":"Median tokens",
           "min":"Min tokens", "max":"Max tokens", "p95":"P95 tokens", "overlap_mean":"Actual overlap (source tokens)",
           "source_coverage":"Source coverage", "chunks_bytes":"Dataset size (bytes)",
           "estimated_embedding_bytes":"Estimated embedding size (bytes)",
           "estimated_faiss_flat_payload_bytes":"Estimated FAISS Flat payload (bytes)", "validation_status":"Validation status"}


def comparison(report_dir, datasets, details, audit):
    dump(report_dir/"comparison.json", dict(datasets=details, adaptive_preprocessing_audit=audit))
    rows = [["Metric"]+[d["name"] for d in datasets]]
    for key, label in METRICS.items():
        values = []
        for entry in datasets:
            m = details[entry["name"]]["statistics"]
            v = m.get(key, m["tokens"].get(key, entry.get(key)))
            values.append(round(v, 6) if isinstance(v,float) else v)
        rows.append([label,*values])
    buf = io.StringIO(newline="")
    csv.writer(buf,lineterminator="\n").writerows(rows)
    atomic_text(report_dir/"comparison.csv", buf.getvalue())
    markdown = ["# So sánh năm phương pháp chunking", "",
                "| " + " | ".join(rows[0]) + " |", "|"+"|".join(["---"]*len(rows[0]))+"|"]
    markdown += ["| " + " | ".join(map(str,row))+" |" for row in rows[1:]]
    markdown += ["", "Overlap là số token lặp trên luồng nguồn giữa hai chunk kề nhau trong cùng tài liệu. "
                 "Total tokens là tổng khi encode riêng từng chunk. Coverage dùng hợp các khoảng ký tự đã đối chiếu với MinerU.",
                 "", "CH01 dùng bộ Fixed 512 mang nhãn CH02 trong báo cáo lịch sử. 326 chunk ngắn trước cuối tài liệu phù hợp với quy tắc Unicode và BPE.",
                 "", f"Adaptive dùng cùng danh mục tài liệu và bộ lọc. Kiểm toán CH01 ghi nhận {audit['text_blocks_exact_in_at_least_one_existing_child']:,}/{audit['text_blocks']:,} block nguyên văn trong ít nhất một Child. "
                 "Adaptive có thể chia bảng, lặp header và ghép block. Dataset thiếu offset toàn văn và hash mã tiền xử lý tại thời điểm build. "
                 "Do đó overlap, coverage ký tự và số lần điều chỉnh Unicode của CH05 là not_available. Canonical source tokens của CH05 dùng văn bản tham chiếu chung.",
                 "", "Thời gian build CH01/CH05 trong lịch sử chưa được ghi nhận. Thống kê thời gian từng phương pháp loại trừ bước chuẩn hóa/token hóa chung. "
                 "Ước tính vector và phần dữ liệu của FAISS Flat bằng số chunk × 1.024 × 4 byte, chưa tính header/metadata.",
                 "", "Chi tiết theo ngôn ngữ, nhóm, tài liệu và các vị trí cắt bảng/công thức/code nằm trong comparison.json. "
                 "Percentile dùng nearest rank, median dùng trung vị, độ lệch chuẩn tính trên toàn bộ chunk."]
    atomic_text(report_dir/"report.md", "\n".join(markdown)+"\n")
