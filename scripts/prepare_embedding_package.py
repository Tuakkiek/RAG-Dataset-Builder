"""Create a private, upload-ready embedding input package from validated local artifacts."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile
import time
import urllib.request
import zipfile

from embedding_io import atomic_json, fingerprint, id_digest, line_bytes, read, require, rows, sha, validate_artifact, verify_files

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/"artifacts/kaggle/rag_embedding_all_v2"
SCRIPT_NAMES=("embedding_io.py","embed_dataset.py","embed_all_datasets.py","embed_queries.py","import_embedding_artifacts.py","prepare_embedding_package.py")


def remote_json(model, revision, filename):
    url=f"https://huggingface.co/{model}/resolve/{revision}/{filename}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url,timeout=45) as response:
                return json.load(response)
        except OSError:
            if attempt==3:
                raise
            time.sleep(min(2,attempt+1))


def resolved_config(runtime, metadata_reader=remote_json):
    config=dict(runtime["embedding"])
    model=config["model"]
    revision=config["model_revision"]
    if not revision:
        with urllib.request.urlopen(f"https://huggingface.co/api/models/{model}",timeout=60) as response:
            revision=json.load(response)["sha"]
    require(len(revision)==40 and all(c in "0123456789abcdef" for c in revision),"Unresolved model commit")
    config["model_revision"]=config["tokenizer_revision"]=revision
    cache_path=ROOT/"configs/embedding_model_metadata.json"
    cached=read(cache_path) if cache_path.exists() else None
    if metadata_reader is remote_json and cached and (cached["model"],cached["revision"])==(model,revision):
        metadata=cached["files"]
    else:
        metadata={name:metadata_reader(model,revision,name) for name in
                  ("config.json","config_sentence_transformers.json","1_Pooling/config.json")}
    require(metadata["config.json"]["hidden_size"]==config["dimension"],"Model dimension differs")
    require(metadata["1_Pooling/config.json"]["pooling_mode_lasttoken"],"Model pooling differs")
    prompt=metadata["config_sentence_transformers.json"]["prompts"][config["query_prompt_name"]]
    require(prompt==config["query_prompt"] and metadata["config_sentence_transformers.json"]["prompts"].get("document","")=="",
            "Model prompt differs")
    require(config["max_sequence_length"]<=metadata["config.json"]["max_position_embeddings"],"Maximum sequence length differs")
    config["model_metadata_sha256"]={k:fingerprint(v) for k,v in metadata.items()}
    config["implementation_sha256"]={name:sha(Path(__file__).with_name(name)) for name in SCRIPT_NAMES[:3]}
    return config,metadata


def discover(root):
    config=read(root/"configs/chunking_experiments.json")
    datasets=read(root/"data/chunking_baselines/datasets_manifest.json")
    mappings=read(root/"data/evaluation/mappings/mappings_manifest.json")
    require(datasets["config_sha256"]==sha(root/"configs/chunking_experiments.json"),"Experiment config checksum differs")
    require(mappings["ready_for_task03"] and len(datasets["datasets"])==len(mappings["mappings"])==5,"TASK-01/02 not ready")
    specs={s["id"]:s for s in config["experiments"]}
    mapped={m["experiment_id"]:m for m in mappings["mappings"]}
    require(len(specs)==len(mapped)==5 and set(specs)=={d["experiment_id"] for d in datasets["datasets"]},"Dataset IDs differ")
    for d in datasets["datasets"]:
        m=mapped[d["experiment_id"]]
        require(d["config"]==specs[d["experiment_id"]] and d["validation_status"]=="passed" and d["document_count"]==380,
                "Dataset configuration/readiness differs")
        require(sha(root/d["chunks_path"])==d["sha256"]==m["dataset_sha256"],"Dataset checksum differs")
        require(m["ready_for_evaluation"] and m["validation_status"]=="passed","Mapping not ready")
        require(sha(root/m["manifest_path"])==m["manifest_sha256"],"Mapping manifest checksum differs")
        verify_files((root/m["manifest_path"]).parent,m["artifact_sha256"])
    return config,datasets["datasets"],mappings


def write_input(target, source, transform, id_field):
    target.parent.mkdir(parents=True,exist_ok=True)
    count=0
    seen=set()
    with target.open("wb") as out:
        for original in rows(source):
            record=transform(original)
            require(set(record)<={"chunk_id","question_id","variant_id","original_question_id","text","language","split"},
                    "Forbidden embedding input field")
            require(record[id_field] not in seen and record["text"] and isinstance(record["text"],str),"Duplicate ID or empty text")
            seen.add(record[id_field])
            out.write(line_bytes(record))
            count+=1
    return count


def query_records(release):
    for split,filename in (("dev","dev_30.jsonl"),("test","test_120.jsonl")):
        yield split,release/"data/evaluation/splits"/filename,"question_id",lambda g,s=split:dict(question_id=g["id"],text=g["question"],language=g["language"],split=s)
    for split in ("dev","test"):
        yield split+"_variants",release/f"data/evaluation/splits/{split}_query_variants.jsonl","variant_id",lambda g,s=split:dict(
            variant_id=g["id"],original_question_id=g["question_id"],text=g["question"],language=g["language"],split=s)


def existing_inventory(root, datasets, config):
    inventory={}
    for d in datasets:
        folder=root/"data/embeddings"/d["name"]
        if not (folder/"manifest.json").exists():
            inventory[d["name"]]=dict(status="missing",reason="No complete artifact manifest for this dataset")
            continue
        try:
            manifest=validate_artifact(folder,config=config)
            require(manifest["source_sha256"]==d["sha256"] and manifest["row_count"]==d["chunk_count"],"Source dataset differs")
            inventory[d["name"]]=dict(status="reusable",path=str(folder),manifest=manifest)
        except Exception as exc:
            inventory[d["name"]]=dict(status="incompatible",reason=str(exc),path=str(folder))
    old=root/"data/embeddings/qwen3_text"
    if old.exists():
        inventory["legacy_qwen3_text"]=dict(status="incompatible",vector_count=82604,
            reason="Legacy Adaptive context-enriched input; no verified revision, source checksum, pooling and row contract manifest.")
    return inventory


def inherit_fixed_revision(root, datasets, runtime, central):
    fixed=next((d for d in datasets if d["experiment_id"]=="CH01"),None)
    if fixed is None:
        return runtime
    folder=root/"data/embeddings"/fixed["name"]
    if not (folder/"manifest.json").exists():
        return runtime
    try:
        artifact=validate_artifact(folder)
        stored=artifact["embedding_config"]
        expected=runtime["embedding"]
        require(artifact["source_sha256"]==fixed["sha256"] and artifact["row_count"]==fixed["chunk_count"],"Fixed 512 source differs")
        require(all(stored.get(k)==v for k,v in expected.items() if k not in ("model_revision","tokenizer_revision")),
                "Fixed 512 input/model settings differ")
    except (ValueError,KeyError,FileNotFoundError):
        return runtime
    pinned=central["embedding"].get("model_revision")
    require(not pinned or pinned==stored["model_revision"],"Frozen central model revision differs from Fixed 512")
    return dict(runtime,embedding=dict(expected,model_revision=stored["model_revision"],tokenizer_revision=stored["tokenizer_revision"]))


def package(root=ROOT, output=DEFAULT, runtime_path=None, make_zip=True, dry=False):
    root,output=Path(root).resolve(),Path(output).resolve()
    central,datasets,mappings=discover(root)
    runtime=read(runtime_path or root/"configs/embedding_runtime.json")
    runtime=inherit_fixed_revision(root,datasets,runtime,central)
    config,metadata=resolved_config(runtime)
    require(all(config[k]==central["embedding"][k] for k in ("model","dimension","normalize","storage_dtype","inference_dtype","document_input_field")),
            "Embedding runtime differs from central experiment")
    inventory=existing_inventory(root,datasets,config)
    if dry:
        return dict(status="dry-run",datasets=[d["name"] for d in datasets],existing=inventory)
    require(not output.is_relative_to(root/"data") and not output.is_relative_to(root/"scripts"),"Unsafe package destination")
    output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():
        manifest=read(output/"package_manifest.json")
        validate_package(output)
        expected=dict(config=fingerprint(config),catalog=sha(root/"data/chunking_baselines/datasets_manifest.json"),
                      mappings=sha(root/"data/evaluation/mappings/mappings_manifest.json"))
        require(manifest["build_inputs"]==expected,"Package inputs/configuration changed; choose a new output")
        return manifest
    stage=Path(tempfile.mkdtemp(prefix="."+output.name+"-",dir=output.parent))
    jobs=[]
    for d in datasets:
        source=root/d["chunks_path"]
        dest=stage/"datasets"/d["name"]/"chunks.jsonl"
        count=write_input(dest,source,lambda c:dict(chunk_id=c["chunk_id"],text=c["text"]),"chunk_id")
        require(count==d["chunk_count"],"Chunk count differs")
        # Derivation is a single ordered pass over the checksummed source.
        job=dict(name=d["name"],experiment_id=d["experiment_id"],kind="document",id_field="chunk_id",
                 row_count=count,source_sha256=d["sha256"],input_path=dest.relative_to(stage).as_posix(),
                 input_sha256=sha(dest),row_ids_sha256=id_digest(rows(dest),"chunk_id"))
        if inventory[d["name"]]["status"]=="reusable":
            artifact=Path(inventory[d["name"]]["path"])
            validate_artifact(artifact,{**job,"input_path":dest},config)
            copied=stage/"existing_embeddings"/d["name"]
            copied.mkdir(parents=True)
            for name in ("manifest.json",*inventory[d["name"]]["manifest"]["files_sha256"]):
                shutil.copyfile(artifact/name,copied/name)
            job["existing_artifact"]=copied.relative_to(stage).as_posix()
        jobs.append(job)
    release=root/"data/evaluation/releases"/central["gold_version"]
    release_manifest=read(release/"release_manifest.json")
    verify_files(release,release_manifest["files_sha256"])
    query_counts={}
    for name,source,id_field,transform in query_records(release):
        target=stage/"queries"/(name+".jsonl")
        count=write_input(target,source,transform,id_field)
        query_counts[name]=count
        job=dict(name=name,kind="query",id_field=id_field,row_count=count,source_sha256=sha(source),
                 input_path=target.relative_to(stage).as_posix(),input_sha256=sha(target),
                 row_ids_sha256=id_digest(rows(target),id_field))
        existing=root/"data/embeddings/queries"/name
        if (existing/"manifest.json").exists():
            try:
                artifact=validate_artifact(existing,{**job,"input_path":target},config)
            except Exception as exc:
                inventory["queries/"+name]=dict(status="incompatible",reason=str(exc))
            else:
                copied=stage/"existing_embeddings/queries"/name
                copied.mkdir(parents=True)
                for filename in ("manifest.json",*artifact["files_sha256"]):
                    shutil.copyfile(existing/filename,copied/filename)
                job["existing_artifact"]=copied.relative_to(stage).as_posix()
                inventory["queries/"+name]=dict(status="reusable")
        else:
            inventory["queries/"+name]=dict(status="missing")
        jobs.append(job)
    require(query_counts==dict(dev=30,test=120,dev_variants=30,test_variants=120),"Query split counts differ")
    for name in SCRIPT_NAMES:
        target=stage/"scripts"/name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(Path(__file__).with_name(name),target)
    shutil.copyfile(root/"requirements-embedding.txt",stage/"requirements-embedding.txt")
    atomic_json(stage/"configs/chunking_experiments.json",central)
    atomic_json(stage/"configs/resolved_embedding.json",dict(embedding=config,execution=runtime["execution"],model_metadata=metadata))
    # Only manifest provenance hashes and embedding input contracts enter the package.
    sanitized_inventory={k:{a:v for a,v in item.items() if a not in ("path","manifest")} for k,item in inventory.items()}
    atomic_json(stage/"manifests/provenance.json",dict(gold_version=central["gold_version"],gold_sha256=release_manifest["gold_sha256"],
                chunking_catalog_sha256=sha(root/"data/chunking_baselines/datasets_manifest.json"),
                mapping_catalog_sha256=sha(root/"data/evaluation/mappings/mappings_manifest.json"),
                existing_embeddings=sanitized_inventory))
    (stage/"README.md").write_text("Private embedding input package. Import notebooks/embed_all_datasets.ipynb from the repository, add this folder or its ZIP as Kaggle Input, select T4 x2, then Save & Run All. All paths are package-relative. Resume accepts a previous run containing run_manifest.json. Document input is original text only.\n",encoding="utf-8")
    manifest=dict(schema_version="embedding_package_v1",jobs=jobs,embedding_config=config,
                  config_fingerprint=fingerprint(config),execution=runtime["execution"],
                  build_inputs=dict(config=fingerprint(config),catalog=sha(root/"data/chunking_baselines/datasets_manifest.json"),
                                    mappings=sha(root/"data/evaluation/mappings/mappings_manifest.json")),
                  files_sha256={p.relative_to(stage).as_posix():sha(p) for p in sorted(stage.rglob("*")) if p.is_file()})
    atomic_json(stage/"package_manifest.json",manifest)
    validate_package(stage)
    stage.rename(output)
    if make_zip:
        archive=output.with_suffix(".zip")
        require(not archive.exists(),"ZIP destination exists")
        with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=5,allowZip64=True) as z:
            for p in sorted(output.rglob("*")):
                if p.is_file():
                    z.write(p,p.relative_to(output).as_posix())
    return manifest


def validate_package(root):
    root=Path(root)
    manifest=read(root/"package_manifest.json")
    require(manifest["schema_version"]=="embedding_package_v1","Unsupported package")
    verify_files(root,manifest["files_sha256"])
    require(manifest["config_fingerprint"]==fingerprint(manifest["embedding_config"]),"Package config fingerprint differs")
    for job in manifest["jobs"]:
        source=root/job["input_path"]
        records=list(rows(source))
        require(sha(source)==job["input_sha256"] and len(records)==job["row_count"],"Derived input checksum/count differs")
        require(id_digest(records,job["id_field"])==job["row_ids_sha256"],"Input ID order differs")
        expected={"chunk_id","text"} if job["kind"]=="document" else {job["id_field"],"text","language","split"}|({"original_question_id"} if job["id_field"]=="variant_id" else set())
        require(all(set(r)==expected for r in records),"Unexpected input field")
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=DEFAULT)
    parser.add_argument("--runtime-config",type=Path,default=ROOT/"configs/embedding_runtime.json")
    parser.add_argument("--dry-run",action="store_true")
    parser.add_argument("--validate-only",action="store_true")
    args=parser.parse_args()
    result=validate_package(args.output) if args.validate_only else package(output=args.output,runtime_path=args.runtime_config,dry=args.dry_run)
    print(json.dumps(dict(status=result.get("status","passed"),jobs=len(result.get("jobs",[])),output=str(args.output))))


if __name__=="__main__":
    main()
