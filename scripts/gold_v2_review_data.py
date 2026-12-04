"""Metadata correction and human-review preparation. No embedding, retrieval or comparison calls."""
from collections import Counter
from copy import deepcopy
import csv
import html
import io
import json
import os
from pathlib import Path
from uuid import uuid4

from embedding_io import atomic_json,fingerprint,read,require,rows,sha
from evaluation_inputs import jsonl_bytes
from gold_v2_audit import audit,load_gold,load_sources,localize
from gold_v2_common import RAW_FILES,VERSION,paths

DEFAULT_AUDIT="reports/gold_v2_migration/audit_pages_corrected"


def atomic_bytes(path,content):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name("."+path.name+"-"+uuid4().hex)
    temporary.write_bytes(content);os.replace(temporary,path)


def require_unreleased(root):
    root=Path(root)
    require(not (paths(root)["release"]/"release_manifest.json").exists(),"Gold V2 is already released; use a new release version")
    require(not (paths(root)["freeze"]/"freeze_manifest.approved.json").exists(),"An approved V2 freeze exists; annotations cannot be edited")


def synchronize_question(root,question):
    """Update full-record copies only. Queries/mapping are synchronized without unrelated rewrites."""
    release=paths(root)["release"];changes=[]
    for path in sorted(release.glob("*.jsonl")):
        old=path.read_bytes();lines=old.splitlines(keepends=True);updated=[]
        for line in lines:
            record=json.loads(line)
            if record.get("id",record.get("question_id"))==question["id"] and "evidence" in record:
                if record!=question:line=jsonl_bytes([question])
            elif path.name=="gold_mapping.jsonl" and record["question_id"]==question["id"]:
                expected={k:question[k] for k in ("question_id","relevant_chunk_ids","candidate_equivalent_chunk_ids","gold_mapping_status")}
                if record!=expected:line=jsonl_bytes([expected])
            elif path.name=="queries.jsonl" and record["question_id"]==question["id"]:
                expected=dict(record,query=question["question"] if record["query_family"]=="primary" else question["query_variants"][0],
                              **{k:question[k] for k in ("language","category","split","origin")})
                if expected!=record:line=jsonl_bytes([expected])
            updated.append(line)
        content=b"".join(updated)
        if content!=old:
            atomic_bytes(path,content);changes.append(path.name)
    return changes


def update_validation_summary(root,data):
    release=paths(root)["release"];old=read(release/"validation_summary.json")
    stats=data["statistics"];summary=dict(old)
    for key in ("questions","queries","language","origin","split","unique_docs","split_origin"):
        summary[key]=stats[key]
    summary.update(unique_question_ids=len({q["id"] for q in data["gold"]}),
                   unique_question_texts=stats["unique_question_texts"],unique_query_texts=stats["unique_query_texts"],
                   review_queue_count=stats["review_queue"],candidate_duplicate_questions=stats["candidate_questions"],
                   multi_chunk_questions=stats["multiple_source_chunk_questions"],
                   unique_gold_chunk_ids=len({c for q in data["gold"] for c in q["relevant_chunk_ids"]}),
                   gold_ids_exist=True,
                   exact_normalized_questions=sum(all(e["quote"] in data["children"][e["chunk_id"]]["text"] for e in q["evidence"]) for q in data["gold"]),
                   all_pages_overlap=sum(all(set(e["pages"])&set(range(data["children"][e["chunk_id"]]["page_start"]+1,
                       data["children"][e["chunk_id"]]["page_end"]+2)) for e in q["evidence"]) for q in data["gold"]))
    summary["split_language"]={split:dict(Counter(q["language"] for q in data["gold"] if q["split"]==split)) for split in ("dev","test")}
    for category,entry in summary.get("categories",{}).items():
        entry["gold_v2"]=sum(q["category"]==category for q in data["gold"])
        entry["question_percent"]=100*entry["gold_v2"]/len(data["gold"])
        for split in ("dev","test"):entry[split]=sum(q["category"]==category and q["split"]==split for q in data["gold"])
    errors=[*data["issues"],*[p for row in data["review_rows"] for p in row["problems"] if p["severity"]=="error"]]
    summary["canonical_source_alignment"]=dict(evidence_records=sum(len(q["evidence"]) for q in data["gold"]),
              verified=len(data["locations"]),technical_error_count=len(errors),
              page_numbering="evidence pages: 1-based; canonical page_idx: 0-based",
              independent_human_review_complete=False)
    summary["input_files_sha256"]={name:sha(release/name) for name in RAW_FILES if name!="validation_summary.json"}
    summary["note"]="Technical/source alignment is not expert approval. All questions remain provisional until explicit independent human review."
    if summary!=old:atomic_json(release/"validation_summary.json",summary)
    return summary


def refresh_audit(root,output=None):
    from gold_v2_audit import run
    data=audit(root)
    errors=[*data["issues"],*[{**p,"question_id":r["question_id"]}
              for r in data["review_rows"] for p in r["problems"] if p["severity"]=="error"]]
    require(not errors,"Technical/schema errors remain: "+json.dumps(errors,ensure_ascii=False))
    update_validation_summary(root,data)
    from gold_v2_common import raw_hashes
    data["raw_files_sha256"]=raw_hashes(root);data["source_fingerprint"]=fingerprint(data["raw_files_sha256"])
    output=Path(output or Path(root)/"reports/gold_v2_migration/review_audits"/data["source_fingerprint"][:16])
    result=run(root,output)
    data["audit_dir"]=str(output.resolve())
    audit_path=output.resolve()
    atomic_json(Path(root)/"reports/gold_v2_migration/current_audit.json",dict(
        schema_version="gold_v2_current_audit_v1",source_fingerprint=data["source_fingerprint"],
        audit_dir=audit_path.relative_to(Path(root).resolve()).as_posix() if audit_path.is_relative_to(Path(root).resolve()) else str(audit_path),
        verified_evidence=result["verified_evidence"],technical_error_count=result["technical_error_count"],
        gold_approved=False))
    return result,data


def repair_pages(root,output):
    root=Path(root).resolve();require_unreleased(root)
    data=load_gold(root);question=next(q for q in data["original"] if q["id"]=="GOLD-V2-09-004")
    documents,children,_=load_sources(root,[question])
    evidence=question["evidence"][0];before=deepcopy(question)
    # A broad source range is used for diagnosis only; actual touched pages come from canonical spans.
    probe=dict(evidence,pages=list(range(evidence["page_start"],evidence["page_end"]+1)))
    location=localize(documents[evidence["doc_id"]],children[evidence["chunk_id"]],probe)
    require(location["status"]=="verified" and location["page_indices"]==[2,3] and
            location["source_spans"]==[dict(char_start=562,char_end=909)],
            "The authorized page correction was not confirmed by canonical source")
    corrected=deepcopy(question)
    corrected["evidence"][0].update(pages=[3,4],page_start=3,page_end=4)
    changed=synchronize_question(root,corrected)
    require(all(question[k]==corrected[k] for k in ("question","answer","query_variants")),"Content must not change")
    result=dict(question_id=question["id"],before=before["evidence"][0],after=corrected["evidence"][0],
                canonical_source_spans=location["source_spans"],canonical_page_idx=location["page_indices"],
                changed_jsonl_files=changed,question_answer_variant_unchanged=True,human_approval_performed=False)
    atomic_json(output,result)
    return result


def review_order(data):
    return sorted(data["review_rows"],key=lambda row:(not row["priority"],row["question_id"]))


def table_artifacts(folder,data):
    folder=Path(folder);gold={q["id"]:q for q in data["gold"]};records=[]
    for position,row in enumerate(review_order(data),1):
        q=gold[row["question_id"]]
        records.append(dict(order=position,priority=row["priority"],question_id=q["id"],split=q["split"],language=q["language"],
            category=q["category"],question=q["question"],answer=q["answer"],variant=q["query_variants"][0],
            evidence_quote="\n\n".join(e["quote"] for e in q["evidence"]),
            source_document="\n".join(f'{e["doc_id"]}\n{e["source_path"]}' for e in q["evidence"]),
            document_pages="\n".join(str(e["pages"]) for e in q["evidence"]),
            relevant_chunk_ids="\n".join(q["relevant_chunk_ids"]),
            candidate_equivalent_chunk_ids="\n".join(q["candidate_equivalent_chunk_ids"]),
            issues="\n".join(f'{p["code"]}: {p["detail"]}' for p in row["problems"])))
    fields=list(records[0]);buffer=io.StringIO(newline="")
    writer=csv.DictWriter(buffer,fieldnames=fields);writer.writeheader();writer.writerows(records)
    (folder/"review_table.csv").write_text("\ufeff"+buffer.getvalue(),encoding="utf-8",newline="")
    headers=dict(order="STT",priority="Ưu tiên",question_id="Question ID",split="Split",language="Ngôn ngữ",
        category="Nhóm",question="Câu hỏi",answer="Đáp án",variant="Variant",evidence_quote="Evidence quote",
        source_document="Tài liệu nguồn",document_pages="Trang PDF",relevant_chunk_ids="Relevant IDs",
        candidate_equivalent_chunk_ids="Candidate IDs",issues="Vấn đề cần quyết định")
    content=["<!doctype html><html lang='vi'><meta charset='utf-8'><title>Rà soát Gold V2</title>",
        "<style>body{font:15px system-ui;margin:24px;color:#182a3a}table{border-collapse:collapse}td,th{border:1px solid #ccd5df;padding:12px;min-width:160px;vertical-align:top;white-space:pre-wrap}th{background:#eaf0f6;position:sticky;top:0}tr.priority{background:#fff8e4}h1{font-size:24px}</style>",
        "<h1>Gold V2 — bảng rà soát đầy đủ, chưa phê duyệt</h1><p>24 câu trong Review Queue được xếp trước. Mở công cụ Local để lưu quyết định; bảng này chỉ để đọc.</p><table><thead><tr>"]
    content.extend("<th>"+html.escape(headers[k])+"</th>" for k in fields);content.append("</tr></thead><tbody>")
    for row in records:
        content.append("<tr"+(" class='priority'" if row["priority"] else "")+">")
        content.extend("<td>"+html.escape(str(row[k]))+"</td>" for k in fields);content.append("</tr>")
    content.append("</tbody></table></html>")
    (folder/"review_table.html").write_text("\n".join(content),encoding="utf-8")
    return records


def prepare_session(root,session,audit_dir=None):
    root=Path(root).resolve();session=Path(session).resolve()
    allowed=root/"artifacts/gold_v2_review"
    require(session!=root and not root.is_relative_to(session),"Dedicated human review folder required")
    if session.is_relative_to(root):require(session==allowed or session.is_relative_to(allowed),"Review output must stay in artifacts/gold_v2_review")
    require_unreleased(root)
    summary,data=refresh_audit(root,audit_dir)
    if session.exists():
        manifest=read(session/"session_manifest.json")
        require(manifest["source_fingerprint"]==data["source_fingerprint"],"Review session is stale; preserve it and use a new session folder")
        return dict(status="reused",session=str(session),question_count=len(data["gold"]))
    session.mkdir(parents=True)
    templates=[]
    for row in review_order(data):
        templates.append(dict(question_id=row["question_id"],question_fingerprint=row["question_fingerprint"],decision="pending",
           approved_by=None,approved_at_utc=None,question_answer_variant_checked=False,evidence_pages_source_checked=False,
           evidence_policy=None,additional_source_label_decisions={c:None for c in row["additional_source_labels"]},
           candidate_decisions={c:None for c in row["candidate_equivalent_chunk_ids"]},notes=""))
    atomic_bytes(session/"human_reviews.jsonl",jsonl_bytes(templates))
    atomic_json(session/"human_approval.json",dict(schema_version="gold_v2_approval_v1",status="awaiting_human_approval",
        source_fingerprint=data["source_fingerprint"],approved_by=None,approved_at_utc=None,review_records_sha256=None))
    atomic_json(session/"session_manifest.json",dict(schema_version="gold_v2_review_session_v1",
        source_fingerprint=data["source_fingerprint"],question_count=len(templates),priority_count=sum(r["priority"] for r in data["review_rows"]),
        audit_dir=data["audit_dir"],gold_version=VERSION))
    table_artifacts(session,data)
    return dict(status="prepared",session=str(session),question_count=len(templates),all_reviews_pending=True)
