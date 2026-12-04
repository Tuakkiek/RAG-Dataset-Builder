"""Version isolation for Gold V2. Frozen V1 source files are never edited."""
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
import shutil
import tempfile

from embedding_io import atomic_json,fingerprint,read,require,safe_path,sha,verify_files
from evaluation_protocol import code_hashes

VERSION="gold_eval_v2.0"
RAW_FILES=("gold_evaluation_v2.jsonl","gold_mapping.jsonl","queries.jsonl","split_manifest.json",
           "distribution.csv","validation_summary.json","review_queue.jsonl","README.md")
V2_SCRIPTS=("gold_v2_common.py","gold_v2_audit.py","release_gold_v2.py","map_gold_v2.py",
            "prepare_query_embeddings_v2.py","embed_queries_v2.py","gold_v2_inputs.py",
            "prepare_evaluation_freeze_v2.py","evaluate_retrieval_v2.py","compare_experiments_v2.py","evaluate_gold_release.py","gold_v2_acceptance.py")
SUBGROUP_PLAN=dict(schema_version="gold_v2_subgroups_v1",formal_population="all Test primary Question IDs",
    supplemental=["new_v2","V1_origin","language","category","primary_variant_pairs"],
    new_test_questions=83,legacy_origin_test_questions=37,subgroup_inference="descriptive only; no additional significance claims",
    benchmark_caveat="V2 Test includes V1-origin questions and is not an independent V1 holdout.",
    cross_version_caveat="V1/V2 score changes are benchmark-composition changes, not algorithm improvements.")


def paths(root):
    root=Path(root).resolve()
    return dict(release=root/"data/evaluation/releases"/VERSION,
        audit=root/"reports/gold_v2_migration/audit_final",mappings=root/"data/evaluation/mappings_v2",
        queries=root/"data/embeddings/queries_v2",freeze=root/"artifacts/evaluation_freeze_v2",
        package=root/"artifacts/kaggle/gold_eval_v2_queries",run=root/"artifacts/embedding_runs/queries_v2",
        dev=root/"reports/retrieval_evaluation_v2/dev",test=root/"reports/retrieval_evaluation_v2/test",
        comparison=root/"reports/comparison_v2")


def checked_output(root,output,kind):
    root=Path(root).resolve();output=Path(output).resolve()
    require(output!=root and not root.is_relative_to(output),"A dedicated V2 output is required")
    if output.is_relative_to(root):
        allowed=[paths(root)[kind]]
        if kind=="audit":allowed=[root/"reports/gold_v2_migration"]
        require(any(output==p or output.is_relative_to(p) for p in allowed),"Output must stay in the dedicated V2 namespace")
    return output


def utc_approval(record):
    require(isinstance(record,dict) and isinstance(record.get("approved_by"),str) and record["approved_by"].strip(),
            "A named human approval is required")
    timestamp=datetime.fromisoformat(record["approved_at_utc"].replace("Z","+00:00"))
    require(timestamp.tzinfo is not None and timestamp.utcoffset().total_seconds()==0 and timestamp<=datetime.now(timezone.utc),
            "Human approval timestamp must be UTC and not in the future")


def raw_hashes(root):
    release=paths(root)["release"]
    return {name:sha(release/name) for name in RAW_FILES}


def migration_hashes():
    directory=Path(__file__).parent
    result={"scripts/"+name:sha(directory/name) for name in V2_SCRIPTS}
    result["notebooks/embed_queries_v2.ipynb"]=sha(directory.parent/"notebooks/embed_queries_v2.ipynb")
    return result


def approved_release(root):
    release=paths(root)["release"]
    manifest=read(release/"release_manifest.json")
    require(manifest["schema_version"]=="gold_release_v2" and manifest["version"]==VERSION and
            manifest["status"]=="approved","Gold V2 must be approved independently before official processing")
    require(manifest["raw_files_sha256"]==raw_hashes(root),"Raw Gold V2 changed since approval")
    verify_files(release,manifest["files_sha256"])
    checksums=read(release/"checksums.json")
    require(checksums=={**manifest["files_sha256"],"release_manifest.json":sha(release/"release_manifest.json")},
            "Gold V2 release checksum catalog differs")
    approval=read(release/"adapter/human_approval.json");utc_approval(approval)
    require(approval["status"]=="approved" and approval["source_fingerprint"]==fingerprint(manifest["raw_files_sha256"]) and
            approval["review_records_sha256"]==sha(release/"adapter/human_reviews.jsonl"),"Gold approval binding differs")
    from embedding_io import rows
    gold={q["id"]:q for q in rows(release/"adapter/gold_questions.jsonl")}
    reviews=list(rows(release/"adapter/human_reviews.jsonl"))
    require(len(reviews)==len(gold) and {r["question_id"] for r in reviews}==set(gold),"Independent reviews are incomplete")
    if approval.get("schema_version")=="gold_v2_bulk_approval_v1":
        from gold_v2_audit import audit
        from gold_v2_acceptance import validate_bulk,MODE
        require(manifest.get("approval_mode")==MODE and manifest.get("independent_review_performed") is False,
                "Release must disclose bulk acceptance")
        validate_bulk(audit(root),reviews,approval)
        return manifest
    require(approval.get("schema_version")=="gold_v2_approval_v1","Unsupported Gold approval schema")
    for review in reviews:
        utc_approval(review)
        require(review["decision"]=="approved" and review["question_fingerprint"]==fingerprint(gold[review["question_id"]]) and
                review["question_answer_variant_checked"] is True and review["evidence_pages_source_checked"] is True and
                review["evidence_policy"]=="source_character_union","Independent question review is incomplete/stale")
        require(all(v=="exclude_from_gold" for v in review["candidate_decisions"].values()) and
                all(v=="provenance_only_not_required" for v in review["additional_source_label_decisions"].values()),
                "Unresolved alternative/supplementary Evidence policy")
    return manifest


@contextmanager
def staging(output):
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    require(not output.exists(),"Output already exists; verify/reuse it or choose a new V2 output")
    with tempfile.TemporaryDirectory(prefix=".gold-v2-",dir=output.parent) as temporary:
        stage=Path(temporary)/"artifact";stage.mkdir()
        yield stage
        require(not output.exists(),"Another process published this output")
        stage.rename(output)


def ensure_v1_code_unchanged(root):
    """Validate the current frozen V1 code when a real approved V1 release is present."""
    freeze_path=Path(root)/"artifacts/evaluation_freeze/freeze_manifest.approved.json"
    if freeze_path.exists():
        from evaluation_protocol import approved_manifest
        freeze=approved_manifest(freeze_path)
        require(freeze["payload"]["code_sha256"]==code_hashes(),"Frozen V1 implementation differs")
        return sha(freeze_path)
    # Disposable fixtures need not run the real V1 research experiment first.
    config=read(Path(root)/"configs/chunking_experiments.json")
    require(config["embedding"]["model"]=="fixture_encoder","A valid existing V1 freeze is required")
    return None
