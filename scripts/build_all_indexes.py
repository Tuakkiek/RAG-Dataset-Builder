"""Build or verify five exact FAISS indexes after imported Document Embeddings are complete."""
import argparse
from pathlib import Path
import time

from embedding_io import atomic_json, exclusive_lock, fingerprint, read, require, safe_path, sha
from vector_indexing import INDEX_CONFIG, build_index, validate_input, verify_inputs_unchanged

ROOT=Path(__file__).resolve().parents[1]


def discover_inputs(root, embeddings_dir=None):
    root=Path(root).resolve()
    embeddings=Path(embeddings_dir or root/"data/embeddings").resolve()
    config_path=root/"configs/chunking_experiments.json"
    catalog_path=root/"data/chunking_baselines/datasets_manifest.json"
    config,catalog=read(config_path),read(catalog_path)
    require(catalog["config_sha256"]==sha(config_path),"Chunking config/catalog checksum mismatch")
    require(config["retrieval"]["index_type"]=="IndexFlatIP" and config["retrieval"]["similarity"]=="cosine",
            "Expected IndexFlatIP/cosine experiment")
    expected={s["id"]:s for s in config["experiments"]}
    datasets=catalog["datasets"]
    require(len(expected)==len(datasets)==5 and {d["experiment_id"] for d in datasets}==set(expected),"Expected all five datasets")
    aggregate_path=embeddings/"embeddings_manifest.json"
    if not aggregate_path.is_file():
        raise FileNotFoundError("full_indexing_pending: import completed TASK-03 artifacts first; missing "+str(aggregate_path))
    aggregate=read(aggregate_path)
    require(aggregate["schema_version"]=="embedding_v1" and aggregate["validation_status"]=="passed" and
            aggregate["document_count"]==5,"Imported document embedding catalog is incomplete")
    embedding_config=aggregate["embedding_config"]
    require(aggregate["config_fingerprint"]==fingerprint(embedding_config),"Embedding config fingerprint mismatch")
    require(not embedding_config.get("test_only_mock") and not embedding_config.get("context_enriched"),
            "Mock or context-enriched embeddings are ineligible")
    runtime=read(root/"configs/embedding_runtime.json")["embedding"]
    for key,value in runtime.items():
        require(embedding_config.get(key)==value,f"Embedding runtime setting differs: {key}")
    revision=embedding_config["model_revision"]
    require(len(revision)==40 and all(c in "0123456789abcdef" for c in revision),"Model revision is unresolved")
    for key,value in config["embedding"].items():
        if value is not None:
            require(embedding_config.get(key)==value,f"Central embedding setting differs: {key}")
    documents=[a for a in aggregate["artifacts"] if a["kind"]=="document"]
    require(len(documents)==5 and len({a["name"] for a in documents})==5,"Missing or duplicate document embedding entries")
    require({a["name"] for a in documents}=={s["name"] for s in expected.values()},"Unexpected document embedding names")
    by_name={a["name"]:a for a in documents}
    inputs=[]
    for dataset in datasets:
        spec=expected[dataset["experiment_id"]]
        require(dataset["name"]==spec["name"] and dataset["config"]==spec and dataset["validation_status"]=="passed" and
                dataset["document_count"]==config["source"]["expected_document_count"],"Dataset not validated/configuration differs")
        artifact=by_name[dataset["name"]]
        require(artifact["validation_status"]=="passed" and artifact["row_count"]==dataset["chunk_count"] and
                artifact["source_sha256"]==dataset["sha256"] and artifact["dimension"]==embedding_config["dimension"],
                "Imported embedding entry differs from dataset")
        folder=safe_path(embeddings,artifact["path"])
        require(folder!=embeddings and sha(folder/"manifest.json")==artifact["manifest_sha256"],"Embedding manifest checksum mismatch")
        item=validate_input(folder,dataset,safe_path(root,dataset["chunks_path"]),embedding_config)
        manifest=item["embedding_manifest"]
        require(artifact["files_sha256"]==manifest["files_sha256"] and artifact["id_mapping"]==manifest["ids_file"],
                "Aggregate embedding file contract differs")
        inputs.append(item)
    provenance=dict(config_sha256=sha(config_path),datasets_manifest_sha256=sha(catalog_path),
                    embeddings_manifest_sha256=sha(aggregate_path),model_revision=revision,
                    runtime_config_sha256=sha(root/"configs/embedding_runtime.json"),
                    embedding_config_fingerprint=fingerprint(embedding_config))
    return inputs,provenance


def check_output(root, output, embeddings_dir, inputs):
    require(output!=root and not root.is_relative_to(output),"Output must be a dedicated index directory")
    protected=[root/"data/mineru",root/"data/evaluation",root/"data/chunked",root/"data/chunking_baselines",
               root/"scripts",root/"configs",embeddings_dir]
    for p in protected:
        require(not output.is_relative_to(p) and not p.is_relative_to(output),"Index output overlaps protected inputs")
    if output.exists():
        names={i["dataset"]["name"] for i in inputs}
        allowed=names|{".run.lock","indexes_manifest.json","indexing_summary.json"}
        for p in output.iterdir():
            stage=any(p.name.startswith("."+name+"-indexing-") for name in names)
            require(p.name in allowed or stage,"Output contains unrelated files")
        require(not output.is_symlink(),"Index output symlink is unsupported")


def run(root=ROOT, output_dir=None, embeddings_dir=None, methods=None, batch_size=8192, dry=False, validate_only=False):
    root=Path(root).resolve()
    output=Path(output_dir or root/"data/indexes").resolve()
    embedding_root=Path(embeddings_dir or root/"data/embeddings").resolve()
    require(batch_size>0,"Batch size must be positive")
    try:
        inputs,provenance=discover_inputs(root,embedding_root)
    except FileNotFoundError as exc:
        if dry:
            return dict(implementation_status="implementation_complete",full_indexing_status="full_indexing_pending",
                        input_validation="pending",reason=str(exc),indexes_built=0)
        raise
    known={i["dataset"]["name"] for i in inputs}|{i["dataset"]["experiment_id"] for i in inputs}
    require(not methods or set(methods)<=known,"Unknown index method")
    selected=[i for i in inputs if not methods or i["dataset"]["name"] in methods or i["dataset"]["experiment_id"] in methods]
    check_output(root,output,embedding_root,inputs)
    if dry:
        return dict(implementation_status="implementation_complete",full_indexing_status="full_indexing_pending",
                    input_validation="passed",indexes_built=0,plans=[
                        dict(experiment_id=i["dataset"]["experiment_id"],name=i["dataset"]["name"],
                             vectors=i["embedding_manifest"]["row_count"],dimension=i["embedding_manifest"]["dimension"],
                             action="verify_existing" if (output/i["dataset"]["name"]/"index_manifest.json").exists() else "build")
                        for i in selected])
    results,failures=[],[]
    started=time.perf_counter()
    def process():
        for item in selected:
            name=item["dataset"]["name"]
            try:
                result=build_index(item,output/name,batch_size,validate_only)
                results.append(dict(experiment_id=item["dataset"]["experiment_id"],name=name,
                    build_status=result["build_status"],validation_status=result["validation"]["status"],
                    vector_count=result["manifest"]["input_binding"]["vector_count"],
                    dimension=result["manifest"]["input_binding"]["dimension"],
                    index_path=name+"/index.faiss",ids_path=name+"/chunk_ids.jsonl",
                    index_manifest_path=name+"/index_manifest.json",index_manifest_sha256=sha(output/name/"index_manifest.json"),
                    files_sha256=result["manifest"]["files_sha256"]))
                print(name,result["build_status"],result["validation"]["status"],flush=True)
            except Exception as exc:
                failures.append(dict(name=name,error=type(exc).__name__,message=str(exc)))
                print(name,"failed",str(exc),flush=True)
        for item in inputs:
            verify_inputs_unchanged(item)
        require(sha(root/"configs/chunking_experiments.json")==provenance["config_sha256"] and
                sha(root/"data/chunking_baselines/datasets_manifest.json")==provenance["datasets_manifest_sha256"] and
                sha(root/"configs/embedding_runtime.json")==provenance["runtime_config_sha256"] and
                sha(embedding_root/"embeddings_manifest.json")==provenance["embeddings_manifest_sha256"],
                "Input configuration/catalog changed during indexing")
    if validate_only:
        process()
    else:
        with exclusive_lock(output):
            process()
            # Retain and verify prior selected-method results when updating the catalog.
            completed={r["name"]:r for r in results}
            for item in inputs:
                name=item["dataset"]["name"]
                if name in completed or not (output/name/"index_manifest.json").is_file() or any(f["name"]==name for f in failures):
                    continue
                try:
                    result=build_index(item,output/name,batch_size,validate_only=True)
                    completed[name]=dict(experiment_id=item["dataset"]["experiment_id"],name=name,build_status="reused",
                        validation_status="passed",vector_count=result["manifest"]["input_binding"]["vector_count"],
                        dimension=result["manifest"]["input_binding"]["dimension"],index_path=name+"/index.faiss",
                        ids_path=name+"/chunk_ids.jsonl",index_manifest_path=name+"/index_manifest.json",
                        index_manifest_sha256=sha(output/name/"index_manifest.json"),files_sha256=result["manifest"]["files_sha256"])
                except Exception as exc:
                    failures.append(dict(name=name,error=type(exc).__name__,message=str(exc)))
            entries=[completed.get(i["dataset"]["name"],dict(experiment_id=i["dataset"]["experiment_id"],
                        name=i["dataset"]["name"],validation_status="pending")) for i in inputs]
            status="failed" if failures else "complete" if len(completed)==5 else "partial"
            aggregate=dict(schema_version="faiss_indexes_v1",status=status,index_config=INDEX_CONFIG,input_provenance=provenance,
                           indexes=entries,ready_for_retrieval=len(completed)==5 and not failures)
            atomic_json(output/"indexes_manifest.json",aggregate)
            atomic_json(output/"indexing_summary.json",dict(status=status,results=results,failures=failures,
                        elapsed_seconds=time.perf_counter()-started))
    if validate_only and not methods and not failures:
        aggregate=read(output/"indexes_manifest.json")
        require(aggregate["schema_version"]=="faiss_indexes_v1" and aggregate["status"]=="complete" and
                aggregate["input_provenance"]==provenance and aggregate["index_config"]==INDEX_CONFIG and
                aggregate["ready_for_retrieval"] is True and len(aggregate["indexes"])==5,"Index catalog/provenance differs")
        fields=("experiment_id","name","validation_status","vector_count","dimension","index_path","ids_path",
                "index_manifest_path","index_manifest_sha256","files_sha256")
        expected={r["name"]:{k:r[k] for k in fields} for r in results}
        actual={r["name"]:{k:r[k] for k in fields} for r in aggregate["indexes"]}
        require(actual==expected,"Index catalog checksum/path contract differs")
    require(not failures,"Index build/validation failed; see stdout and indexing_summary.json")
    return dict(implementation_status="implementation_complete",
                full_indexing_status="complete" if len(results)==5 else "partial",
                indexes_built=sum(r["build_status"]=="built" for r in results),validated_indexes=len(results))


def main(single=False):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--output-dir",type=Path)
    parser.add_argument("--embeddings-dir",type=Path)
    parser.add_argument("--methods",nargs="+")
    if single:
        parser.add_argument("--method",required=True)
    parser.add_argument("--batch-size",type=int,default=8192)
    parser.add_argument("--resume",action="store_true",help="Reuse validated indexes and build missing ones (also the default)")
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run",action="store_true")
    modes.add_argument("--validate-only",action="store_true")
    args=parser.parse_args()
    result=run(args.root,args.output_dir,args.embeddings_dir,[args.method] if single else args.methods,
               args.batch_size,args.dry_run,args.validate_only)
    import json
    print(json.dumps(result,ensure_ascii=True))


if __name__=="__main__":
    main()
