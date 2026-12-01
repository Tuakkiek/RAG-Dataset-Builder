"""Run an Okapi BM25 retrieval baseline over all chunks in data/chunked/chunks.jsonl
using the Pro Max gold evaluation datasets (01_sach.jsonl and 02_giao-trinh.jsonl).

Outputs:
    - Prints full retrieval metrics to stdout
    - Writes a markdown report to reports/gold_eval_01_02_baseline.md
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_PATH = ROOT / "data" / "chunked" / "chunks.jsonl"
GOLD_01_PATH = ROOT / "data" / "evaluation" / "gold" / "01_sach.jsonl"
GOLD_02_PATH = ROOT / "data" / "evaluation" / "gold" / "02_giao-trinh.jsonl"
REPORT_PATH = ROOT / "reports" / "gold_eval_01_02_baseline.md"

TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if len(t) >= 2]


class BM25Index:
    """Memory-efficient inverted-index Okapi BM25 over chunks.jsonl."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_meta: list[tuple[str, str, str]] = []  # (chunk_id, parent_id, doc_id)
        self.doc_len: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.avgdl: float = 0.0
        self.n_docs: int = 0

    @classmethod
    def build(cls, chunks_path: Path, include_metadata: bool = False) -> "BM25Index":
        t0 = time.perf_counter()
        index = cls()
        total_len = 0
        with chunks_path.open("r", encoding="utf-8") as f:
            for doc_idx, line in enumerate(f):
                row = json.loads(line)
                text = row.get("text", "")
                if include_metadata:
                    sec = " ".join(row.get("section_path", []))
                    title = row.get("document_title", "")
                    text = f"{title} {sec} {text}"
                tokens = tokenize(text)
                dl = len(tokens)
                index.doc_meta.append((row["chunk_id"], row["parent_id"], row["doc_id"]))
                index.doc_len.append(dl)
                total_len += dl
                tf = Counter(tokens)
                for term, freq in tf.items():
                    index.postings[term].append((doc_idx, freq))

        index.n_docs = len(index.doc_meta)
        index.avgdl = total_len / max(index.n_docs, 1)
        elapsed = time.perf_counter() - t0
        mode = "text+metadata" if include_metadata else "text-only"
        print(f"Built BM25 index ({mode}): {index.n_docs} chunks, {len(index.postings)} terms in {elapsed:.2f}s")
        return index

    def search(self, query: str, top_k: int = 50) -> list[tuple[int, float]]:
        q_tokens = tokenize(query)
        if not q_tokens:
            return []
        scores: dict[int, float] = defaultdict(float)
        n = self.n_docs
        k1 = self.k1
        b = self.b
        avgdl = self.avgdl

        for term in set(q_tokens):
            plist = self.postings.get(term)
            if not plist:
                continue
            df = len(plist)
            idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
            for doc_idx, tf in plist:
                dl = self.doc_len[doc_idx]
                denom = tf + k1 * (1.0 - b + b * dl / avgdl)
                scores[doc_idx] += idf * (tf * (k1 + 1.0)) / denom

        if not scores:
            return []
        return sorted(scores.items(), key=lambda x: -x[1])[:top_k]


def find_rank(results: list[tuple[int, float]], index: BM25Index, target_set: set[str], field_idx: int) -> int | None:
    for rank, (doc_idx, _) in enumerate(results, start=1):
        if index.doc_meta[doc_idx][field_idx] in target_set:
            return rank
    return None


def compute_metrics(ranks: list[int | None]) -> dict[str, float]:
    n = len(ranks)
    if n == 0:
        return {"n": 0, "hit@1": 0.0, "hit@3": 0.0, "hit@5": 0.0, "hit@10": 0.0, "mrr@10": 0.0}
    return {
        "n": n,
        "hit@1": sum(1 for r in ranks if r is not None and r <= 1) / n,
        "hit@3": sum(1 for r in ranks if r is not None and r <= 3) / n,
        "hit@5": sum(1 for r in ranks if r is not None and r <= 5) / n,
        "hit@10": sum(1 for r in ranks if r is not None and r <= 10) / n,
        "mrr@10": sum((1.0 / r) for r in ranks if r is not None and r <= 10) / n,
    }


def evaluate_suite(index: BM25Index, items: list[dict], top_k: int = 20) -> tuple[dict, list[dict]]:
    primary_records: list[dict] = []
    variant_rel_ranks: list[int | None] = []
    variant_exact_ranks: list[int | None] = []
    variant_parent_ranks: list[int | None] = []
    variant_doc_ranks: list[int | None] = []

    for item in items:
        cid_set = {item["chunk_id"]}
        rel_set = set(item["relevant_chunk_ids"])
        pid_set = {item["parent_id"]}
        did_set = {item["doc_id"]}

        res = index.search(item["question"], top_k=top_k)
        r_exact = find_rank(res, index, cid_set, 0)
        r_rel = find_rank(res, index, rel_set, 0)
        r_parent = find_rank(res, index, pid_set, 1)
        r_doc = find_rank(res, index, did_set, 2)

        v_ranks_rel: list[int | None] = []
        for vq in item["query_variants"]:
            vres = index.search(vq, top_k=top_k)
            vr_exact = find_rank(vres, index, cid_set, 0)
            vr_rel = find_rank(vres, index, rel_set, 0)
            vr_parent = find_rank(vres, index, pid_set, 1)
            vr_doc = find_rank(vres, index, did_set, 2)
            variant_exact_ranks.append(vr_exact)
            variant_rel_ranks.append(vr_rel)
            variant_parent_ranks.append(vr_parent)
            variant_doc_ranks.append(vr_doc)
            v_ranks_rel.append(vr_rel)

        primary_records.append(
            {
                "item": item,
                "r_exact": r_exact,
                "r_rel": r_rel,
                "r_parent": r_parent,
                "r_doc": r_doc,
                "variant_rel_ranks": v_ranks_rel,
            }
        )

    summary = {
        "primary_exact": compute_metrics([x["r_exact"] for x in primary_records]),
        "primary_relevant": compute_metrics([x["r_rel"] for x in primary_records]),
        "primary_parent": compute_metrics([x["r_parent"] for x in primary_records]),
        "primary_doc": compute_metrics([x["r_doc"] for x in primary_records]),
        "variants_exact": compute_metrics(variant_exact_ranks),
        "variants_relevant": compute_metrics(variant_rel_ranks),
        "variants_parent": compute_metrics(variant_parent_ranks),
        "variants_doc": compute_metrics(variant_doc_ranks),
    }
    return summary, primary_records


def fmt_pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def fmt_mrr(x: float) -> str:
    return f"{x:.3f}"


def fmt_rank(r: int | None) -> str:
    return str(r) if r is not None else ">20"


def build_markdown_report(
    n_chunks: int,
    text_summary: dict,
    text_records: list[dict],
    meta_summary: dict,
) -> str:
    lines: list[str] = []
    lines.append("# Gold Evaluation Baseline Report (`01_sach` & `02_giao-trinh`)")
    lines.append("")
    lines.append(f"- **Kho dữ liệu truy xuất:** `{n_chunks:,}` chunks từ `data/chunked/chunks.jsonl`")
    lines.append("- **Bộ đánh giá:** `30` câu hỏi chính (`18` sách + `12` giáo trình; `15 vi` + `15 en`) và `60` biến thể truy vấn (`query_variants`)")
    lines.append("- **Thuật toán baseline:** Okapi BM25 (`k1 = 1.5`, `b = 0.75`), so sánh 2 cấu hình: `text-only` và `text + title/section`")
    lines.append("")
    lines.append("## 1. Tổng hợp kết quả Retrieval Baseline")
    lines.append("")
    lines.append("| Cấu hình | Tập truy vấn | Granularity | N | Hit@1 | Hit@3 | Hit@5 | Hit@10 | MRR@10 |")
    lines.append("| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |")

    rows = [
        ("BM25 (text-only)", "Primary Question", "Exact `chunk_id`", text_summary["primary_exact"]),
        ("BM25 (text-only)", "Primary Question", "`relevant_chunk_ids`", text_summary["primary_relevant"]),
        ("BM25 (text-only)", "Primary Question", "`parent_id`", text_summary["primary_parent"]),
        ("BM25 (text-only)", "Primary Question", "`doc_id`", text_summary["primary_doc"]),
        ("BM25 (text-only)", "Query Variants", "`relevant_chunk_ids`", text_summary["variants_relevant"]),
        ("BM25 (text-only)", "Query Variants", "`parent_id`", text_summary["variants_parent"]),
        ("BM25 (text + metadata)", "Primary Question", "Exact `chunk_id`", meta_summary["primary_exact"]),
        ("BM25 (text + metadata)", "Primary Question", "`relevant_chunk_ids`", meta_summary["primary_relevant"]),
        ("BM25 (text + metadata)", "Primary Question", "`parent_id`", meta_summary["primary_parent"]),
        ("BM25 (text + metadata)", "Query Variants", "`relevant_chunk_ids`", meta_summary["variants_relevant"]),
    ]
    for cfg, qset, gran, m in rows:
        lines.append(
            f"| {cfg} | {qset} | {gran} | {m['n']} | {fmt_pct(m['hit@1'])} | {fmt_pct(m['hit@3'])} | {fmt_pct(m['hit@5'])} | {fmt_pct(m['hit@10'])} | {fmt_mrr(m['mrr@10'])} |"
        )

    lines.append("")
    lines.append("## 2. Phân tích theo Nguồn, Ngôn ngữ và Độ khó (`BM25 text-only`, `relevant_chunk_ids`)")
    lines.append("")
    lines.append("| Nhóm | Số câu | Hit@1 | Hit@3 | Hit@5 | Hit@10 | MRR@10 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")

    groups = [
        ("Nguồn: `01_sach`", [r for r in text_records if r["item"]["id"].startswith("GOLD-01")]),
        ("Nguồn: `02_giao-trinh`", [r for r in text_records if r["item"]["id"].startswith("GOLD-02")]),
        ("Ngôn ngữ: `en`", [r for r in text_records if r["item"]["language"] == "en"]),
        ("Ngôn ngữ: `vi`", [r for r in text_records if r["item"]["language"] == "vi"]),
        ("Độ khó: `easy`", [r for r in text_records if r["item"]["difficulty"] == "easy"]),
        ("Độ khó: `medium`", [r for r in text_records if r["item"]["difficulty"] == "medium"]),
        ("Độ khó: `hard`", [r for r in text_records if r["item"]["difficulty"] == "hard"]),
    ]
    for label, sub in groups:
        m = compute_metrics([x["r_rel"] for x in sub])
        lines.append(
            f"| {label} | {m['n']} | {fmt_pct(m['hit@1'])} | {fmt_pct(m['hit@3'])} | {fmt_pct(m['hit@5'])} | {fmt_pct(m['hit@10'])} | {fmt_mrr(m['mrr@10'])} |"
        )

    lines.append("")
    lines.append("## 3. Chẩn đoán từng câu hỏi (`BM25 text-only`)")
    lines.append("")
    lines.append("| ID | Lang | Diff | Primary Rank (`rel_chunk`) | Parent Rank | Doc Rank | Variant Ranks | Ghi chú |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |")

    hard_retrieval_items: list[str] = []
    for rec in text_records:
        it = rec["item"]
        vr = ", ".join(fmt_rank(x) for x in rec["variant_rel_ranks"])
        r_rel = rec["r_rel"]
        if r_rel is None or r_rel > 10:
            note = "Semantic gap (BM25 miss >10)"
            hard_retrieval_items.append(it["id"])
        elif any(x is None or x > 10 for x in rec["variant_rel_ranks"]):
            note = "Variant tests semantic recall"
        elif r_rel <= 3:
            note = "Strong lexical + semantic anchor"
        else:
            note = "Moderate lexical match"
        lines.append(
            f"| {it['id']} | {it['language']} | {it['difficulty']} | {fmt_rank(r_rel)} | {fmt_rank(rec['r_parent'])} | {fmt_rank(rec['r_doc'])} | {vr} | {note} |"
        )

    lines.append("")
    lines.append("## 4. Nhận xét kỹ thuật cho đội phát triển RAG")
    lines.append("")
    lines.append(
        f"- **Giá trị của Parent-Document & Metadata Retrieval:** So sánh `Exact chunk_id` với `parent_id` và cấu hình `text + metadata` cho thấy tác động trực tiếp của cấu trúc phân cấp tài liệu (`section_path` + `document_title`) khi tìm kiếm trong kho `{n_chunks:,}` chunks."
    )
    if hard_retrieval_items:
        joined = ", ".join(hard_retrieval_items)
        lines.append(
            f"- **Các ca cần Dense / Hybrid Embedding (`BM25 rank > 10`):** `{joined}` là các ca kiểm thử tốt để đo độ nhạy ngữ nghĩa khi từ khóa bề mặt không trùng khớp trực tiếp."
        )
    else:
        lines.append(
            "- **Độ phân biệt của `query_variants`:** Các biến thể truy vấn giúp kiểm thử tính ổn định của bộ truy xuất khi diễn đạt khác từ khóa gốc."
        )
    lines.append(
        "- **Kiểm soát Hallucination:** Mỗi mẫu đều đính kèm `key_points`, `evidence_clean` và `must_not_claim` sẵn sàng cho pipeline chấm tự động bằng LLM-as-a-Judge."
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    items_01 = [json.loads(l) for l in GOLD_01_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    items_02 = [json.loads(l) for l in GOLD_02_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    all_items = items_01 + items_02

    idx_text = BM25Index.build(CHUNKS_PATH, include_metadata=False)
    text_summary, text_records = evaluate_suite(idx_text, all_items)

    idx_meta = BM25Index.build(CHUNKS_PATH, include_metadata=True)
    meta_summary, _ = evaluate_suite(idx_meta, all_items)

    report = build_markdown_report(idx_text.n_docs, text_summary, text_records, meta_summary)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8", newline="\n")

    print(f"Wrote baseline report -> {REPORT_PATH}")
    print("BM25 text-only primary (relevant_chunk_ids):", text_summary["primary_relevant"])
    print("BM25 text-only primary (parent_id)         :", text_summary["primary_parent"])
    print("BM25 text-only variants (relevant_chunk_ids):", text_summary["variants_relevant"])
    print("BM25 text+meta primary (relevant_chunk_ids):", meta_summary["primary_relevant"])


if __name__ == "__main__":
    main()
