"""Explicit research-lead bulk acceptance, never represented as independent review."""
from embedding_io import fingerprint,require

MODE="research_lead_bulk_acceptance"
SCHEMA="gold_v2_bulk_approval_v1"


def validate_bulk(data,reviews,approval):
    from gold_v2_common import utc_approval
    require(approval.get("schema_version")==SCHEMA and approval.get("status")=="approved", "Invalid bulk approval schema/status")
    utc_approval(approval)
    require(approval.get("approval_mode")==MODE and approval.get("independent_review_performed") is False,
            "Bulk acceptance must not claim independent review")
    require(approval.get("approved_role")=="research_lead" and approval.get("authorization",{}).get("explicit_bulk_acceptance") is True,
            "Explicit research lead authorization required")
    auth=approval["authorization"]
    require(isinstance(auth.get("statement"),str) and auth["statement"].strip() and auth.get("source")=="user_message" and
            approval.get("authorization_sha256")==fingerprint(auth),"Authorization record missing or altered")
    require(approval["source_fingerprint"]==data["source_fingerprint"],"Bulk acceptance binds different source inputs")
    require(not data["issues"] and not [p for q in data["review_rows"] for p in q["problems"] if p["severity"]=="error"], "Source alignment errors block bulk release")
    indexed={r["question_id"]:r for r in reviews}
    require(len(indexed)==len(reviews)==len(data["gold"]) and set(indexed)=={q["id"] for q in data["gold"]},"Bulk records must cover every question once")
    for q in data["review_rows"]:
        r=indexed[q["question_id"]];utc_approval(r)
        require(r.get("decision")=="accepted_by_research_lead" and r.get("approval_mode")==MODE and
                r.get("question_fingerprint")==q["question_fingerprint"],"Missing/stale bulk acceptance record")
        require(r.get("independent_review_performed") is False and r.get("question_answer_variant_checked") is False and
                r.get("evidence_pages_source_checked") is False,"Bulk records must not fabricate individual review")
        require(r["approved_by"]==approval["approved_by"] and r["approved_at_utc"]==approval["approved_at_utc"] and
                r.get("authorization_sha256")==approval["authorization_sha256"],"Bulk authority binding differs")
        require(r.get("evidence_policy")=="source_character_union" and r.get("technical_source_alignment_verified") is True,
                "Verified source evidence and unchanged metric contract required")
        require(r.get("candidate_decisions")=={c:"exclude_unverified_candidate" for c in q["candidate_equivalent_chunk_ids"]},"All unverified candidates must be excluded")
        require(r.get("additional_source_label_decisions")=={c:"exclude_without_explicit_evidence" for c in q["additional_source_labels"]},"Unsupported supplementary labels must be excluded")
        require(isinstance(r.get("notes"),str) and r["notes"].strip(),"Bulk policy rationale required")
    return indexed


def acceptance_records(data,actor,statement):
    from datetime import datetime,timezone
    require(isinstance(actor,str) and actor.strip() and isinstance(statement,str) and statement.strip(),"Lead identity and authorization statement required")
    timestamp=datetime.now(timezone.utc).isoformat()
    auth=dict(source="user_message",explicit_bulk_acceptance=True,statement=statement)
    approval=dict(schema_version=SCHEMA,status="approved",approval_mode=MODE,approved_role="research_lead",
        approved_by=actor,approved_at_utc=timestamp,independent_review_performed=False,authorization=auth,
        authorization_sha256=fingerprint(auth),source_fingerprint=data["source_fingerprint"])
    reviews=[]
    for q in data["review_rows"]:
        reviews.append(dict(question_id=q["question_id"],question_fingerprint=q["question_fingerprint"],
            decision="accepted_by_research_lead",approval_mode=MODE,approved_by=actor,approved_at_utc=timestamp,
            authorization_sha256=approval["authorization_sha256"],independent_review_performed=False,
            question_answer_variant_checked=False,evidence_pages_source_checked=False,
            technical_source_alignment_verified=True,evidence_policy="source_character_union",
            candidate_decisions={c:"exclude_unverified_candidate" for c in q["candidate_equivalent_chunk_ids"]},
            additional_source_label_decisions={c:"exclude_without_explicit_evidence" for c in q["additional_source_labels"]},
            notes="Research lead explicitly accepts current content in bulk without individual independent review. Only verified explicit source quotes define scored evidence. Unverified candidates and supplementary labels without explicit quotes are excluded as scoring labels; original IDs remain provenance."))
    validate_bulk(data,reviews,approval)
    return reviews,approval


def record_acceptance(root,actor,statement,output):
    from pathlib import Path
    from gold_v2_audit import audit
    from gold_v2_common import paths
    from embedding_io import atomic_json,sha,rows
    from evaluation_inputs import jsonl_bytes
    root=Path(root).resolve();output=Path(output).resolve()
    require(not (paths(root)["release"]/"release_manifest.json").exists(),"Gold already released")
    require(output==root/"artifacts/gold_v2_review" or output.is_relative_to(root/"artifacts/gold_v2_review"),"Dedicated V2 review output required")
    review_path=output/"human_reviews.jsonl"
    if review_path.exists():
        require(all(r["decision"]=="pending" for r in rows(review_path)),"Existing human decisions must be preserved")
    data=audit(root);reviews,approval=acceptance_records(data,actor,statement)
    output.mkdir(parents=True,exist_ok=True)
    review_path.write_bytes(jsonl_bytes(reviews));approval["review_records_sha256"]=sha(review_path)
    atomic_json(output/"human_approval.json",approval)
    return approval


if __name__=="__main__":
    import argparse,json
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--actor",required=True)
    parser.add_argument("--authorization-file",required=True,type=Path)
    args=parser.parse_args()
    result=record_acceptance(args.root,args.actor,args.authorization_file.read_text(encoding="utf8"),args.root/"artifacts/gold_v2_review")
    print(json.dumps(dict(status=result["status"],approval_mode=result["approval_mode"],independent_review_performed=False)))
