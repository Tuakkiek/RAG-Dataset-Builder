"""Versioned Local orchestration reusing the frozen V1 Retrieval and Shared Metrics Engines."""
import argparse
import json
from pathlib import Path

from embedding_io import require
from evaluation_inputs import select_methods
from gold_v2_common import VERSION,checked_output,paths
from gold_v2_inputs import discover,verify_freeze
from retrieval_evaluation import evaluate_bundle,save_results


def run(root,split="dev",methods=None,freeze_path=None,output_dir=None,dry=False):
    root=Path(root).resolve()
    require(split in ("dev","test"),"Run V2 Dev and Test separately")
    output=checked_output(root,output_dir or paths(root)[split],split)
    freeze_path=Path(freeze_path or paths(root)["freeze"]/"freeze_manifest.approved.json")
    try:
        bundle=discover(root);selected=select_methods(bundle,methods)
        freeze=verify_freeze(freeze_path,bundle) if split=="test" else None
    except FileNotFoundError as exc:
        if dry:return dict(status="gold_v2_evaluation_pending",evaluation_executed=False,reason=str(exc))
        raise
    if dry:return dict(status="ready",evaluation_executed=False,gold_version=VERSION,methods=[m["experiment_id"] for m in selected])
    records,summaries=evaluate_bundle(root,bundle,selected,split,False,freeze_path if freeze else None)
    require(discover(root)==bundle,"V2 inputs changed during retrieval")
    if freeze:verify_freeze(freeze_path,bundle)
    result=save_results(output,records,summaries,bundle,freeze,selected,split)
    return dict(result,gold_version=VERSION,primary_records=sum(r["query_family"]=="primary" for r in records),
                variant_records=sum(r["query_family"]=="variants" for r in records))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--gold-release",choices=(VERSION,),default=VERSION)
    parser.add_argument("--split",choices=("dev","test"),default="dev")
    parser.add_argument("--methods",nargs="+")
    parser.add_argument("--freeze",type=Path)
    parser.add_argument("--output-dir",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    print(json.dumps(run(args.root,args.split,args.methods,args.freeze,args.output_dir,args.dry_run),ensure_ascii=True))
