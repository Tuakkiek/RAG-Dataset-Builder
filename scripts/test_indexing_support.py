"""Small normalized vectors used exclusively inside TemporaryDirectory fixtures."""
from pathlib import Path

import numpy as np

from embedding_io import atomic_json, fingerprint, id_digest, line_bytes, rows, sha


def fixture_root(root, count=13, dimension=8):
    root=Path(root)
    embedding_config=dict(model="fixture_encoder",model_revision="a"*40,tokenizer_revision="a"*40,
                         dimension=dimension,normalize=True,storage_dtype="float32",inference_dtype="float16",
                         document_input_field="text",document_prompt="",pooling="last_token",
                         query_prompt="Fixture query prompt")
    specs=[dict(id=f"CH0{i+1}",name=name,method=method) for i,(name,method) in enumerate(
        [("fixed_512","fixed_size"),("fixed_256","fixed_size"),("sliding_512_64","sliding_window"),
         ("recursive_512_64","recursive"),("adaptive_child","adaptive_child")])]
    config=dict(source={"expected_document_count":1},embedding=embedding_config,
                experiments=specs,retrieval=dict(index_type="IndexFlatIP",similarity="cosine"))
    atomic_json(root/"configs/chunking_experiments.json",config)
    atomic_json(root/"configs/embedding_runtime.json",{"embedding":embedding_config})
    datasets=[];artifacts=[]
    for i,spec in enumerate(specs):
        source=root/"data/chunks"/(spec["name"]+".jsonl")
        source.parent.mkdir(parents=True,exist_ok=True)
        records=[dict(chunk_id=f"VI_ĐOC_{i}_C{n:04d}",doc_id="VI_ĐOC",text=f"Nội dung tiếng Việt {n}.") for n in range(count)]
        source.write_bytes(b"".join(line_bytes(r) for r in records))
        projected=b"".join(line_bytes(dict(chunk_id=r["chunk_id"],text=r["text"])) for r in records)
        import hashlib
        input_sha=hashlib.sha256(projected).hexdigest()
        folder=root/"data/embeddings"/spec["name"];folder.mkdir(parents=True)
        vectors=np.random.default_rng(100+i).normal(size=(count,dimension)).astype(np.float32)
        vectors/=np.linalg.norm(vectors,axis=1,keepdims=True)
        np.save(folder/"embeddings.npy",vectors,allow_pickle=False)
        metadata=[dict(row_index=n,chunk_id=r["chunk_id"]) for n,r in enumerate(records)]
        (folder/"chunk_ids.jsonl").write_bytes(b"".join(line_bytes(r) for r in metadata))
        manifest=dict(schema_version="embedding_v1",status="complete",validation_status="passed",kind="document",
                      name=spec["name"],experiment_id=spec["id"],source_sha256=sha(source),input_sha256=input_sha,
                      id_field="chunk_id",ids_file="chunk_ids.jsonl",row_count=count,dimension=dimension,
                      storage_dtype="float32",normalization="L2",embedding_config=embedding_config,
                      config_fingerprint=fingerprint(embedding_config),row_ids_sha256=id_digest(metadata,"chunk_id"),
                      files_sha256={name:sha(folder/name) for name in ("embeddings.npy","chunk_ids.jsonl")})
        atomic_json(folder/"manifest.json",manifest)
        datasets.append(dict(experiment_id=spec["id"],name=spec["name"],config=spec,validation_status="passed",document_count=1,
                             chunks_path=source.relative_to(root).as_posix(),sha256=sha(source),chunk_count=count))
        artifacts.append(dict(name=spec["name"],kind="document",path=spec["name"],row_count=count,
                              source_sha256=sha(source),dimension=dimension,validation_status="passed",
                              manifest_sha256=sha(folder/"manifest.json"),files_sha256=manifest["files_sha256"],id_mapping="chunk_ids.jsonl"))
    atomic_json(root/"data/chunking_baselines/datasets_manifest.json",
                dict(config_sha256=sha(root/"configs/chunking_experiments.json"),datasets=datasets))
    atomic_json(root/"data/embeddings/embeddings_manifest.json",
                dict(schema_version="embedding_v1",validation_status="passed",document_count=5,embedding_config=embedding_config,
                     config_fingerprint=fingerprint(embedding_config),artifacts=artifacts,ready_for_task04=True))
    return datasets,embedding_config


def rewrite_embedding_manifest(folder, change=None):
    """Update fixture checksums after an intentional semantic corruption."""
    from embedding_io import read
    folder=Path(folder)
    manifest=read(folder/"manifest.json")
    if change:
        change(manifest)
    manifest["files_sha256"]={name:sha(folder/name) for name in ("embeddings.npy","chunk_ids.jsonl")}
    atomic_json(folder/"manifest.json",manifest)
    return manifest
