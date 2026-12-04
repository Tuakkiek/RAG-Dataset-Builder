"""Evaluate frozen retrieval on precomputed normalized query vectors and CPU IndexFlatIP."""
import argparse
import json
from pathlib import Path

from embedding_io import require, source_directory
from evaluation_inputs import discover_local, select_methods
from evaluation_protocol import approved_manifest, payload
from retrieval_evaluation import check_output, evaluate_bundle, save_results, validate_package

ROOT=Path(__file__).resolve().parents[1]


def run(root=ROOT,split="dev",methods=None,freeze_path=None,output_dir=None,packaged=False,dry=False):
    root=Path(root).resolve()
    require(split in ("dev","test","all"),"Unknown evaluation split")
    try:
        if packaged:
            bundle,allowed=validate_package(root)
            selected=select_methods(bundle,methods or [m["experiment_id"] for m in allowed])
            require({m["experiment_id"] for m in selected}<={m["experiment_id"] for m in allowed},
                    "Method is outside this member package")
            freeze_path=root/"freeze_manifest.approved.json"
        else:
            bundle=discover_local(root)
            selected=select_methods(bundle,methods)
        freeze=None
        if packaged or split in ("test","all"):
            freeze=approved_manifest(freeze_path or root/"artifacts/evaluation_freeze/freeze_manifest.approved.json",
                                     payload(bundle))
        if dry:
            return dict(status="ready",evaluation_executed=False,methods=[m["experiment_id"] for m in selected],split=split)
    except FileNotFoundError as exc:
        if dry:
            return dict(status="full_evaluation_pending",evaluation_executed=False,reason=str(exc))
        raise
    output=check_output(root,output_dir or root/"reports/retrieval_evaluation"/split)
    results,summaries=evaluate_bundle(root,bundle,selected,split,packaged,freeze_path)
    # Recheck frozen inputs before publishing. Local includes all five indexes and mapping provenance.
    if packaged:
        checked,_=validate_package(root)
    else:
        checked=discover_local(root)
    require(checked==bundle,"Evaluation inputs changed while running")
    if freeze:
        approved_manifest(freeze_path or root/"artifacts/evaluation_freeze/freeze_manifest.approved.json",payload(bundle))
    return save_results(output,results,summaries,bundle,freeze,selected,split)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--package",type=Path,help="Member package directory or ZIP")
    parser.add_argument("--split",choices=("dev","test","all"),default="dev")
    parser.add_argument("--methods",nargs="+")
    parser.add_argument("--freeze",type=Path)
    parser.add_argument("--output-dir",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    require(not args.package or args.output_dir,"Member runs require --output-dir outside the package")
    if args.package:
        with source_directory(args.package) as root:
            result=run(root,args.split,args.methods,None,args.output_dir,True,args.dry_run)
    else:
        result=run(args.root,args.split,args.methods,args.freeze,args.output_dir,False,args.dry_run)
    print(json.dumps(result,ensure_ascii=True))


if __name__=="__main__":
    main()
