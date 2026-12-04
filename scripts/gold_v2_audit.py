"""Audit all provisional V2 questions without approving or rewriting any annotation."""
import argparse
from collections import Counter
import csv
from pathlib import Path
import re

from embedding_io import atomic_json,fingerprint,read,require,rows,safe_path,sha
from evaluation_inputs import jsonl_bytes
from gold_v2_common import RAW_FILES,VERSION,checked_output,paths,raw_hashes,staging


def normalize_ids(question,query):
    require(question["id"]==question["question_id"] and re.fullmatch(r"GOLD-V2-\d{2}-\d{3}",question["id"]),
            "Invalid V2 Question ID")
    require(query["question_id"]==question["id"] and query["query_family"] in ("primary","variants"),
            "Invalid query family/parent")
    if query["query_family"]=="primary":
        require(query["query_id"]==question["id"]+"-P","Invalid primary Query ID")
        return dict(question_id=question["id"])
    require(query["query_id"]==question["id"]+"-V1","Expected exactly one V2 variant")
    return dict(variant_id=query["query_id"],original_question_id=question["id"])


def page_indices(evidence):
    pages=evidence["pages"]
    require(pages and all(type(p) is int and p>=1 for p in pages) and pages==sorted(set(pages)),
            "V2 evidence pages must be unique ascending 1-based integers")
    require(type(evidence["page_start"]) is int and type(evidence["page_end"]) is int and
            1<=evidence["page_start"]<=min(pages)<=max(pages)<=evidence["page_end"],
            "Evidence pages escape their declared 1-based range")
    return [p-1 for p in pages]


def load_gold(root):
    root=Path(root).resolve();release=paths(root)["release"]
    original=list(rows(release/"gold_evaluation_v2.jsonl"));queries=list(rows(release/"queries.jsonl"))
    mappings=list(rows(release/"gold_mapping.jsonl"));review=list(rows(release/"review_queue.jsonl"))
    split=read(release/"split_manifest.json");declared=read(release/"validation_summary.json")
    hashes=raw_hashes(root)
    issues=[]
    def issue(qid,code,detail,level="error"):
        issues.append(dict(question_id=qid,code=code,detail=detail,severity=level))
    ids=[q["id"] for q in original];query_ids=[q["query_id"] for q in queries]
    require(len(ids)==len(set(ids)) and len(query_ids)==len(set(query_ids)),"Duplicate Question/Query ID")
    require(set(split["dev_ids"]).isdisjoint(split["test_ids"]) and set(split["dev_ids"]+split["test_ids"])==set(ids),
            "V2 Dev/Test isolation differs")
    require(split["split_seed"]==20261203,"V2 split seed differs")
    indexed={q["id"]:q for q in original};mapped={r["question_id"]:r for r in mappings}
    require(len(mapped)==len(mappings) and set(mapped)==set(ids),"Source label mapping Question IDs differ")
    require(len({r["id"] for r in review})==len(review) and all(r==indexed.get(r["id"]) for r in review),
            "Review Queue is not an exact subset of Gold")
    expected_split={q:"dev" for q in split["dev_ids"]}|{q:"test" for q in split["test_ids"]}
    legacy_file=root/"data/evaluation/releases/gold_eval_v1.0/data/evaluation/processed/gold_eval_150.jsonl"
    legacy={r["id"]:r for r in rows(legacy_file)}
    require(set(ids).isdisjoint(legacy),"V1 Question IDs cannot be reused in V2")
    legacy_ids=[q["legacy_id"] for q in original if q["legacy_id"] is not None]
    require(len(legacy_ids)==len(set(legacy_ids)),"A Legacy ID cannot identify multiple V2 questions")
    normalized=[];query_groups={}
    for q in original:
        qid=q["id"]
        try:
            require(qid==q["question_id"] and re.fullmatch(r"GOLD-V2-\d{2}-\d{3}",qid),"Invalid V2 Question ID")
            require(q["split"]==expected_split[qid] and q["language"] in ("vi","en"),"Question split/language differs")
            require(q["page_numbering"]=="1-based" and type(q["page"]) is int and q["page"]>=1,"Question page numbering differs")
            require(isinstance(q["query_variants"],list) and len(q["query_variants"])==1 and q["question"] and
                    q["query_variants"][0] and q["answer"],"Missing question/variant/answer")
            require(isinstance(q["evidence"],list) and q["evidence"],"Expected nonempty evidence list")
            require(q["category"]==qid.split("-")[2] and q["category_name"].startswith(q["category"]+"_"),"Category differs")
            require(q["origin"] in ("new_v2","reused_v1","revised_v1"),"Unknown origin")
            if q["origin"]=="new_v2":
                require(q["legacy_id"] is None,"New V2 question has a Legacy ID")
            else:
                old=legacy[q["legacy_id"]]
                if q["origin"]=="reused_v1":
                    require(q["question"]==old["question"] and q["answer"]==old["answer"],"Reused V1 content differs")
            require(q["gold_mapping_status"]=="provisional_source_labels" and q["annotation_status"]=="needs_independent_review",
                    "Unexpected raw annotation state; approval must be a separate human record")
            require(mapped[qid]=={k:q[k] for k in ("question_id","relevant_chunk_ids","candidate_equivalent_chunk_ids","gold_mapping_status")},
                    "Gold/source-label mapping differs")
            require(len(set(q["relevant_chunk_ids"]))==len(q["relevant_chunk_ids"]) and q["chunk_id"] in q["relevant_chunk_ids"],
                    "Invalid source Chunk labels")
            require(len(set(q["candidate_equivalent_chunk_ids"]))==len(q["candidate_equivalent_chunk_ids"]) and
                    not set(q["candidate_equivalent_chunk_ids"])&set(q["relevant_chunk_ids"]),"Duplicate/overlapping candidate labels")
            group=[r for r in queries if r["question_id"]==qid]
            require(len(group)==2 and {r["query_family"] for r in group}=={"primary","variants"},"Expected primary and one variant")
            for query in group:
                normalize_ids(q,query)
                require(all(query[k]==q[k] for k in ("split","language","category","origin")),"Query metadata/split inheritance differs")
                require(query["query"]==(q["question"] if query["query_family"]=="primary" else q["query_variants"][0]),
                        "Query text differs from original question/variant")
            query_groups[qid]=group
            for e in q["evidence"]:
                page_indices(e)
                require(isinstance(e["quote"],str) and e["quote"] and e["chunk_id"] in q["relevant_chunk_ids"],
                        "Missing quote or undeclared Evidence Chunk ID")
                require(isinstance(e["source_path"],str) and e["source_path"],"Evidence Source Path is missing")
        except (KeyError,TypeError,ValueError) as exc:issue(qid,"schema_or_query_contract",str(exc))
        normalized.append(dict(q,relevant_doc_ids=list(dict.fromkeys(e["doc_id"] for e in q["evidence"])),
                               relevant_parent_ids=list(dict.fromkeys(e["parent_id"] for e in q["evidence"]))))
    require({r["question_id"] for r in queries}==set(ids),"Query has an unknown parent Question ID")
    stats=dict(questions=len(original),queries=len(queries),language=dict(Counter(q["language"] for q in original)),
               origin=dict(Counter(q["origin"] for q in original)),split=dict(Counter(q["split"] for q in original)),
               category=dict(Counter(q["category"] for q in original)),review_queue=len(review),
               candidate_questions=sum(bool(q["candidate_equivalent_chunk_ids"]) for q in original),
               multiple_source_chunk_questions=sum(len(q["relevant_chunk_ids"])>1 for q in original),
               source_evidence_records=sum(len(q["evidence"]) for q in original),
               unique_question_texts=len({q["question"] for q in original}),
               unique_query_texts=len({q["query"] for q in queries}),
               unique_docs=len({e["doc_id"] for q in original for e in q["evidence"]}),
               split_origin={s:dict(Counter(q["origin"] for q in original if q["split"]==s)) for s in ("dev","test")})
    for key in ("questions","queries","language","origin","split","unique_docs","unique_question_texts","unique_query_texts"):
        if key not in declared:continue
        if stats[key]!=declared[key]:issue(None,"declared_statistics_mismatch",key)
    with (release/"distribution.csv").open(encoding="utf-8-sig",newline="") as stream:distribution=list(csv.DictReader(stream))
    for row in distribution:
        category=row["category"]
        if stats["category"].get(category)!=int(row["gold_v2"]):issue(None,"distribution_mismatch",category)
        for s in ("dev","test"):
            if sum(q["category"]==category and q["split"]==s for q in original)!=int(row[s]):
                issue(None,"distribution_split_mismatch",category+"/"+s)
    production=read(root/"configs/chunking_experiments.json")["source"]["expected_document_count"]==380
    if production:
        expected=dict(questions=150,queries=300,language=dict(vi=75,en=75),origin=dict(new_v2=83,reused_v1=65,revised_v1=2),
                      split=dict(dev=30,test=120),unique_docs=117,review_queue=24,candidate_questions=13,
                      unique_question_texts=150,unique_query_texts=300,
                      multiple_source_chunk_questions=10,category=dict(zip([f"{i:02d}" for i in range(1,10)],[52,61,2,11,3,4,5,2,10])))
        for key,value in expected.items():
            if stats[key]!=value:issue(None,"TASK07_expected_statistics_mismatch",key)
        if stats["split_origin"]["test"]!=dict(new_v2=83,reused_v1=36,revised_v1=1):
            issue(None,"TASK07_test_origin_mismatch","Expected 83 new and 37 V1-origin Test Questions")
    return dict(gold=normalized,original=original,queries=queries,review_ids={r["id"] for r in review},
                issues=issues,statistics=stats,raw_files_sha256=hashes,source_fingerprint=fingerprint(hashes))


def load_sources(root,gold):
    import build_baseline_chunks as baseline
    root=Path(root);needed={e["doc_id"] for q in gold for e in q["evidence"]}
    ids={x for q in gold for x in q["relevant_chunk_ids"]+q["candidate_equivalent_chunk_ids"]}
    children={r["chunk_id"]:r for r in rows(root/"data/chunked/chunks.jsonl") if r["chunk_id"] in ids}
    require(set(children)==ids,"Missing V2 source/candidate Adaptive Child IDs")
    registry={r["doc_id"]:r for r in read(root/"data/chunked/chunk_stats.json")["documents"]}
    documents={}
    for record in rows(root/"data/chunking_baselines/fixed_512/documents.jsonl"):
        if record["doc_id"] not in needed:continue
        source=safe_path(root/"data/mineru",record["source_path"])
        require(sha(source)==record["source_sha256"],"Structured Content checksum differs")
        text,blocks,_=baseline.preprocess(baseline.common.load_structured_content(source))
        require(baseline.document_record(record["doc_id"],record["document_title"],record["source_path"],text,blocks,sha(source))==record,
                "Canonical source document differs from TASK-01")
        record=dict(record,blocks=[{k:b[k] for k in ("page_idx","source_index","type","char_start","char_end","continues_prev")} for b in blocks])
        documents[record["doc_id"]]=record
    require(set(documents)==needed,"Missing canonical source document")
    parent_ids={c["parent_id"] for c in children.values()}
    parents={r["parent_id"]:r for r in rows(root/"data/chunked/parents.jsonl") if r["parent_id"] in parent_ids}
    require(set(parents)==parent_ids,"Missing Parent Chunk")
    for child in children.values():
        require(child["source_path"]==registry[child["doc_id"]]["source_path"] and
                child["chunk_id"] in parents[child["parent_id"]]["child_ids"] and
                parents[child["parent_id"]]["doc_id"]==child["doc_id"],"Source Child/Parent/Document relationship differs")
    return documents,children,parents


def localize(document,child,evidence):
    """V2 pages are declared ranges; derive the actual touched pages, never subtract twice."""
    import map_gold_evidence as legacy
    allowed=page_indices(evidence)
    refs={(r["page_idx"],r["source_index"]) for r in child["source_blocks"]}
    guesses=[];page_conflicts=[]
    for a,b in legacy.occurrences(document["text"],evidence["quote"]):
        touched=[r for r in document["blocks"] if max(a,r["char_start"])<min(b,r["char_end"])]
        actual=sorted({r["page_idx"] for r in touched})
        if actual and not set(actual)<=set(allowed) and {(r["page_idx"],r["source_index"]) for r in touched}<=refs:
            page_conflicts.append(dict(observed_pdf_pages=[p+1 for p in actual],declared_pdf_pages=evidence["pages"],
                                       source_spans=[dict(char_start=a,char_end=b)]))
        if actual and set(actual)<=set(allowed) and {(r["page_idx"],r["source_index"]) for r in touched}<=refs:
            guesses.append(actual)
    if not guesses:
        available=sorted(set(allowed)&{r["page_idx"] for r in child["source_blocks"]})
        guesses=[available]+[available[a:b] for a in range(len(available)) for b in range(a+1,len(available)+1)]
    verified={};last=None
    for pages in guesses:
        if not pages:continue
        candidate=legacy.locate_evidence(document,child,dict(evidence,page_indices=pages,pages=[p+1 for p in pages]))
        last=candidate
        if candidate["status"]=="verified":verified[fingerprint(candidate["source_spans"])]=candidate
        if len(verified)>1:break
    if len(verified)==1:
        result=next(iter(verified.values()))
        result.update(page_indices=sorted({r["page_idx"] for r in result["source_blocks"]}),
                      declared_pdf_pages=evidence["pages"],declared_page_numbering="1-based")
        return result
    if page_conflicts:
        return dict(status="needs_manual_review",reason="evidence_pages_exclude_verified_source_pages",
                    page_conflicts=page_conflicts,source_spans=[],page_indices=[])
    return dict(status="needs_manual_review",reason="ambiguous_source_occurrence" if verified else
                (last or {}).get("reason","no_source_alignment"),source_spans=[],page_indices=[])


def audit(root):
    data=load_gold(root)
    documents,children,parents=load_sources(root,data["gold"])
    rows_out=[];locations=[]
    for q in data["gold"]:
        problems=[r for r in data["issues"] if r["question_id"]==q["id"]]
        quoted={e["chunk_id"] for e in q["evidence"]}
        additional=[c for c in q["relevant_chunk_ids"] if c not in quoted]
        if additional:problems.append(dict(question_id=q["id"],code="additional_source_labels_without_evidence",
                                          severity="annotation_decision",detail=additional))
        if q["candidate_equivalent_chunk_ids"]:
            problems.append(dict(question_id=q["id"],code="candidate_equivalence_not_approved",severity="annotation_decision",
                                 detail=q["candidate_equivalent_chunk_ids"]))
        for i,e in enumerate(q["evidence"]):
            try:
                child=children[e["chunk_id"]]
                require(e["doc_id"]==child["doc_id"] and e["parent_id"]==child["parent_id"] and
                        e["source_path"]==child["source_path"],"Evidence doc/chunk/parent/source mismatch")
                require(q["doc_id"]==children[q["chunk_id"]]["doc_id"] and
                        q["parent_id"]==children[q["chunk_id"]]["parent_id"] and
                        q["source_path"]==children[q["chunk_id"]]["source_path"],"Question source identity differs")
                primary=children[q["chunk_id"]]
                require(primary["page_start"]<=q["page"]-1<=primary["page_end"],"Question page is outside its source Child")
                require(e["quote"] in child["text"],"Quote is not literal in its declared source Child")
                require(set(page_indices(e))&set(range(child["page_start"],child["page_end"]+1)),"Evidence pages do not overlap Child")
                if e["pdf_path"] is not None:require(safe_path(root,e["pdf_path"]).is_file(),"Declared PDF is missing")
                location=localize(documents[e["doc_id"]],child,e)
                if location.get("page_conflicts"):
                    problems.append(dict(question_id=q["id"],code="page_numbering_annotation_conflict",
                                         severity="annotation_decision",detail=location["page_conflicts"]))
                require(location["status"]=="verified",location.get("reason","Unresolved evidence"))
                locations.append(dict(location,question_id=q["id"],evidence_index=i,evidence_id=f'{q["id"]}_E{i:03d}',
                                      doc_id=e["doc_id"],original_evidence=e,evidence_role="unclassified"))
            except (KeyError,TypeError,ValueError) as exc:
                problems.append(dict(question_id=q["id"],code="source_evidence_alignment",severity="error",detail=str(exc)))
        record=dict(question_id=q["id"],question_fingerprint=fingerprint(q),priority=q["id"] in data["review_ids"],
                    split=q["split"],language=q["language"],category=q["category"],origin=q["origin"],legacy_id=q["legacy_id"],
                    question=q["question"],answer=q["answer"],query_variants=q["query_variants"],evidence=q["evidence"],
                    source_evidence_verified=not any(p["severity"]=="error" for p in problems),
                    additional_source_labels=additional,candidate_equivalent_chunk_ids=q["candidate_equivalent_chunk_ids"],
                    annotation_status="needs_independent_review",problems=problems)
        record["candidate_contexts"]=[{k:children[c][k] for k in ("chunk_id","doc_id","parent_id","source_path","page_start","page_end","text")}
                                     for c in q["candidate_equivalent_chunk_ids"]]
        record["additional_source_contexts"]=[{k:children[c][k] for k in ("chunk_id","doc_id","parent_id","source_path","page_start","page_end","text")}
                                             for c in additional]
        rows_out.append(record)
    data.update(review_rows=rows_out,locations=locations,documents=documents,children=children)
    return data


def run(root,output=None):
    root=Path(root).resolve();output=checked_output(root,output or paths(root)["audit"],"audit")
    data=audit(root)
    errors=data["issues"]+[p for r in data["review_rows"] for p in r["problems"] if p["severity"]=="error"]
    report=dict(schema_version="gold_v2_audit_v1",version=VERSION,status="awaiting_independent_review",
                source_fingerprint=data["source_fingerprint"],raw_files_sha256=data["raw_files_sha256"],
                statistics=data["statistics"],technical_errors=errors,technical_error_count=len(errors),
                verified_evidence=len(data["locations"]),questions_requiring_human_review=len(data["review_rows"]),
                priority_questions=sum(r["priority"] for r in data["review_rows"]),
                candidates_added_to_gold=0,gold_approved=False)
    templates=[dict(question_id=r["question_id"],question_fingerprint=r["question_fingerprint"],decision="pending",
                    approved_by=None,approved_at_utc=None,question_answer_variant_checked=False,
                    evidence_pages_source_checked=False,evidence_policy=None,
                    additional_source_label_decisions={c:None for c in r["additional_source_labels"]},
                    candidate_decisions={c:None for c in r["candidate_equivalent_chunk_ids"]},notes="")
               for r in data["review_rows"]]
    if output.exists():
        require(read(output/"audit_summary.json")==report,"Audit inputs/results changed; choose a new audit output")
        return report
    with staging(output) as stage:
        atomic_json(stage/"audit_summary.json",report)
        (stage/"review_150_questions.jsonl").write_bytes(jsonl_bytes(sorted(data["review_rows"],key=lambda r:(not r["priority"],r["question_id"]))))
        (stage/"canonical_source_spans.jsonl").write_bytes(jsonl_bytes(data["locations"]))
        (stage/"human_reviews.template.jsonl").write_bytes(jsonl_bytes(templates))
        atomic_json(stage/"human_approval.template.json",dict(schema_version="gold_v2_approval_v1",status="awaiting_human_approval",
                    source_fingerprint=data["source_fingerprint"],approved_by=None,approved_at_utc=None,review_records_sha256=None))
        atomic_json(stage/"annotation_issues.json",[dict(question_id=r["question_id"],problems=r["problems"]) for r in data["review_rows"] if r["problems"]])
        lines=["# Gold V2 — rà soát độc lập chưa hoàn tất","",f'{len(data["review_rows"])} câu phải được con người duyệt; {report["priority_questions"]} câu ưu tiên.',
               f'Canonical source alignment: {report["verified_evidence"]}; lỗi kỹ thuật: {len(errors)}.',
               "Không thêm candidate vào Gold, không sửa câu/đáp án/split và không coi kiểm tra quote là chuyên gia phê duyệt.","",
               "| Question | Ưu tiên | Alignment | Quyết định nhãn cần xử lý |","|---|---|---|---|"]
        for r in sorted(data["review_rows"],key=lambda r:(not r["priority"],r["question_id"])):
            lines.append(f'| {r["question_id"]} | {r["priority"]} | {r["source_evidence_verified"]} | '+", ".join(p["code"] for p in r["problems"])+" |")
        (stage/"review_report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    import json
    print(json.dumps(run(args.root,args.output),ensure_ascii=True))
