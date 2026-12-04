"""Publish normalized V2 only after a named human has reviewed every question and label decision."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from embedding_io import atomic_json,fingerprint,read,require,rows,sha
from evaluation_inputs import jsonl_bytes
from gold_v2_audit import audit
from gold_v2_common import VERSION,approved_release,paths,utc_approval


def review_decisions(data,reviews,approval):
    if approval.get("schema_version")=="gold_v2_bulk_approval_v1":
        from gold_v2_acceptance import validate_bulk
        return validate_bulk(data,reviews,approval)
    require(approval["schema_version"]=="gold_v2_approval_v1" and approval["status"]=="approved",
            "Gold V2 requires explicit independent human approval")
    utc_approval(approval)
    require(approval["source_fingerprint"]==data["source_fingerprint"],"Approval binds different Gold source inputs")
    indexed={r["question_id"]:r for r in reviews}
    require(len(indexed)==len(reviews) and set(indexed)=={r["id"] for r in data["gold"]},"All V2 questions must be reviewed once")
    errors=[*data["issues"],*[p for r in data["review_rows"] for p in r["problems"] if p["severity"]=="error"]]
    require(not errors,"Technical Gold/source alignment errors must be resolved before release")
    for question in data["review_rows"]:
        row=indexed[question["question_id"]]
        utc_approval(row)
        require(row["decision"]=="approved" and row["question_fingerprint"]==question["question_fingerprint"],
                "Every reviewed question must be approved without stale content")
        require(row["question_answer_variant_checked"] is True and row["evidence_pages_source_checked"] is True,
                "Question/answer/variant/evidence/source/pages need explicit human review")
        require(row["evidence_policy"]=="source_character_union",
                "Alternative evidence groups are not expressible by the unchanged metric contract; resolve annotations first")
        additional=row["additional_source_label_decisions"]
        require(set(additional)==set(question["additional_source_labels"]),"Missing additional source-label decisions")
        require(all(v=="provenance_only_not_required" for v in additional.values()),
                "Required supplementary chunks need explicit Evidence quotes in revised raw Gold; do not infer evidence")
        candidates=row["candidate_decisions"]
        require(set(candidates)==set(question["candidate_equivalent_chunk_ids"]),"Missing candidate equivalence decisions")
        require(all(v=="exclude_from_gold" for v in candidates.values()),
                "Equivalent alternatives require a reviewed metric contract/new annotation release; never auto-add candidates")
        if additional or candidates:require(isinstance(row["notes"],str) and row["notes"].strip(),"Annotation decisions require human rationale")
    return indexed


def run(root,approval_path,reviews_path):
    root=Path(root).resolve();release=paths(root)["release"]
    if (release/"release_manifest.json").exists():
        return approved_release(root)
    approval=read(approval_path);reviews=list(rows(reviews_path))
    require(approval["review_records_sha256"]==sha(reviews_path),"Human review file checksum differs from approval")
    data=audit(root)
    review_decisions(data,reviews,approval)
    require(not (release/"adapter").exists() and not (release/"checksums.json").exists(),
            "Incomplete prior release is preserved; inspect it before publishing")
    with tempfile.TemporaryDirectory(prefix=".gold-v2-release-",dir=release.parent) as temporary:
        stage=Path(temporary);adapter=stage/"adapter";adapter.mkdir()
        gold=data["gold"];queries=data["queries"]
        if approval.get("approval_mode")=="research_lead_bulk_acceptance":
            decisions=[]
            for q in gold:
                evidence_ids=list(dict.fromkeys(e["chunk_id"] for e in q["evidence"]))
                decisions.append(dict(question_id=q["id"],evidence_backed_source_chunk_ids=evidence_ids,
                    excluded_unverified_candidate_ids=q["candidate_equivalent_chunk_ids"],
                    excluded_source_labels_without_quote=[c for c in q["relevant_chunk_ids"] if c not in evidence_ids],
                    scored_labels_policy="derived only from verified canonical evidence intersections for CH01-CH05",
                    original_ids_retained_as_provenance=True))
            atomic_json(adapter/"label_decisions.json",decisions)
        variants=[]
        for query in queries:
            if query["query_family"]=="variants":
                parent=next(q for q in gold if q["id"]==query["question_id"])
                variants.append(dict(id=query["query_id"],question_id=parent["id"],question=query["query"],
                                     language=query["language"],category=query["category"],origin=query["origin"],split=query["split"]))
        (adapter/"gold_questions.jsonl").write_bytes(jsonl_bytes(gold))
        (adapter/"canonical_source_spans.jsonl").write_bytes(jsonl_bytes(data["locations"]))
        for split in ("dev","test"):
            (adapter/(split+".jsonl")).write_bytes(jsonl_bytes([q for q in gold if q["split"]==split]))
            (adapter/(split+"_variants.jsonl")).write_bytes(jsonl_bytes([q for q in variants if q["split"]==split]))
        (adapter/"human_reviews.jsonl").write_bytes(Path(reviews_path).read_bytes())
        atomic_json(adapter/"human_approval.json",approval)
        atomic_json(adapter/"id_normalization.json",[
            dict(raw_query_id=q["query_id"],question_id=q["question_id"],query_family=q["query_family"],
                 embedding_id=q["question_id"] if q["query_family"]=="primary" else q["query_id"]) for q in queries])
        files={**data["raw_files_sha256"],**{p.relative_to(stage).as_posix():sha(p) for p in sorted(adapter.iterdir())}}
        manifest=dict(schema_version="gold_release_v2",version=VERSION,status="approved",
                      raw_files_sha256=data["raw_files_sha256"],source_fingerprint=data["source_fingerprint"],
                      approval_mode=approval.get("approval_mode","independent_review"),
                      independent_review_performed=approval.get("independent_review_performed",True),
                      statistics=data["statistics"],evidence_contract="labeled_source_character_union_v1",
                      candidates_added_to_gold=0,files_sha256=files)
        atomic_json(stage/"release_manifest.json",manifest)
        atomic_json(stage/"checksums.json",{**files,"release_manifest.json":sha(stage/"release_manifest.json")})
        # Publish only new files. Original eight provisional inputs remain byte-identical.
        adapter.rename(release/"adapter")
        shutil.copyfile(stage/"release_manifest.json",release/"release_manifest.json")
        shutil.copyfile(stage/"checksums.json",release/"checksums.json")
    return approved_release(root)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--approval",required=True,type=Path)
    parser.add_argument("--reviews",required=True,type=Path)
    args=parser.parse_args()
    result=run(args.root,args.approval,args.reviews)
    print(json.dumps(dict(status=result["status"],version=result["version"]),ensure_ascii=True))
