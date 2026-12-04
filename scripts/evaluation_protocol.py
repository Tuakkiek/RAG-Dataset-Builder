"""Freeze specification and read-only human approval verification."""
from datetime import datetime,timezone
from pathlib import Path

from embedding_io import fingerprint,read,require,sha
from retrieval_metrics import METRIC_VERSION,METRIC_NAMES
from comparison_statistics import ANALYSIS_PLAN

PROTOCOL=dict(schema_version="retrieval_protocol_v1",metric_version=METRIC_VERSION,metrics=list(METRIC_NAMES),
              cutoffs=dict(hit=5,recall=5,mrr=10,ndcg=10,evidence_coverage=5),
              relevance="binary; all source-verified intersecting Chunk IDs",
              coverage="labeled_source_character_union_v1; document-separated character union",
              averaging="macro per query; primary and variants reported separately",
              ndcg="binary DCG/log2(rank+1); IDCG uses min(10,unique relevant IDs)",
              ranking="FAISS IndexFlatIP all scores; descending float32 score then ascending embedding row ID",
              search_k=10,faiss_threads=1,faiss_version="1.16.0",
              tuning="Dev only; Test requires an explicitly approved unchanged freeze")
PROTOCOL["analysis_plan"]=ANALYSIS_PLAN
CODE_FILES=("retrieval_metrics.py","evaluation_protocol.py","evaluation_inputs.py","retrieval_evaluation.py",
            "evaluate_retrieval.py","prepare_evaluation_freeze.py","package_all_experiments.py",
            "embedding_io.py","vector_indexing.py","build_all_indexes.py",
            "comparison_statistics.py","comparison_inputs.py","comparison_report.py","compare_experiments.py")
FREEZE_SCHEMA="evaluation_freeze_v1"


def code_hashes(directory=None):
    directory=Path(directory or Path(__file__).parent)
    result={"scripts/"+name:sha(directory/name) for name in CODE_FILES}
    for asset in ("requirements-evaluation.txt","notebooks/evaluate_retrieval.ipynb"):
        result[asset]=sha(directory.parent/asset)
    return result


def payload(bundle):
    return dict(protocol=PROTOCOL,bundle=bundle,code_sha256=code_hashes())


def approved_manifest(path,expected_payload=None):
    freeze=read(path)
    require(freeze["schema_version"]==FREEZE_SCHEMA and freeze["status"]=="approved",
            "Test Evaluation requires a freeze approved manually by the research lead")
    require(freeze["payload_sha256"]==fingerprint(freeze["payload"]),"Freeze payload checksum differs")
    approval=freeze.get("approval")
    require(isinstance(approval,dict) and isinstance(approval.get("approved_by"),str) and approval["approved_by"].strip(),
            "Human approver name is required")
    require(approval.get("payload_sha256")==freeze["payload_sha256"],"Approval does not bind this payload")
    timestamp=datetime.fromisoformat(approval["approved_at_utc"].replace("Z","+00:00"))
    require(timestamp.tzinfo is not None and timestamp.utcoffset().total_seconds()==0,
            "Approval timestamp must be UTC")
    require(timestamp<=datetime.now(timezone.utc),"Approval timestamp is in the future")
    require(freeze["payload"]["protocol"]==PROTOCOL and freeze["payload"]["code_sha256"]==code_hashes(),
            "Evaluation protocol/code changed since freeze")
    if expected_payload is not None:
        require(freeze["payload"]==expected_payload,"Evaluation inputs changed since freeze")
    return freeze
