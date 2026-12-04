"""Validated CPU IndexFlatIP construction and serialization over imported embeddings."""
from itertools import zip_longest
import hashlib
from pathlib import Path
import shutil
import tempfile
import time

import numpy as np

from embedding_io import atomic_json, fingerprint, line_bytes, read, require, rows, sha, validate_artifact, vector_check

SCHEMA="faiss_index_v1"
INDEX_CONFIG=dict(index_type="IndexFlatIP",metric="inner_product",similarity="cosine",normalize_on_add=False,
                  vector_dtype="float32",id_policy="implicit_zero_based_embedding_row")
SEARCH_ATOL=1e-5


def faiss_module():
    try:
        import faiss
    except ImportError as exc:
        raise RuntimeError("Install requirements-indexing.txt before building or validating an index") from exc
    return faiss


def validate_input(embedding_dir, dataset, source_path, config):
    """Check TASK-03's complete artifact and its exact TASK-01 source derivation."""
    embedding_dir,source_path=Path(embedding_dir).resolve(),Path(source_path).resolve()
    header=read(embedding_dir/"manifest.json")
    require(not header.get("context_enriched") and not config.get("context_enriched") and
            not config.get("test_only_mock"),"Legacy context-enriched or mock embeddings are ineligible")
    require(header["kind"]=="document" and header["id_field"]=="chunk_id","Expected document Chunk embeddings")
    require(header["name"]==dataset["name"] and header["experiment_id"]==dataset["experiment_id"],"Embedding dataset identity differs")
    require(header["dimension"]==config["dimension"] and header["storage_dtype"]=="float32" and
            header["normalization"]=="L2","Embedding dimension/storage/normalization differs")
    require(config["normalize"] is True and config["document_input_field"]=="text" and config["document_prompt"]=="",
            "Expected normalized text-only Document Embeddings")
    require(header["row_count"]==dataset["chunk_count"]>0 and header["source_sha256"]==dataset["sha256"],
            "Embedding source count/checksum differs")
    ids_file=header["ids_file"]
    require(Path(ids_file).name==ids_file and set(header["files_sha256"])=={"embeddings.npy",ids_file},
            "Embedding artifact checksum contract differs")
    require(sha(source_path)==dataset["sha256"],"Chunk dataset checksum mismatch")
    manifest=validate_artifact(embedding_dir,config=config)
    projection=hashlib.sha256()
    sentinel=object()
    count=0
    for source,metadata in zip_longest(rows(source_path),rows(embedding_dir/ids_file),fillvalue=sentinel):
        require(source is not sentinel and metadata is not sentinel,"Source/embedding row count differs")
        require(type(metadata["row_index"]) is int and metadata["row_index"]==count and
                metadata["chunk_id"]==source["chunk_id"],"Chunk ID order differs from source")
        require(isinstance(source["text"],str) and source["text"],"Invalid source text")
        require(not metadata.get("context_enriched"),"Context-enriched row metadata is ineligible")
        projection.update(line_bytes(dict(chunk_id=source["chunk_id"],text=source["text"])))
        count+=1
    require(count==manifest["row_count"] and projection.hexdigest()==manifest["input_sha256"],"Document input text/checksum differs")
    return dict(dataset=dataset,embedding_dir=embedding_dir,source_path=source_path,embedding_manifest=manifest,
                embedding_manifest_sha256=sha(embedding_dir/"manifest.json"),config=config)


def binding(inputs):
    manifest=inputs["embedding_manifest"]
    return dict(experiment_id=inputs["dataset"]["experiment_id"],name=inputs["dataset"]["name"],
                source_sha256=manifest["source_sha256"],embedding_manifest_sha256=inputs["embedding_manifest_sha256"],
                embeddings_sha256=manifest["files_sha256"]["embeddings.npy"],input_sha256=manifest["input_sha256"],
                ids_sha256=manifest["files_sha256"][manifest["ids_file"]],row_ids_sha256=manifest["row_ids_sha256"],
                config_fingerprint=manifest["config_fingerprint"],dimension=manifest["dimension"],
                vector_count=manifest["row_count"],index_config=INDEX_CONFIG)


def verify_inputs_unchanged(inputs):
    folder=inputs["embedding_dir"]
    manifest=inputs["embedding_manifest"]
    require(sha(folder/"manifest.json")==inputs["embedding_manifest_sha256"],"Embedding manifest changed during indexing")
    require(sha(inputs["source_path"])==manifest["source_sha256"],"Chunk source changed during indexing")
    for name,h in manifest["files_sha256"].items():
        require(sha(folder/name)==h,"Embedding artifact changed during indexing: "+name)


def write_index(index, path):
    """Python IO callbacks support Unicode filesystem paths and stream the index."""
    faiss=faiss_module()
    with Path(path).open("xb") as stream:
        faiss.write_index(index,faiss.PyCallbackIOWriter(stream.write))
        stream.flush()
        import os
        os.fsync(stream.fileno())


def read_index(path):
    faiss=faiss_module()
    with Path(path).open("rb") as stream:
        return faiss.read_index(faiss.PyCallbackIOReader(stream.read))


def validate_index(folder, inputs, batch_size=8192, staged=False):
    require(batch_size>0,"Validation batch size must be positive")
    folder=Path(folder)
    manifest=read(folder/"index_manifest.json")
    expected=binding(inputs)
    require(manifest["schema_version"]==SCHEMA and manifest["status"]=="complete" and
            manifest["validation_status"]==("pending" if staged else "passed"),"Index incomplete")
    require(manifest["input_binding"]==expected and manifest["input_fingerprint"]==fingerprint(expected),
            "Index input/configuration fingerprint differs")
    require(manifest["embedding_config"]==inputs["config"],"Index embedding configuration differs")
    require(set(manifest["files_sha256"])=={"index.faiss","chunk_ids.jsonl"},"Index output file contract differs")
    # Check integrity before invoking the native FAISS reader.
    for name,h in manifest["files_sha256"].items():
        require(sha(folder/name)==h,"Index artifact checksum mismatch: "+name)
    require(sha(folder/"chunk_ids.jsonl")==expected["ids_sha256"],"Index ID mapping differs from embeddings")
    faiss=faiss_module()
    index=read_index(folder/"index.faiss")
    require(isinstance(index,faiss.IndexFlatIP) and index.metric_type==faiss.METRIC_INNER_PRODUCT and index.is_trained,
            "Expected trained IndexFlatIP")
    require(index.d==expected["dimension"] and index.ntotal==expected["vector_count"],"Index dimension/vector count differs")
    vectors=np.load(inputs["embedding_dir"]/"embeddings.npy",mmap_mode="r",allow_pickle=False)
    for start in range(0,len(vectors),batch_size):
        end=min(start+batch_size,len(vectors))
        reconstructed=index.reconstruct_n(start,end-start)
        require(np.array_equal(reconstructed,vectors[start:end]),f"Index vector/row order differs at {start}")
    # Fixed structural smoke probes use document vectors only.
    sample=np.unique(np.linspace(0,len(vectors)-1,min(3,len(vectors)),dtype=int))
    queries=np.ascontiguousarray(vectors[sample])
    k=min(10,len(vectors))
    distances,ids=index.search(queries,k)
    for q,scores,labels in zip(queries,distances,ids,strict=True):
        expected_scores=np.asarray(vectors@q,dtype=np.float32)
        best=np.sort(expected_scores)[-k:][::-1]
        require((labels>=0).all() and (labels<len(vectors)).all(),"Invalid FAISS result row")
        require(len(set(map(int,labels)))==k,"Duplicate search result row")
        require(np.allclose(scores,expected_scores[labels],atol=SEARCH_ATOL,rtol=0) and
                np.allclose(scores,best,atol=SEARCH_ATOL,rtol=0),"FlatIP search differs from NumPy")
    verify_inputs_unchanged(inputs)
    return manifest,dict(status="passed",vector_count=index.ntotal,dimension=index.d,
                         all_vectors_reconstructed_exactly=True,row_order_preserved=True,search_smoke_probes=len(sample),
                         search_score_atol=SEARCH_ATOL,checksums_verified=True)


def build_index(inputs, output, batch_size=8192, validate_only=False):
    require(batch_size>0,"Index batch size must be positive")
    output=Path(output).resolve()
    require(not output.is_relative_to(inputs["embedding_dir"]) and
            not inputs["embedding_dir"].is_relative_to(output),"Index output overlaps embedding input")
    if output.exists():
        require((output/"index_manifest.json").is_file(),"Incomplete output preserved; choose a new output directory")
        manifest,validation=validate_index(output,inputs,batch_size)
        return dict(manifest=manifest,validation=validation,build_status="reused",output=output)
    require(not validate_only,"Index missing: "+str(output))
    faiss=faiss_module()
    output.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix="."+output.name+"-indexing-",dir=output.parent))
    started=time.perf_counter()
    try:
        source=inputs["embedding_dir"]/"embeddings.npy"
        vectors=np.load(source,mmap_mode="r",allow_pickle=False)
        index=faiss.IndexFlatIP(inputs["config"]["dimension"])
        for start in range(0,len(vectors),batch_size):
            batch=np.ascontiguousarray(vectors[start:start+batch_size])
            vector_check(batch,index.d)
            index.add(batch)
        require(index.ntotal==len(vectors),"Missing indexed rows")
        write_index(index,stage/"index.faiss")
        del index
        shutil.copyfile(inputs["embedding_dir"]/inputs["embedding_manifest"]["ids_file"],stage/"chunk_ids.jsonl")
        info=binding(inputs)
        manifest=dict(schema_version=SCHEMA,status="complete",validation_status="pending",
                      input_binding=info,input_fingerprint=fingerprint(info),embedding_config=inputs["config"],
                      files_sha256={name:sha(stage/name) for name in ("index.faiss","chunk_ids.jsonl")},
                      runtime=dict(faiss=faiss.__version__,numpy=np.__version__,engine_sha256=sha(Path(__file__))),
                      build_seconds=time.perf_counter()-started)
        atomic_json(stage/"index_manifest.json",manifest)
        _,validation=validate_index(stage,inputs,batch_size,staged=True)
        manifest.update(validation_status="passed",validation=validation)
        atomic_json(stage/"index_manifest.json",manifest)
        for attempt in range(16):
            try:
                stage.rename(output)
                break
            except PermissionError:
                if output.exists() or attempt==15:
                    raise
                time.sleep(min(3,.25*(attempt+1)))
        return dict(manifest=manifest,validation=validation,build_status="built",output=output)
    except Exception as exc:
        atomic_json(stage/"failure.json",dict(status="failed",error=type(exc).__name__,message=str(exc)))
        raise
