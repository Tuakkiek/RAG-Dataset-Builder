"""Reuse TASK-06 on V2, with predeclared descriptive origin and primary/variant analyses."""
import argparse
import json
from pathlib import Path

from embedding_io import atomic_json,fingerprint,read,require,sha,verify_files
from evaluation_protocol import payload
from comparison_inputs import validate_results
from comparison_report import build_report,flat_metrics,write_csv
from comparison_statistics import aggregate_groups,win_tie_loss
from retrieval_metrics import METRIC_NAMES
from gold_v2_common import SUBGROUP_PLAN,VERSION,checked_output,paths,staging
from gold_v2_inputs import discover,verify_freeze


def subgroup_reports(stage,validated,bundle):
    summaries={}
    for split,result in validated.items():
        enriched=[]
        for row in result["records"]:
            metadata=bundle["question_metadata"][row["question_id"]]
            require(metadata["split"]==split,"Origin metadata crosses split")
            enriched.append(dict(row,origin=metadata["origin"],
                                 origin_cohort="new_v2" if metadata["origin"]=="new_v2" else "V1_origin"))
        groups=aggregate_groups(enriched,"origin_cohort")
        write_csv(stage/split/"origin_cohorts_descriptive.csv",flat_metrics(groups))
        atomic_json(stage/split/"origin_cohorts_descriptive.json",dict(plan=SUBGROUP_PLAN,groups=groups,inference="descriptive_only"))
        pairs=[]
        for method in bundle["methods"]:
            primary={r["question_id"]:r for r in enriched if r["experiment_id"]==method["experiment_id"] and r["query_family"]=="primary"}
            variants=[r for r in enriched if r["experiment_id"]==method["experiment_id"] and r["query_family"]=="variants"]
            require(len(variants)==len(primary),"V2 requires one primary/variant pair per Question ID")
            for variant in variants:
                original=primary[variant["question_id"]]
                pairs.append(dict(experiment_id=method["experiment_id"],question_id=variant["question_id"],
                        variant_id=variant["query_id"],origin=variant["origin"],
                        **{"primary_"+m:original["metrics"][m] for m in METRIC_NAMES},
                        **{"variant_"+m:variant["metrics"][m] for m in METRIC_NAMES},
                        **{"variant_minus_primary_"+m:variant["metrics"][m]-original["metrics"][m] for m in METRIC_NAMES}))
        write_csv(stage/split/"primary_variant_pairs.csv",pairs)
        summaries[split]=dict(primary_questions=len({r["question_id"] for r in enriched if r["query_family"]=="primary"}),
                             new_questions=len({r["question_id"] for r in enriched if r["origin"]=="new_v2"}),
                             V1_origin_questions=len({r["question_id"] for r in enriched if r["origin"]!="new_v2"}))
    caveat=("# Gold V2 — diễn giải benchmark\n\n"+SUBGROUP_PLAN["benchmark_caveat"]+"\n\n"+
            SUBGROUP_PLAN["cross_version_caveat"]+"\n\nPhân tích origin/subgroups và cặp primary/variant chỉ mô tả; "
            "không thêm tuyên bố ý nghĩa thống kê. Phân tích chính vẫn là toàn bộ Test primary, baseline CH01, "
            "bootstrap 10.000 lần/seed 20261203/CI 95%/Bonferroni 20 đối chiếu như V1.\n\n")
    for name in ("final_report.md","executive_summary.md"):
        file=stage/name;file.write_text(caveat+file.read_text(encoding="utf-8"),encoding="utf-8")
    return summaries


def run(root,split="all",freeze_path=None,output_dir=None,dry=False):
    root=Path(root).resolve();require(split in ("dev","test","all"),"Unknown V2 Comparison split")
    selected=("dev","test") if split=="all" else (split,)
    output=checked_output(root,output_dir or paths(root)["comparison"],"comparison")
    freeze_path=Path(freeze_path or paths(root)["freeze"]/"freeze_manifest.approved.json")
    try:
        bundle=discover(root)
        freeze=verify_freeze(freeze_path,bundle) if "test" in selected else None
        validated={s:validate_results(root,paths(root)[s],bundle,s,freeze) for s in selected}
    except FileNotFoundError as exc:
        if dry:return dict(status="gold_v2_comparison_pending",comparison_executed=False,reason=str(exc))
        raise
    body=payload(bundle)
    sources={k:v for result in validated.values() for k,v in result["source_hashes"].items()}
    binding=dict(gold_version=VERSION,payload_sha256=fingerprint(body),subgroup_plan=SUBGROUP_PLAN,
                 input_files_sha256=sources,freeze_sha256=sha(freeze_path) if freeze else None,splits=list(selected))
    if dry:return dict(status="ready",comparison_executed=False,gold_version=VERSION)
    if output.exists():
        manifest=read(output/"comparison_manifest.json")
        require(manifest["binding"]==binding,"Existing V2 Comparison differs; source outputs are never replaced")
        verify_files(output,manifest["files_sha256"])
        return dict(status="reused",output=str(output))
    with staging(output) as stage:
        report=build_report(stage,root,bundle,validated)
        cohorts=subgroup_reports(stage,validated,bundle)
        for file,digest in sources.items():require(sha(file)==digest,"V2 Evaluation Results changed during Comparison")
        require(discover(root)==bundle and payload(bundle)==body,"V2 inputs/code changed during Comparison")
        if freeze:
            verify_freeze(freeze_path,bundle)
            require(sha(freeze_path)==binding["freeze_sha256"],"V2 Freeze changed during Comparison")
        atomic_json(stage/"validation_summary.json",dict(status="passed",gold_version=VERSION,metrics_recomputed=True,
                    v1_results_modified=False,source="Local V2 Results",subgroups=cohorts,formal_plan_unchanged=True,
                    research_eligible=bundle["research_eligible"]))
        files={p.relative_to(stage).as_posix():sha(p) for p in sorted(stage.rglob("*")) if p.is_file()}
        atomic_json(stage/"comparison_manifest.json",dict(schema_version="centralized_comparison_v2",status="complete",
                    research_eligible=bundle["research_eligible"],binding=binding,versions=report["versions"],files_sha256=files))
    return dict(status="complete",output=str(output),gold_version=VERSION,cohorts=cohorts)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--split",choices=("dev","test","all"),default="all")
    parser.add_argument("--freeze",type=Path)
    parser.add_argument("--output-dir",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args();print(json.dumps(run(args.root,args.split,args.freeze,args.output_dir,args.dry_run),ensure_ascii=True))
