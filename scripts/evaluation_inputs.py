"""Read-only TASK-01..04 preflight and portable retrieval bundle contracts."""
import hashlib
from pathlib import Path

from embedding_io import (fingerprint, line_bytes, read, require, rows, safe_path, sha,
                          validate_artifact, verify_files)
from retrieval_metrics import evidence_coverage, union

SPLITS=("dev","test","dev_variants","test_variants")
GOLD_FILES=dict(dev="dev_30.jsonl",test="test_120.jsonl",
                dev_variants="dev_query_variants.jsonl",test_variants="test_query_variants.jsonl")
MAPPING_KEYS=dict(dev="dev_mapping",test="test_mapping",
                  dev_variants="dev_query_variants_mapping",test_variants="test_query_variants_mapping")


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def jsonl_bytes(records):
    return b"".join(line_bytes(row) for row in records)


def minimal_label(row):
    result={key:row[key] for key in ("question_id","split","language","category","relevant_chunk_ids")}
    if "variant_id" in row:
        result["variant_id"]=row["variant_id"]
    result["evidence_mappings"]=[
        dict(evidence_id=e["evidence_id"],doc_id=e["doc_id"],source_spans=e["source_spans"],
             evidence_role=e.get("evidence_role","unclassified"),
             matched_chunks=[dict(chunk_id=c["chunk_id"],covered_spans=c["covered_spans"]) for c in e["matched_chunks"]])
        for e in row["evidence_mappings"]]
    return result


def validate_label(row,valid_ids,split):
    require(row["split"]==split and row["language"] and row["category"],"Mapping split/metadata differs")
    relevant=row["relevant_chunk_ids"]
    require(relevant and len(set(relevant))==len(relevant) and set(relevant)<=valid_ids,
            "Missing, duplicate or unknown relevant Chunk ID")
    matched=set()
    require(row["evidence_mappings"],"No labeled source evidence")
    evidence_ids=[]
    for evidence in row["evidence_mappings"]:
        evidence_ids.append(evidence["evidence_id"])
        target=union(evidence["source_spans"])
        require(target and evidence["doc_id"],"Empty source evidence")
        for c in evidence["matched_chunks"]:
            require(c["chunk_id"] in valid_ids,"Evidence references an unknown Chunk ID")
            spans=union(c["covered_spans"])
            require(spans and all(sum(max(0,min(b,d)-max(a,s)) for s,d in target)==b-a for a,b in spans),
                    "Covered spans escape their labeled source evidence")
            matched.add(c["chunk_id"])
    require(len(evidence_ids)==len(set(evidence_ids)),"Duplicate Evidence ID")
    require(matched==set(relevant),"Relevance and evidence mappings differ")
    require(abs(evidence_coverage(row,relevant)-1)<1e-12,"Mapping source coverage is incomplete")


def query_projection(gold,split):
    variant=split.endswith("_variants")
    base=split.split("_")[0]
    if variant:
        return dict(variant_id=gold["id"],original_question_id=gold["question_id"],
                    text=gold["question"],language=gold["language"],split=base)
    return dict(question_id=gold["id"],text=gold["question"],language=gold["language"],split=base)


def discover_local(root):
    # Imported only by lead/local workflows. Member packages never require source document vectors.
    from build_all_indexes import discover_inputs
    from vector_indexing import INDEX_CONFIG, validate_index
    root=Path(root).resolve()
    documents,provenance=discover_inputs(root)
    index_root=root/"data/indexes"
    aggregate_path=index_root/"indexes_manifest.json"
    catalog=read(aggregate_path)
    require(catalog["schema_version"]=="faiss_indexes_v1" and catalog["status"]=="complete" and
            catalog["ready_for_retrieval"] is True and catalog["input_provenance"]==provenance and
            catalog["index_config"]==INDEX_CONFIG,"All five validated TASK-04 indexes are required")
    entries=catalog["indexes"]
    require(len(entries)==5 and len({i["name"] for i in entries})==5,"Incomplete/duplicate index catalog")
    by_name={i["name"]:i for i in entries}
    mapping_path=root/"data/evaluation/mappings/mappings_manifest.json"
    mappings=read(mapping_path)
    require(mappings["schema_version"]=="all_evidence_v1" and mappings["ready_for_task03"] is True,
            "Evidence mapping catalog is not ready")
    require(len(mappings["mappings"])==5 and len({m["name"] for m in mappings["mappings"]})==5,
            "Expected five evidence mappings")
    maps={m["name"]:m for m in mappings["mappings"]}
    release_root=root/"data/evaluation/releases"/mappings["gold_version"]
    release_path=release_root/"release_manifest.json"
    release=read(release_path)
    require(release["status"]=="frozen" and release["gold_sha256"]==mappings["gold_checksum"],
            "Frozen Gold release differs")
    verify_files(release_root,release["files_sha256"])
    shared_manifest=safe_path(root,mappings["shared_manifest_path"])
    require(sha(shared_manifest)==mappings["shared_manifest_sha256"],"Shared source manifest differs")
    shared_meta=read(shared_manifest)
    verify_files(shared_manifest.parent,shared_meta["output_sha256"])
    shared_path=shared_manifest.parent/"evidence_source_spans.jsonl"
    shared_rows=list(rows(shared_path))
    shared={r["evidence_id"]:r for r in shared_rows}
    require(len(shared)==len(shared_rows)==mappings["evidence_count"] and
            all(r["status"]=="verified" for r in shared_rows),"Shared evidence is not verified/unique")
    gold={s:list(rows(release_root/"data/evaluation/splits"/GOLD_FILES[s])) for s in SPLITS}
    for split in ("dev","test"):
        ids=[r["id"] for r in gold[split]]
        require(ids and len(set(ids))==len(ids),"Invalid Gold Question IDs")
        variants=gold[split+"_variants"]
        require(variants and all(r["question_id"] in set(ids) for r in variants),"Variant crosses Dev/Test split")
    require(not {r["id"] for r in gold["dev"]}&{r["id"] for r in gold["test"]},"Dev/Test overlap")
    embedding_root=root/"data/embeddings"
    embedding_aggregate=read(embedding_root/"embeddings_manifest.json")
    queries=[a for a in embedding_aggregate["artifacts"] if a["kind"]=="query"]
    require(len(queries)==4 and {q["name"] for q in queries}==set(SPLITS),"All four query embedding artifacts required")
    config=documents[0]["config"]
    query_specs={}
    for entry in queries:
        split=entry["name"]
        folder=safe_path(embedding_root,entry["path"])
        require(sha(folder/"manifest.json")==entry["manifest_sha256"],"Query manifest checksum differs")
        projected=[query_projection(r,split) for r in gold[split]]
        field="variant_id" if split.endswith("_variants") else "question_id"
        source=release_root/"data/evaluation/splits"/GOLD_FILES[split]
        header=read(folder/"manifest.json")
        require(header["ids_file"]=="question_ids.jsonl" and
                set(header["files_sha256"])=={"embeddings.npy","question_ids.jsonl"},"Query file contract differs")
        job=dict(kind="query",source_sha256=sha(source),input_sha256=digest_bytes(jsonl_bytes(projected)),
                 row_count=len(projected),id_field=field)
        manifest=validate_artifact(folder,job,config)
        require(manifest["name"]==split and manifest["dimension"]==config["dimension"] and
                manifest["storage_dtype"]=="float32" and manifest["normalization"]=="L2" and
                manifest["ids_file"]=="question_ids.jsonl","Query vector contract differs")
        metadata=list(rows(folder/manifest["ids_file"]))
        expected=[{k:v for k,v in r.items() if k!="text"} for r in projected]
        require(metadata==[dict(row_index=i,**r) for i,r in enumerate(expected)],"Query ID order/metadata differs")
        require(entry["row_count"]==len(projected) and entry["source_sha256"]==sha(source) and
                entry["files_sha256"]==manifest["files_sha256"] and entry["dimension"]==config["dimension"] and
                entry["id_mapping"]==manifest["ids_file"] and entry["validation_status"]=="passed",
                "Query catalog contract differs")
        query_specs[split]=dict(path=folder.relative_to(root).as_posix(),manifest_sha256=sha(folder/"manifest.json"),
                               row_count=len(projected),id_field=field,source_sha256=sha(source))
    methods=[]
    for item in documents:
        dataset=item["dataset"];name=dataset["name"];entry=by_name[name]
        require(entry["experiment_id"]==dataset["experiment_id"] and entry["validation_status"]=="passed" and
                entry["vector_count"]==dataset["chunk_count"] and entry["dimension"]==config["dimension"],
                "Index catalog entry differs")
        folder=safe_path(index_root,entry["index_manifest_path"]).parent
        require(entry["index_path"]==(folder/"index.faiss").relative_to(index_root).as_posix() and
                entry["ids_path"]==(folder/"chunk_ids.jsonl").relative_to(index_root).as_posix() and
                sha(folder/"index_manifest.json")==entry["index_manifest_sha256"],"Index path/hash differs")
        manifest,_=validate_index(folder,item)
        require(entry["files_sha256"]==manifest["files_sha256"],"Index aggregate checksums differ")
        ids={r["chunk_id"] for r in rows(folder/"chunk_ids.jsonl")}
        mapping=maps[name]
        require(mapping["experiment_id"]==dataset["experiment_id"] and mapping["dataset_sha256"]==dataset["sha256"] and
                mapping["dataset_path"]==dataset["chunks_path"] and mapping["chunk_count"]==len(ids) and
                mapping["gold_sha256"]==mappings["gold_checksum"] and mapping["validation_status"]=="passed" and
                mapping["ready_for_evaluation"] is True and mapping["shared_source_spans_sha256"]==sha(shared_path) and
                mapping["evidence_coverage_definition_version"]=="labeled_source_character_union_v1",
                "Mapping provenance differs")
        mapping_manifest=safe_path(root,mapping["manifest_path"])
        require(sha(mapping_manifest)==mapping["manifest_sha256"],"Mapping manifest changed")
        mapping_meta=read(mapping_manifest)
        require(mapping_meta["output_sha256"]==mapping["artifact_sha256"],"Mapping checksum catalog differs")
        verify_files(mapping_manifest.parent,mapping["artifact_sha256"])
        labels={}
        for split in SPLITS:
            source=safe_path(root,mapping["paths"][MAPPING_KEYS[split]])
            require(sha(source)==mapping["artifact_sha256"][source.name],"Mapping path differs from manifest")
            records=[minimal_label(r) for r in rows(source)]
            field=query_specs[split]["id_field"]
            require([r[field] for r in records]==[r["id"] for r in gold[split]],"Mapping/Gold row IDs differ")
            for record in records:
                validate_label(record,ids,split.split("_")[0])
                for evidence in record["evidence_mappings"]:
                    original=shared[evidence["evidence_id"]]
                    require(original["question_id"]==record["question_id"] and
                            all(evidence[k]==original[k] for k in ("doc_id","source_spans","evidence_role")),
                            "Mapping/shared evidence coordinates differ")
            labels[split]=dict(path=f"labels/{name}/{split}.jsonl",sha256=digest_bytes(jsonl_bytes(records)),
                               source_path=source.relative_to(root).as_posix(),source_sha256=sha(source),row_count=len(records))
        # Variants inherit exactly the same labels as the corresponding primary query.
        for split in ("dev","test"):
            primaries={r["question_id"]:minimal_label(r) for r in rows(safe_path(root,labels[split]["source_path"]))}
            for variant in rows(safe_path(root,labels[split+"_variants"]["source_path"])):
                label=minimal_label(variant);primary=primaries[label["question_id"]]
                require(all(label[k]==primary[k] for k in ("relevant_chunk_ids","evidence_mappings","category")),
                        "Variant relevance differs from its primary query")
        methods.append(dict(experiment_id=dataset["experiment_id"],name=name,member=f"member_{len(methods)+1:02d}",
                            index_path=folder.relative_to(root).as_posix(),index_manifest_sha256=sha(folder/"index_manifest.json"),
                            files_sha256=manifest["files_sha256"],vector_count=len(ids),dimension=config["dimension"],labels=labels))
    return dict(schema_version="retrieval_bundle_v1",research_eligible=config["model"]=="Qwen/Qwen3-Embedding-0.6B",
                embedding_config=config,queries=query_specs,methods=methods,
                provenance=dict(index_input=provenance,indexes_manifest_sha256=sha(aggregate_path),
                                mappings_manifest_sha256=sha(mapping_path),release_manifest_sha256=sha(release_path),
                                gold_sha256=mappings["gold_checksum"],shared_source_spans_sha256=sha(shared_path)))


def load_labels(root,spec,packaged=False):
    path=safe_path(root,spec["path"] if packaged else spec["source_path"])
    if packaged:
        require(sha(path)==spec["sha256"],"Packaged labels changed")
        result=list(rows(path))
    else:
        require(sha(path)==spec["source_sha256"],"Source mapping changed")
        result=[minimal_label(r) for r in rows(path)]
    require(len(result)==spec["row_count"] and digest_bytes(jsonl_bytes(result))==spec["sha256"],"Label checksum differs")
    return result


def select_methods(bundle,methods=None):
    known={m["name"] for m in bundle["methods"]}|{m["experiment_id"] for m in bundle["methods"]}
    require(not methods or set(methods)<=known,"Unknown retrieval method")
    return [m for m in bundle["methods"] if not methods or m["name"] in methods or m["experiment_id"] in methods]
