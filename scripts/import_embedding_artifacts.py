"""Validate downloaded output and import complete artifacts without replacing local data."""
import argparse
from pathlib import Path
import tempfile

from embedding_io import atomic_json, copy_immutable, fingerprint, line_bytes, read, require, rows, safe_path, sha, source_directory, validate_artifact
from prepare_embedding_package import query_records

ROOT=Path(__file__).resolve().parents[1]


def expected_inputs(root, temporary):
    catalog=read(root/"data/chunking_baselines/datasets_manifest.json")
    config=read(root/"configs/chunking_experiments.json")
    result={}
    for d in catalog["datasets"]:
        source=root/d["chunks_path"]
        require(sha(source)==d["sha256"],"Local source checksum differs")
        target=temporary/(d["name"]+".jsonl")
        with target.open("wb") as f:
            for c in rows(source):
                f.write(line_bytes(dict(chunk_id=c["chunk_id"],text=c["text"])))
        result[d["name"]]=dict(input_path=str(target),input_sha256=sha(target),source_sha256=d["sha256"],row_count=d["chunk_count"],
                               id_field="chunk_id",kind="document",experiment_id=d["experiment_id"])
    release=root/"data/evaluation/releases"/config["gold_version"]
    from embedding_io import verify_files
    verify_files(release,read(release/"release_manifest.json")["files_sha256"])
    for name,source,id_field,transform in query_records(release):
        target=temporary/(name+".jsonl")
        count=0
        with target.open("wb") as f:
            for row in rows(source):
                f.write(line_bytes(transform(row)))
                count+=1
        result[name]=dict(input_path=str(target),input_sha256=sha(target),source_sha256=sha(source),row_count=count,id_field=id_field,kind="query")
    return result


def validate_config(config, root):
    require(not config.get("test_only_mock"),"Mock artifacts cannot be imported")
    expected=read(root/"configs/embedding_runtime.json")["embedding"]
    for key,value in expected.items():
        require(config.get(key)==value,f"Local embedding setting differs: {key}")


def import_run(source, root=ROOT, destination=None, validate_only=False):
    root=Path(root).resolve()
    destination=Path(destination or root/"data/embeddings").resolve()
    with source_directory(source) as source_root,tempfile.TemporaryDirectory(prefix="embedding-expected-") as tmp:
        candidates=list(source_root.rglob("run_manifest.json"))
        require(len(candidates)==1,"Expected exactly one downloaded run")
        run_root=candidates[0].parent
        state=read(candidates[0])
        require(state["schema_version"]=="embedding_run_v1" and not state["pilot"] and
                state["status"] in ("complete","partial"),"Run is a pilot, failed or incomplete")
        config=state["embedding_config"]
        validate_config(config,root)
        expected=expected_inputs(root,Path(tmp))
        verified=[]
        for item in state["artifacts"]:
            require(item["name"] in expected,"Unknown artifact dataset")
            job=expected[item["name"]]
            artifact_dir=safe_path(run_root,item["path"])
            artifact=validate_artifact(artifact_dir,job,config)
            require(artifact==item["manifest"],"Run manifest and artifact differ")
            prefix=destination if job["kind"]=="document" else destination/"queries"
            target=prefix/item["name"]
            if (target/"manifest.json").exists():
                stored=validate_artifact(target,job,config)
                require(stored==artifact,"Existing embedding differs; choose a new destination")
            else:
                require(not target.exists(),"Incomplete local target must be preserved; choose a new destination")
                if not validate_only:
                    stage=target.with_name("."+target.name+"-import")
                    require(not stage.exists(),"Prior incomplete import preserved; choose a new destination")
                    stage.mkdir(parents=True)
                    for name in ("manifest.json",*artifact["files_sha256"]):
                        copy_immutable(artifact_dir/name,stage/name)
                    validate_artifact(stage,job,config)
                    stage.rename(target)
            verified.append(dict(name=item["name"],kind=job["kind"],path=target.relative_to(destination).as_posix(),
                                 row_count=artifact["row_count"],manifest_sha256=sha(artifact_dir/"manifest.json"),
                                 files_sha256=artifact["files_sha256"],source_sha256=artifact["source_sha256"],
                                 dimension=artifact["dimension"],id_mapping=artifact["ids_file"],validation_status="passed"))
        ready=state["ready_for_task04"] and len(verified)==9
        if not validate_only:
            manifest_path=destination/"embeddings_manifest.json"
            existing=read(manifest_path) if manifest_path.exists() else None
            if existing:
                require(existing["embedding_config"]==config,"Existing aggregate config differs")
            combined={a["name"]:a for a in existing["artifacts"]} if existing else {}
            for item in verified:
                if item["name"] in combined:
                    require(item==combined[item["name"]],"Aggregate entry differs")
                combined[item["name"]]=item
            documents=[n for n,a in combined.items() if a["kind"]=="document"]
            queries=[n for n,a in combined.items() if a["kind"]=="query"]
            ready=len(documents)==5 and set(queries)=={"dev","test","dev_variants","test_variants"}
            aggregate=dict(schema_version="embedding_v1",embedding_config=config,config_fingerprint=fingerprint(config),
                           artifacts=list(combined.values()),ready_for_task04=ready,validation_status="passed",
                           document_count=len(documents),query_splits=queries)
            atomic_json(manifest_path,aggregate)
            atomic_json(destination/"queries/query_embeddings_manifest.json",
                        dict(embedding_config=config,queries=[a for a in combined.values() if a["kind"]=="query"],
                             validation_status="passed" if len(queries)==4 else "partial"))
        return dict(status="passed",imported_artifacts=len(verified),source_run_status=state["status"],
                    ready_for_task04=ready)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--destination",type=Path)
    parser.add_argument("--validate-only",action="store_true")
    args=parser.parse_args()
    print(import_run(args.source,destination=args.destination,validate_only=args.validate_only))


if __name__=="__main__":
    main()
