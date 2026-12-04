"""Explicit Gold-version selector without changing any frozen V1 CLI source."""
import argparse
import json
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold-release",required=True,choices=("gold_eval_v1.0","gold_eval_v2.0"))
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--split",choices=("dev","test"),default="dev")
    parser.add_argument("--freeze",type=Path)
    parser.add_argument("--output-dir",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    if args.gold_release=="gold_eval_v1.0":
        from evaluate_retrieval import run
    else:
        from evaluate_retrieval_v2 import run
    result=run(args.root,args.split,freeze_path=args.freeze,output_dir=args.output_dir,dry=args.dry_run)
    print(json.dumps(result,ensure_ascii=True))


if __name__=="__main__":
    main()
