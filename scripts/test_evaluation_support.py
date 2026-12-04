"""Temporary research-ineligible fixtures. Never writes inside repository data/artifacts."""
from datetime import datetime,timezone
from pathlib import Path
import shutil
import tempfile

import numpy as np

from build_all_indexes import run as build_indexes
from embedding_io import atomic_json,fingerprint,id_digest,line_bytes,read,rows,sha
from evaluation_inputs import GOLD_FILES,MAPPING_KEYS,SPLITS,digest_bytes,jsonl_bytes,query_projection
from evaluation_protocol import CODE_FILES
from test_indexing_support import fixture_root


def fixture(root,count=13):
    root=Path(root).resolve()
    assert root.is_relative_to(Path(tempfile.gettempdir()).resolve())
    import faiss
    faiss.omp_set_num_threads(1)
    datasets,config=fixture_root(root,count)
    repository=Path(__file__).resolve().parents[1]
    for relative in ["scripts/"+s for s in CODE_FILES]+["requirements-evaluation.txt","notebooks/evaluate_retrieval.ipynb"]:
        target=root/relative;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(repository/relative,target)
    release_root=root/"data/evaluation/releases/gold_eval_v1.0"
    gold={}
    primary=[]
    for base in ("dev","test"):
        records=[dict(id=f"{base}_Q{i}",question=f"Fixture question {base} {i}",language="vi" if i==0 else "en",
                      category="fixture_category") for i in range(2)]
        gold[base]=records;primary.extend(records)
        gold[base+"_variants"]=[dict(r,id=r["id"]+"_V1",question_id=r["id"],question=r["question"]+" variant") for r in records]
    hashes={}
    for split in SPLITS:
        relative="data/evaluation/splits/"+GOLD_FILES[split]
        target=release_root/relative;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(jsonl_bytes(gold[split]));hashes[relative]=sha(target)
    gold_path=release_root/"data/evaluation/processed/gold_eval_150.jsonl"
    gold_path.parent.mkdir(parents=True);gold_path.write_bytes(jsonl_bytes(primary))
    gold_sha=sha(gold_path);hashes[gold_path.relative_to(release_root).as_posix()]=gold_sha
    atomic_json(release_root/"release_manifest.json",dict(version="gold_eval_v1.0",status="frozen",
                gold_sha256=gold_sha,files_sha256=hashes))
    shared=[]
    for question in primary:
        shared.append(dict(evidence_id=question["id"]+"_E000",question_id=question["id"],doc_id="VI_ĐOC",
                           source_spans=[dict(char_start=0,char_end=10)],evidence_role="unclassified",status="verified"))
    shared_path=root/"data/evaluation/mappings/shared/evidence_source_spans.jsonl"
    shared_path.parent.mkdir(parents=True);shared_path.write_bytes(jsonl_bytes(shared))
    shared_manifest=shared_path.parent/"source_spans_manifest.json"
    atomic_json(shared_manifest,dict(output_sha256={"evidence_source_spans.jsonl":sha(shared_path)}))
    aggregate=read(root/"data/embeddings/embeddings_manifest.json")
    for split in SPLITS:
        folder=root/"data/embeddings/queries"/split;folder.mkdir(parents=True)
        field="variant_id" if split.endswith("_variants") else "question_id"
        projected=[query_projection(q,split) for q in gold[split]]
        metadata=[dict(row_index=i,**{k:v for k,v in q.items() if k!="text"}) for i,q in enumerate(projected)]
        vectors=np.load(root/"data/embeddings/fixed_512/embeddings.npy")[:len(projected)]
        np.save(folder/"embeddings.npy",vectors,allow_pickle=False)
        (folder/"question_ids.jsonl").write_bytes(jsonl_bytes(metadata))
        source=release_root/"data/evaluation/splits"/GOLD_FILES[split]
        manifest=dict(schema_version="embedding_v1",status="complete",validation_status="passed",kind="query",
                      name=split,source_sha256=sha(source),input_sha256=digest_bytes(jsonl_bytes(projected)),
                      id_field=field,ids_file="question_ids.jsonl",row_count=len(projected),dimension=config["dimension"],
                      storage_dtype="float32",normalization="L2",embedding_config=config,config_fingerprint=fingerprint(config),
                      row_ids_sha256=id_digest(metadata,field),
                      files_sha256={n:sha(folder/n) for n in ("embeddings.npy","question_ids.jsonl")})
        atomic_json(folder/"manifest.json",manifest)
        aggregate["artifacts"].append(dict(name=split,kind="query",path=folder.relative_to(root/"data/embeddings").as_posix(),
                      row_count=len(projected),manifest_sha256=sha(folder/"manifest.json"),files_sha256=manifest["files_sha256"],
                      source_sha256=sha(source),dimension=config["dimension"],id_mapping="question_ids.jsonl",validation_status="passed"))
    aggregate["query_splits"]=list(SPLITS)
    atomic_json(root/"data/embeddings/embeddings_manifest.json",aggregate)
    mapping_entries=[]
    for dataset in datasets:
        name=dataset["name"];folder=root/"data/evaluation/mappings"/("fixed_512_adapter" if name=="fixed_512" else name)
        folder.mkdir(parents=True)
        ids=[r["chunk_id"] for r in rows(root/dataset["chunks_path"])]
        paths={};output_hashes={}
        for split in SPLITS:
            records=[]
            for question in gold[split]:
                original=question.get("question_id",question["id"])
                evidence=dict(evidence_id=original+"_E000",doc_id="VI_ĐOC",
                              source_spans=[dict(char_start=0,char_end=10)],evidence_role="unclassified",
                              matched_chunks=[dict(chunk_id=ids[0],covered_spans=[dict(char_start=0,char_end=6)]),
                                              dict(chunk_id=ids[1],covered_spans=[dict(char_start=4,char_end=10)])])
                record=dict(question_id=original,split=split.split("_")[0],language=question["language"],
                            category=question["category"],relevant_chunk_ids=ids[:2],evidence_mappings=[evidence],
                            answer="Fixture-only answer must not be packaged")
                if split.endswith("_variants"): record["variant_id"]=question["id"]
                records.append(record)
            path=folder/(MAPPING_KEYS[split]+".jsonl");path.write_bytes(jsonl_bytes(records))
            paths[MAPPING_KEYS[split]]=path.relative_to(root).as_posix();output_hashes[path.name]=sha(path)
        manifest=folder/"mapping_manifest.json"
        atomic_json(manifest,dict(output_sha256=output_hashes))
        mapping_entries.append(dict(experiment_id=dataset["experiment_id"],name=name,dataset_sha256=dataset["sha256"],
                  dataset_path=dataset["chunks_path"],chunk_count=dataset["chunk_count"],gold_sha256=gold_sha,
                  validation_status="passed",ready_for_evaluation=True,shared_source_spans_sha256=sha(shared_path),
                  evidence_coverage_definition_version="labeled_source_character_union_v1",
                  manifest_path=manifest.relative_to(root).as_posix(),manifest_sha256=sha(manifest),
                  paths=paths,artifact_sha256=output_hashes))
    atomic_json(root/"data/evaluation/mappings/mappings_manifest.json",dict(schema_version="all_evidence_v1",
             ready_for_task03=True,gold_version="gold_eval_v1.0",gold_checksum=gold_sha,evidence_count=len(shared),
             shared_manifest_path=shared_manifest.relative_to(root).as_posix(),shared_manifest_sha256=sha(shared_manifest),
             mappings=mapping_entries))
    build_indexes(root)
    return root


def fixture_approval(root):
    """Simulate a human edit only inside a disposable, explicitly fixture-encoder dataset."""
    root=Path(root).resolve()
    assert root.is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert read(root/"configs/embedding_runtime.json")["embedding"]["model"]=="fixture_encoder"
    from prepare_evaluation_freeze import run
    result=run(root)
    manifest=read(result["output"])
    manifest["status"]="approved"
    manifest["approval"]=dict(approved_by="FIXTURE ONLY — simulated human review",
             approved_at_utc=datetime.now(timezone.utc).isoformat(),payload_sha256=manifest["payload_sha256"])
    path=root/"artifacts/evaluation_freeze/freeze_manifest.approved.json"
    atomic_json(path,manifest)
    return path


def reseal_query(root,split,change):
    """Reseal intentionally malformed fixture semantics so validation goes beyond hashes."""
    folder=Path(root)/"data/embeddings/queries"/split
    manifest=read(folder/"manifest.json")
    change(folder,manifest)
    manifest["files_sha256"]={n:sha(folder/n) for n in ("embeddings.npy","question_ids.jsonl")}
    atomic_json(folder/"manifest.json",manifest)
    path=Path(root)/"data/embeddings/embeddings_manifest.json";aggregate=read(path)
    entry=next(a for a in aggregate["artifacts"] if a["kind"]=="query" and a["name"]==split)
    entry["manifest_sha256"]=sha(folder/"manifest.json");entry["files_sha256"]=manifest["files_sha256"]
    atomic_json(path,aggregate)
    # Preserve the fixture's otherwise valid TASK-04 aggregate binding to its embedding catalog.
    index_path=Path(root)/"data/indexes/indexes_manifest.json";indexes=read(index_path)
    indexes["input_provenance"]["embeddings_manifest_sha256"]=sha(path)
    atomic_json(index_path,indexes)


def reseal_mapping(root,change,method_index=0,split="dev"):
    path=Path(root)/"data/evaluation/mappings/mappings_manifest.json";catalog=read(path)
    entry=catalog["mappings"][method_index]
    source=Path(root)/entry["paths"][MAPPING_KEYS[split]]
    records=list(rows(source));change(records);source.write_bytes(jsonl_bytes(records))
    entry["artifact_sha256"][source.name]=sha(source)
    manifest_path=Path(root)/entry["manifest_path"];manifest=read(manifest_path)
    manifest["output_sha256"]=entry["artifact_sha256"];atomic_json(manifest_path,manifest)
    entry["manifest_sha256"]=sha(manifest_path);atomic_json(path,catalog)
