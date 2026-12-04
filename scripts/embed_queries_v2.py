"""GPU query-only wrapper around TASK-03. Corpus/document jobs and dtype conversion are forbidden."""
import argparse
import json
from pathlib import Path

from embedding_io import fingerprint,read,require,sha
from embed_all_datasets import run as embed_run,verify_package

SPLITS={"dev","test","dev_variants","test_variants"}


def run(package,output,num_gpus=2,device="cuda",dry=False,resume_from=None,**testing):
    package=Path(package).resolve()
    manifest=verify_package(package)
    require(manifest.get("gold_version")=="gold_eval_v2.0" and manifest.get("document_jobs")==0,
            "A Gold V2 query-only package is required")
    require(len(manifest["jobs"])==4 and {j["name"] for j in manifest["jobs"]}==SPLITS and
            all(j["kind"]=="query" for j in manifest["jobs"]),"Document Embedding jobs are forbidden")
    config=manifest["embedding_config"]
    require(device=="cuda","Local CPU is unsupported: TASK-03 would silently switch inference to Float32")
    require(config["inference_dtype"]=="float16" and config["storage_dtype"]=="float32" and
            config["pooling"]=="last_token" and config.get("padding_side","left")=="left" and
            config.get("attention_backend","sdpa")=="sdpa" and not config.get("allow_truncation",False),
            "Frozen V1 query configuration must be preserved")
    require(not set(testing)&{"pilot","query_only","include_queries","include_variants","split","selected"},
            "Query-only selection/pilot settings cannot be overridden")
    return embed_run(package,output,query_only=True,include_queries=True,include_variants=True,split="all",
                     num_gpus=num_gpus,device=device,pilot=False,dry=dry,resume_from=resume_from,**testing)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--num-gpus",type=int,default=2)
    parser.add_argument("--device",choices=("cuda","cpu"),default="cuda")
    parser.add_argument("--resume-from",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    result=run(args.package,args.output,args.num_gpus,args.device,args.dry_run,args.resume_from)
    print(json.dumps(dict(status=result.get("status"),query_only=True,document_jobs=0),ensure_ascii=True))
