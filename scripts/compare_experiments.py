"""Compare five experiments directly from Local TASK-05 results. Packaging is optional."""
import argparse
import json
from pathlib import Path
import tempfile

from embedding_io import atomic_json,exclusive_lock,fingerprint,read,require,sha,verify_files
from evaluation_inputs import discover_local
from evaluation_protocol import approved_manifest,payload
from comparison_inputs import validate_results
from comparison_report import build_report

ROOT=Path(__file__).resolve().parents[1]


def check_destination(root,output,inputs):
    require(output!=root and not root.is_relative_to(output),"Comparison needs a dedicated output directory")
    protected=[root/name for name in ("data","configs","scripts","notebooks","docs","artifacts","reports/evaluation",
               "reports/indexing","reports/embedding_comparison","reports/centralized_implementation",
               "reports/retrieval_evaluation")]
    for path in [*protected,*inputs]:
        path=Path(path).resolve()
        require(not output.is_relative_to(path) and not path.is_relative_to(output),
                "Comparison output overlaps protected inputs or original Evaluation Results")
    return output


def run(root=ROOT,split="all",dev_results=None,test_results=None,freeze_path=None,output_dir=None,dry=False):
    root=Path(root).resolve()
    require(split in ("dev","test","all"),"Unknown comparison split")
    splits=("dev","test") if split=="all" else (split,)
    folders=dict(dev=Path(dev_results or root/"reports/retrieval_evaluation/dev").resolve(),
                 test=Path(test_results or root/"reports/retrieval_evaluation/test").resolve())
    output=check_destination(root,Path(output_dir or root/"reports/comparison").resolve(),[folders[s] for s in splits])
    freeze_path=Path(freeze_path or root/"artifacts/evaluation_freeze/freeze_manifest.approved.json").resolve()
    try:
        bundle=discover_local(root)
        body=payload(bundle)
        # Do not open Test per-query results until the complete analysis plan is frozen by a human.
        freeze=approved_manifest(freeze_path,body) if "test" in splits else None
        validated={s:validate_results(root,folders[s],bundle,s,freeze) for s in splits}
    except FileNotFoundError as exc:
        if dry:
            return dict(status="full_comparison_pending",comparison_executed=False,reason=str(exc))
        raise
    sources={path:digest for result in validated.values() for path,digest in result["source_hashes"].items()}
    binding=dict(bundle_sha256=fingerprint(bundle),analysis_plan=body["protocol"]["analysis_plan"],
                 protocol=body["protocol"],code_sha256=body["code_sha256"],splits=list(splits),input_files_sha256=sources,
                 freeze_payload_sha256=freeze["payload_sha256"] if freeze else None,
                 freeze_manifest_sha256=sha(freeze_path) if freeze else None)
    if dry:
        return dict(status="ready",comparison_executed=False,primary_records={s:v["primary_records"] for s,v in validated.items()},
                    variant_records={s:v["variant_records"] for s,v in validated.items()})
    if output.exists():
        manifest=read(output/"comparison_manifest.json")
        require(manifest["schema_version"]=="centralized_comparison_v1" and manifest["status"]=="complete" and
                manifest["binding"]==binding,"Existing Comparison belongs to other inputs/config; use a new output directory")
        verify_files(output,manifest["files_sha256"])
        return dict(status="reused",output=str(output),research_eligible=bundle["research_eligible"])
    output.parent.mkdir(parents=True,exist_ok=True)
    with exclusive_lock(output.parent/".local-comparison-lock"):
        require(not output.exists(),"Another comparison published this directory")
        with tempfile.TemporaryDirectory(prefix=".local-comparison-",dir=output.parent) as temporary:
            stage=Path(temporary)/"comparison";stage.mkdir()
            report=build_report(stage,root,bundle,validated)
            # Never mutate the source rankings. Verify inputs/code again before publishing new reports.
            for path,digest in sources.items():
                require(sha(path)==digest,"Evaluation Results changed during Comparison")
            require(discover_local(root)==bundle and payload(bundle)==body,"Input/config/code changed during Comparison")
            if freeze:
                approved_manifest(freeze_path,body)
                require(sha(freeze_path)==binding["freeze_manifest_sha256"],"Freeze approval changed during Comparison")
            atomic_json(stage/"validation_summary.json",dict(status="passed",source="Local Evaluation Results",
                        research_eligible=bundle["research_eligible"],member_submission_required=False,
                        experiment_package_required=False,metric_engine="scripts/retrieval_metrics.py",
                        splits=report["splits"],evaluation_results_modified=False))
            files={p.relative_to(stage).as_posix():sha(p) for p in sorted(stage.rglob("*")) if p.is_file()}
            atomic_json(stage/"comparison_manifest.json",dict(schema_version="centralized_comparison_v1",status="complete",
                        research_eligible=bundle["research_eligible"],binding=binding,versions=report["versions"],files_sha256=files))
            stage.rename(output)
    return dict(status="complete",output=str(output),research_eligible=bundle["research_eligible"],
                primary_records={s:v["primary_records"] for s,v in validated.items()},
                variant_records={s:v["variant_records"] for s,v in validated.items()})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--split",choices=("dev","test","all"),default="all")
    parser.add_argument("--dev-results",type=Path)
    parser.add_argument("--test-results",type=Path)
    parser.add_argument("--freeze",type=Path)
    parser.add_argument("--output-dir",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    print(json.dumps(run(args.root,args.split,args.dev_results,args.test_results,args.freeze,args.output_dir,args.dry_run),
                     ensure_ascii=True))


if __name__=="__main__":
    main()
