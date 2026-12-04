"""Prepare/import exactly four V2 query artifacts; never writes Document Embeddings or V1 catalogs."""
import argparse
import json
from pathlib import Path
import shutil
import zipfile

from embedding_io import (atomic_json,fingerprint,id_digest,read,require,rows,safe_path,sha,
                          source_directory,validate_artifact,verify_files)
from evaluation_inputs import SPLITS,jsonl_bytes,query_projection
from gold_v2_common import VERSION,approved_release,checked_output,paths,staging

EMBED_SCRIPTS=("embedding_io.py","embed_dataset.py","embed_all_datasets.py","embed_queries_v2.py")


def config_for(root):
    root=Path(root)
    aggregate=read(root/"data/embeddings/embeddings_manifest.json")
    config=aggregate["embedding_config"]
    require(aggregate["config_fingerprint"]==fingerprint(config),"V1 embedding config fingerprint differs")
    for key,value in read(root/"configs/embedding_runtime.json")["embedding"].items():
        require(config.get(key)==value,"V1 embedding runtime differs: "+key)
    require(config["inference_dtype"]=="float16" and config["storage_dtype"]=="float32" and
            config["pooling"]=="last_token" and config.get("padding_side","left")=="left" and
            config.get("attention_backend","sdpa")=="sdpa" and not config.get("allow_truncation",False) and config["normalize"],
            "V2 requires the unchanged Float16/L2/last-token/left-padding/sdpa/no-truncation policy")
    for name,digest in config.get("implementation_sha256",{}).items():
        require(sha(Path(__file__).with_name(name))==digest,"Frozen embedding implementation changed")
    require(not config.get("test_only_mock") and not config.get("context_enriched"),"Legacy/mock embeddings are ineligible")
    return config


def inputs(root):
    root=Path(root);manifest=approved_release(root);release=paths(root)["release"]
    jobs=[];contents={}
    for split in SPLITS:
        source=release/"adapter"/(split+".jsonl")
        original=list(rows(source));projected=[query_projection(r,split) for r in original]
        field="variant_id" if split.endswith("_variants") else "question_id"
        contents[split]=jsonl_bytes(projected)
        from evaluation_inputs import digest_bytes
        jobs.append(dict(name=split,kind="query",id_field=field,row_count=len(projected),source_sha256=sha(source),
                         input_path="queries/"+split+".jsonl",input_sha256=digest_bytes(contents[split]),
                         row_ids_sha256=id_digest(projected,field)))
    return manifest,jobs,contents


def prepare(root,output=None):
    root=Path(root).resolve();output=checked_output(root,output or paths(root)["package"],"package")
    release,jobs,contents=inputs(root);config=config_for(root)
    source_directory=Path(__file__).parent
    if output.exists():
        package=read(output/"package_manifest.json");verify_files(output,package["files_sha256"])
        require(package["gold_version"]==VERSION and package["gold_release_manifest_sha256"]==sha(paths(root)["release"]/"release_manifest.json") and
                package["embedding_config"]==config and package["jobs"]==jobs,"Existing query package differs")
        return package
    with staging(output) as stage:
        for name,content in contents.items():
            target=stage/"queries"/(name+".jsonl");target.parent.mkdir(exist_ok=True);target.write_bytes(content)
        for name in EMBED_SCRIPTS:
            target=stage/"scripts"/name;target.parent.mkdir(exist_ok=True)
            shutil.copyfile(source_directory/name,target)
        shutil.copyfile(root/"requirements-embedding.txt",stage/"requirements-embedding.txt")
        package=dict(schema_version="embedding_package_v1",gold_version=VERSION,
                     gold_release_manifest_sha256=sha(paths(root)["release"]/"release_manifest.json"),
                     jobs=jobs,embedding_config=config,config_fingerprint=fingerprint(config),
                     execution=read(root/"configs/embedding_runtime.json")["execution"],document_jobs=0,
                     files_sha256={p.relative_to(stage).as_posix():sha(p) for p in sorted(stage.rglob("*")) if p.is_file()})
        atomic_json(stage/"package_manifest.json",package)
    archive=output.with_suffix(".zip")
    require(not archive.exists(),"Existing ZIP is preserved; choose a new package output")
    with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED,compresslevel=5) as zipped:
        for file in sorted(output.rglob("*")):
            if file.is_file():zipped.write(file,file.relative_to(output).as_posix())
    return package


def verify_query(folder,job,projected,config):
    folder=Path(folder)
    header=read(folder/"manifest.json")
    require(header["name"]==job["name"] and header["kind"]=="query" and header["id_field"]==job["id_field"] and
            header["ids_file"]=="question_ids.jsonl" and set(header["files_sha256"])=={"embeddings.npy","question_ids.jsonl"},
            "Invalid V2 query artifact contract")
    require(header["dimension"]==config["dimension"] and header["storage_dtype"]=="float32" and header["normalization"]=="L2",
            "V2 query dimension/storage/normalization differs from frozen Document Embeddings")
    checked=validate_artifact(folder,{k:v for k,v in job.items() if k!="input_path"},config)
    metadata=list(rows(folder/"question_ids.jsonl"))
    expected=[dict(row_index=i,**{k:v for k,v in row.items() if k!="text"}) for i,row in enumerate(projected)]
    require(metadata==expected and checked["row_ids_sha256"]==job["row_ids_sha256"],"V2 query input/ID order differs")
    return checked


def import_run(root,source,output=None,validate_only=False):
    root=Path(root).resolve();output=checked_output(root,output or paths(root)["queries"],"queries")
    release,jobs,contents=inputs(root);config=config_for(root)
    with source_directory(source) as extracted:
        candidates=list(extracted.rglob("run_manifest.json"))
        require(len(candidates)==1,"Expected one V2 query embedding run")
        run_root=candidates[0].parent;state=read(candidates[0])
        require(state["schema_version"]=="embedding_run_v1" and state["status"]=="complete" and state["pilot"] is False,
                "Only a complete non-pilot V2 query run is importable")
        require(state["embedding_config"]==config,"Query model/config differs from frozen Document Embeddings")
        require(len(state["jobs"])==4 and all(j["kind"]=="query" for j in state["jobs"]) and
                {j["name"] for j in state["jobs"]}==set(SPLITS),"Document/unknown jobs are forbidden")
        artifacts=state["artifacts"]
        require(len(artifacts)==4 and {a["name"] for a in artifacts}==set(SPLITS),"Incomplete V2 query artifacts")
        entries=[]
        for job in jobs:
            stored_job=next(j for j in state["jobs"] if j["name"]==job["name"])
            require(all(stored_job[k]==job[k] for k in ("kind","id_field","row_count","source_sha256","input_sha256","row_ids_sha256")),
                    "Stored query job differs from approved V2 input")
            artifact=next(a for a in artifacts if a["name"]==job["name"])
            folder=safe_path(run_root,artifact["path"])
            projected=[json.loads(line) for line in contents[job["name"]].decode("utf8").splitlines()]
            checked=verify_query(folder,job,projected,config)
            require(checked==artifact["manifest"],"Embedding run/artifact manifests differ")
            entries.append(dict(name=job["name"],path=job["name"],manifest_sha256=sha(folder/"manifest.json"),
                                files_sha256=checked["files_sha256"],row_count=job["row_count"]))
        catalog=dict(schema_version="query_embeddings_v2",version=VERSION,status="complete",
                     gold_release_manifest_sha256=sha(paths(root)["release"]/"release_manifest.json"),
                     embedding_config=config,config_fingerprint=fingerprint(config),artifacts=entries,document_jobs=0,
                     query_count=sum(j["row_count"] for j in jobs))
        if output.exists():
            require(read(output/"queries_manifest.json")==catalog,"Existing V2 queries differ; no replacement allowed")
            for entry in entries:
                verify_files(output/entry["path"],entry["files_sha256"])
                require(sha(output/entry["path"]/"manifest.json")==entry["manifest_sha256"],"Existing query manifest differs")
            return dict(status="validated" if validate_only else "reused",query_count=catalog["query_count"],document_jobs=0)
        if validate_only:return dict(status="passed",query_count=catalog["query_count"],document_jobs=0)
        with staging(output) as stage:
            for entry in entries:
                artifact=next(a for a in artifacts if a["name"]==entry["name"])
                folder=safe_path(run_root,artifact["path"]);target=stage/entry["path"];target.mkdir()
                for name in ("manifest.json",*entry["files_sha256"]):shutil.copyfile(folder/name,target/name)
                verify_files(target,entry["files_sha256"])
            atomic_json(stage/"queries_manifest.json",catalog)
    return dict(status="complete",query_count=catalog["query_count"],document_jobs=0)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","import"))
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output",type=Path)
    parser.add_argument("--source",type=Path)
    parser.add_argument("--validate-only",action="store_true")
    args=parser.parse_args()
    if args.action=="prepare":
        result=prepare(args.root,args.output)
        result=dict(status="complete",query_jobs=len(result["jobs"]),document_jobs=0)
    else:
        require(args.source is not None,"Import requires --source")
        result=import_run(args.root,args.source,args.output,args.validate_only)
    print(json.dumps(result,ensure_ascii=True))
