"""Private TemporaryDirectory fixtures for version isolation, real FAISS and approval gates."""
from collections import Counter
from contextlib import redirect_stdout
from datetime import datetime,timezone
import io
import json
import shutil
from pathlib import Path
import tempfile
from unittest.mock import patch

import numpy as np

import build_baseline_chunks as baseline
from build_all_indexes import run as build_indexes
from embedding_io import atomic_json,fingerprint,id_digest,read,rows,sha
from evaluation_inputs import jsonl_bytes
from gold_v2_common import paths
import test_evaluation_support as prior


def fixture(root):
    root=Path(root).resolve()
    assert root.is_relative_to(Path(tempfile.gettempdir()).resolve())
    with patch.object(prior,"build_indexes"),redirect_stdout(io.StringIO()):
        prior.fixture(root)
    shutil.copyfile(Path(__file__).resolve().parents[1]/"requirements-embedding.txt",root/"requirements-embedding.txt")
    runtime_path=root/"configs/embedding_runtime.json";runtime=read(runtime_path)
    runtime["execution"]=dict(initial_batch_size=2,minimum_batch_size=1,shard_size=2,num_gpus=2,
                             max_runtime_minutes=10,shutdown_buffer_minutes=1,auto_reduce_batch_size=True)
    atomic_json(runtime_path,runtime)
    source_path="01_fixture/structured_content.json"
    source=root/"data/mineru"/source_path
    source.parent.mkdir(parents=True)
    texts=[r["text"] for r in rows(root/"data/chunks/fixed_512.jsonl")]
    raw=dict(pages=[dict(page_idx=0,blocks=[dict(type="text",content=t) for t in texts])])
    atomic_json(source,raw)
    text,blocks,_=baseline.preprocess(raw)
    assert [b["text"] for b in blocks]==texts
    doc=baseline.document_record("VI_ĐOC","Fixture",source_path,text,blocks,sha(source))
    docs=root/"data/chunking_baselines/fixed_512/documents.jsonl";docs.parent.mkdir(parents=True)
    docs.write_bytes(jsonl_bytes([doc]))
    catalog_path=root/"data/chunking_baselines/datasets_manifest.json";catalog=read(catalog_path)
    embedding_path=root/"data/embeddings/embeddings_manifest.json";aggregate=read(embedding_path)
    mapping_path=root/"data/evaluation/mappings/mappings_manifest.json";mapping=read(mapping_path)
    for dataset in catalog["datasets"]:
        path=root/dataset["chunks_path"];chunks=list(rows(path))
        for n,chunk in enumerate(chunks):
            block=blocks[n];a,b=block["char_start"],block["char_end"]
            chunk.update(source_path=source_path,char_start=a,char_end=b,page_start=0,page_end=0,page_indices=[0],
                         parent_id=f"VI_ĐOC_P{n:04d}",token_count=10,
                         source_blocks=[dict(page_idx=0,source_index=n,type="text",block_char_start=a,block_char_end=b,
                                             char_start=a,char_end=b,chunk_char_start=0,chunk_char_end=b-a)])
        path.write_bytes(jsonl_bytes(chunks));dataset["sha256"]=sha(path)
        folder=root/"data/embeddings"/dataset["name"];manifest=read(folder/"manifest.json")
        manifest["source_sha256"]=sha(path);atomic_json(folder/"manifest.json",manifest)
        entry=next(a for a in aggregate["artifacts"] if a["kind"]=="document" and a["name"]==dataset["name"])
        entry["source_sha256"]=sha(path);entry["manifest_sha256"]=sha(folder/"manifest.json")
        mapped=next(m for m in mapping["mappings"] if m["name"]==dataset["name"]);mapped["dataset_sha256"]=sha(path)
    atomic_json(catalog_path,catalog);atomic_json(embedding_path,aggregate)
    child=list(rows(root/"data/chunks/adaptive_child.jsonl"))
    (root/"data/chunked").mkdir()
    (root/"data/chunked/chunks.jsonl").write_bytes(jsonl_bytes(child))
    parents=[dict(parent_id=c["parent_id"],doc_id=c["doc_id"],child_ids=[c["chunk_id"]]) for c in child]
    (root/"data/chunked/parents.jsonl").write_bytes(jsonl_bytes(parents))
    atomic_json(root/"data/chunked/chunk_stats.json",dict(documents=[dict(doc_id="VI_ĐOC",source_path=source_path)],
                chunks=dict(child_count=len(child),parent_count=len(parents))))
    legacy=root/"data/evaluation/releases/gold_eval_v1.0/data/evaluation/processed/gold_eval_150.jsonl"
    previous=list(rows(legacy))
    for q in previous:q["answer"]="Fixture answer"
    legacy.write_bytes(jsonl_bytes(previous))
    release_path=root/"data/evaluation/releases/gold_eval_v1.0/release_manifest.json";release=read(release_path)
    release["gold_sha256"]=sha(legacy)
    release["files_sha256"][legacy.relative_to(release_path.parent).as_posix()]=sha(legacy)
    atomic_json(release_path,release)
    mapping["gold_checksum"]=sha(legacy)
    for entry in mapping["mappings"]:entry["gold_sha256"]=sha(legacy)
    atomic_json(mapping_path,mapping)
    with redirect_stdout(io.StringIO()):build_indexes(root)
    prior.fixture_approval(root)
    v2=paths(root)["release"];v2.mkdir(parents=True)
    questions=[]
    for i in range(4):
        old=previous[i];source_child=child[i]
        origin="reused_v1" if i<2 else "new_v2" if i==2 else "revised_v1"
        qid=f"GOLD-V2-01-{i+1:03d}"
        question=old["question"] if origin=="reused_v1" else "Changed fixture question "+str(i)
        answer="Fixture answer"
        evidence=dict(doc_id="VI_ĐOC",chunk_id=source_child["chunk_id"],parent_id=source_child["parent_id"],
                      pages=[1],page_start=1,page_end=1,quote=source_child["text"],source_path=source_path,pdf_path=None)
        questions.append(dict(id=qid,question_id=qid,category="01",category_name="01_fixture",split=old["id"].split("_")[0],
            language=old["language"],question=question,query_variants=[question+" rewritten"],answer=answer,
            doc_id="VI_ĐOC",chunk_id=source_child["chunk_id"],parent_id=source_child["parent_id"],source_path=source_path,
            page=1,page_numbering="1-based",evidence=[evidence],relevant_chunk_ids=[source_child["chunk_id"]],
            candidate_equivalent_chunk_ids=[child[9]["chunk_id"]] if i==0 else [],
            gold_mapping_status="provisional_source_labels",annotation_status="needs_independent_review",
            origin=origin,legacy_id=None if origin=="new_v2" else old["id"]))
    questions[1]["relevant_chunk_ids"].append(child[8]["chunk_id"])
    queries=[]
    for q in questions:
        for family,suffix,value in [("primary","-P",q["question"]),("variants","-V1",q["query_variants"][0])]:
            queries.append(dict(query_id=q["id"]+suffix,question_id=q["id"],query_family=family,query=value,
                                **{k:q[k] for k in ("split","language","category","origin")}))
    (v2/"gold_evaluation_v2.jsonl").write_bytes(jsonl_bytes(questions))
    (v2/"gold_mapping.jsonl").write_bytes(jsonl_bytes([
        {k:q[k] for k in ("question_id","relevant_chunk_ids","candidate_equivalent_chunk_ids","gold_mapping_status")} for q in questions]))
    (v2/"queries.jsonl").write_bytes(jsonl_bytes(queries))
    (v2/"review_queue.jsonl").write_bytes(jsonl_bytes([questions[i] for i in (0,1,3)]))
    (v2/"README.md").write_text("Provisional fixture — never research results.",encoding="utf8")
    (v2/"distribution.csv").write_text("category,gold_v2,dev,test\n01,4,2,2\n",encoding="utf8")
    atomic_json(v2/"split_manifest.json",dict(split_seed=20261203,dev_ids=[q["id"] for q in questions if q["split"]=="dev"],
               test_ids=[q["id"] for q in questions if q["split"]=="test"]))
    atomic_json(v2/"validation_summary.json",dict(questions=4,queries=8,
        language=dict(Counter(q["language"] for q in questions)),origin=dict(Counter(q["origin"] for q in questions)),
        split=dict(Counter(q["split"] for q in questions)),unique_docs=1))
    return root


def approve_gold(root):
    root=Path(root).resolve()
    assert root.is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert read(root/"configs/embedding_runtime.json")["embedding"]["model"]=="fixture_encoder"
    from gold_v2_audit import run
    from release_gold_v2 import run as publish
    run(root)
    folder=paths(root)["audit"]
    reviews=list(rows(folder/"human_reviews.template.jsonl"))
    for row in reviews:
        row.update(decision="approved",approved_by="FIXTURE simulated reviewer",
                   approved_at_utc=datetime.now(timezone.utc).isoformat(),question_answer_variant_checked=True,
                   evidence_pages_source_checked=True,evidence_policy="source_character_union",notes="Fixture policy only")
        row["additional_source_label_decisions"]={k:"provenance_only_not_required" for k in row["additional_source_label_decisions"]}
        row["candidate_decisions"]={k:"exclude_from_gold" for k in row["candidate_decisions"]}
    reviews_path=root/"fixture_human_reviews.jsonl";reviews_path.write_bytes(jsonl_bytes(reviews))
    approval=read(folder/"human_approval.template.json")
    approval.update(status="approved",approved_by="FIXTURE ONLY reviewer",approved_at_utc=datetime.now(timezone.utc).isoformat(),
                    review_records_sha256=sha(reviews_path))
    approval_path=root/"fixture_human_approval.json";atomic_json(approval_path,approval)
    publish(root,approval_path,reviews_path)
    return approval_path,reviews_path


def query_run(root):
    assert Path(root).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert read(Path(root)/"configs/embedding_runtime.json")["embedding"]["model"]=="fixture_encoder"
    from prepare_query_embeddings_v2 import config_for,inputs
    release,jobs,contents=inputs(root);config=config_for(root)
    run_root=Path(root)/"fixture_query_run";run_root.mkdir()
    artifacts=[]
    for job in jobs:
        folder=run_root/"queries"/job["name"];folder.mkdir(parents=True)
        records=[json.loads(line) for line in contents[job["name"]].decode().splitlines()]
        metadata=[dict(row_index=i,**{k:v for k,v in r.items() if k!="text"}) for i,r in enumerate(records)]
        matrix=np.load(Path(root)/"data/embeddings/fixed_512/embeddings.npy")[:len(records)]
        np.save(folder/"embeddings.npy",matrix,allow_pickle=False)
        (folder/"question_ids.jsonl").write_bytes(jsonl_bytes(metadata))
        manifest=dict(schema_version="embedding_v1",status="complete",validation_status="passed",name=job["name"],kind="query",
                source_sha256=job["source_sha256"],input_sha256=job["input_sha256"],row_count=len(records),
                id_field=job["id_field"],ids_file="question_ids.jsonl",row_ids_sha256=job["row_ids_sha256"],
                dimension=config["dimension"],storage_dtype="float32",normalization="L2",embedding_config=config,
                config_fingerprint=fingerprint(config),files_sha256={n:sha(folder/n) for n in ("embeddings.npy","question_ids.jsonl")})
        atomic_json(folder/"manifest.json",manifest)
        artifacts.append(dict(name=job["name"],kind="query",path=folder.relative_to(run_root).as_posix(),manifest=manifest))
    atomic_json(run_root/"run_manifest.json",dict(schema_version="embedding_run_v1",status="complete",pilot=False,
                embedding_config=config,jobs=jobs,artifacts=artifacts))
    return run_root


def ready(root):
    assert Path(root).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve())
    approve_gold(root)
    from map_gold_v2 import run as mapping
    from prepare_query_embeddings_v2 import import_run
    mapping(root)
    import_run(root,query_run(root))
    return root


def approve_freeze(root):
    assert Path(root).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert read(Path(root)/"configs/embedding_runtime.json")["embedding"]["model"]=="fixture_encoder"
    from prepare_evaluation_freeze_v2 import run
    result=run(root)
    value=read(result["output"]);value["status"]="approved"
    value["approval"]=dict(approved_by="FIXTURE ONLY simulated lead",approved_at_utc=datetime.now(timezone.utc).isoformat(),
                           payload_sha256=value["payload_sha256"])
    target=paths(root)["freeze"]/"freeze_manifest.approved.json";atomic_json(target,value)
    return target
