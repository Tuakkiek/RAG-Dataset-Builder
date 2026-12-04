"""Validate Local TASK-05 results by IDs/config/freeze and recompute every metric from Gold."""
import math
from pathlib import Path

from embedding_io import fingerprint,read,require,rows,safe_path,sha,verify_files
from evaluation_inputs import load_labels
from evaluation_protocol import PROTOCOL,code_hashes
from comparison_statistics import ANALYSIS_PLAN
from retrieval_evaluation import summarize
from retrieval_metrics import METRIC_NAMES,query_metrics


def equivalent(actual,expected):
    if isinstance(expected,dict):
        return isinstance(actual,dict) and set(actual)==set(expected) and all(equivalent(actual[k],v) for k,v in expected.items())
    if isinstance(expected,list):
        return isinstance(actual,list) and len(actual)==len(expected) and all(equivalent(a,b) for a,b in zip(actual,expected,strict=True))
    if isinstance(expected,(float,int)) and not isinstance(expected,bool):
        return type(actual) in (int,float) and math.isfinite(actual) and abs(actual-expected)<=ANALYSIS_PLAN["metric_validation_atol"]
    return actual==expected


def validate_ranking(ranking,ids):
    require(isinstance(ranking,list) and len(ranking)==min(10,len(ids)),"Incomplete top-10 ranking")
    seen=set();order=[]
    for rank,row in enumerate(ranking,1):
        position=row["row_index"]
        require(type(position) is int and 0<=position<len(ids) and row["chunk_id"]==ids[position],
                "Ranking Chunk ID/row index differs")
        require(type(row["rank"]) is int and row["rank"]==rank and position not in seen,"Duplicate/invalid ranking position")
        require(type(row["score"]) in (int,float) and math.isfinite(row["score"]),"Non-finite ranking score")
        require(abs(row["score"])<=1.0003,"Ranking score is incompatible with normalized cosine vectors")
        seen.add(position);order.append((-row["score"],position))
    require(order==sorted(order),"Ranking score/tie order differs from frozen protocol")


def validate_results(root,folder,bundle,split,freeze=None):
    """Read direct Local JSONL. Never accepts a member identity or a reported average as evidence."""
    root=Path(root).resolve();folder=Path(folder).resolve()
    require(split in ("dev","test"),"Comparison must keep Dev and Test separate")
    if split=="test":
        require(freeze is not None,"Test Comparison requires an approved freeze")
    manifest=read(folder/"run_manifest.json")
    require(manifest["schema_version"]=="retrieval_run_v1" and manifest["status"]=="complete",
            "Evaluation run is incomplete")
    require(set(manifest["files_sha256"])=={"per_query.jsonl","summary.json","metrics.csv"},
            "Unsupported evaluation result files/schema")
    verify_files(folder,manifest["files_sha256"])
    binding=manifest["binding"]
    expected_ids=[m["experiment_id"] for m in bundle["methods"]]
    require(expected_ids==["CH01","CH02","CH03","CH04","CH05"] and binding["experiment_ids"]==expected_ids,
            "Missing experiment or invalid five-method order")
    require(binding["bundle_sha256"]==fingerprint(bundle) and binding["protocol"]==PROTOCOL and
            binding["code_sha256"]==code_hashes(),"Evaluation configuration/code/bundle differs")
    require(binding["split"]==split,"Evaluation Dev/Test split differs; use separate Local result directories")
    if split=="test":
        require(binding["freeze_sha256"]==freeze["payload_sha256"],"Test result freeze differs")
    elif binding["freeze_sha256"] is not None:
        require(freeze is not None and binding["freeze_sha256"]==freeze["payload_sha256"],"Dev result freeze differs")
    runtime=manifest["runtime"]
    require(runtime["device"]=="cpu" and runtime["threads"]==PROTOCOL["faiss_threads"] and
            runtime["faiss"]==PROTOCOL["faiss_version"],"Evaluation CPU runtime differs from protocol")
    require(manifest["research_eligible"]==bundle["research_eligible"],"Research eligibility differs")
    summary=read(folder/"summary.json")
    require(summary["schema_version"]=="retrieval_results_v1" and summary["binding"]==binding and
            summary["research_eligible"]==bundle["research_eligible"],"Summary binding/schema differs")
    raw=list(rows(folder/"per_query.jsonl"))
    require(raw,"Empty Local evaluation")
    records=[];all_labels={};seen=set();expected_keys=set();summaries=[]
    for method in bundle["methods"]:
        for family in ("primary","variants"):
            spec=method["labels"][split if family=="primary" else split+"_variants"]
            labels=load_labels(root,spec)
            field="question_id" if family=="primary" else "variant_id"
            indexed={r[field]:r for r in labels}
            require(len(indexed)==len(labels),"Duplicate Gold Query IDs")
            expected_keys.update((method["experiment_id"],family,q) for q in indexed)
            all_labels.update({(method["experiment_id"],family,q):label for q,label in indexed.items()})
    for row in raw:
        require(row["split"]==split and row["query_family"] in ("primary","variants"),"Cross-split evaluation row")
        key=(row["experiment_id"],row["query_family"],row["query_id"])
        require(key in expected_keys and key not in seen,"Unexpected/duplicate Question or Variant ID")
        label=all_labels[key]
        method=next(m for m in bundle["methods"] if m["experiment_id"]==row["experiment_id"])
        require(row["name"]==method["name"] and row["question_id"]==label["question_id"] and
                row["language"]==label["language"] and row["category"]==label["category"],
                "Question/variant metadata differs from Gold")
        # The full mapping to row IDs has already passed TASK-04 validation in discover_local.
        # Keep one method's modest ID array at a time; no native index is opened here.
        seen.add(key)
    require(seen==expected_keys,"Missing experiment/query records")
    for method in bundle["methods"]:
        ids=[r["chunk_id"] for r in rows(safe_path(root,method["index_path"])/"chunk_ids.jsonl")]
        for family in ("primary","variants"):
            group=[r for r in raw if r["experiment_id"]==method["experiment_id"] and r["query_family"]==family]
            for row in group:
                key=(row["experiment_id"],family,row["query_id"])
                validate_ranking(row["ranking"],ids)
                recalculated=query_metrics([r["chunk_id"] for r in row["ranking"]],all_labels[key])
                require(set(row["metrics"])==set(METRIC_NAMES) and equivalent(row["metrics"],recalculated),
                        "Reported per-query metric differs from shared metric recomputation")
                records.append(dict(row,metrics=recalculated))
            summaries.append(dict(experiment_id=method["experiment_id"],name=method["name"],split=split,
                                  query_family=family,**summarize(group)))
    require(equivalent(summary["results"],summaries),"Reported summary differs from recomputed complete per-query metrics")
    source_hashes={str(folder/"run_manifest.json"):sha(folder/"run_manifest.json")}
    source_hashes.update({str(safe_path(folder,name)):value for name,value in manifest["files_sha256"].items()})
    return dict(records=records,labels=all_labels,summary=summaries,runtime=runtime,source_hashes=source_hashes,
                primary_records=sum(r["query_family"]=="primary" for r in records),
                variant_records=sum(r["query_family"]=="variants" for r in records))
