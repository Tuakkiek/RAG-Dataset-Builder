"""Gold-version compatibility binding: reuse fully validated V1 document vectors and native indexes."""
from pathlib import Path

from embedding_io import fingerprint,read,require,rows,safe_path,sha,verify_files
from evaluation_inputs import SPLITS,digest_bytes,discover_local,jsonl_bytes,minimal_label,validate_label
from evaluation_protocol import PROTOCOL,approved_manifest,payload
from gold_v2_common import (SUBGROUP_PLAN,VERSION,approved_release,ensure_v1_code_unchanged,migration_hashes,paths)
from prepare_query_embeddings_v2 import config_for,inputs,verify_query


def discover(root):
    root=Path(root).resolve()
    release=approved_release(root)
    v1_freeze_sha=ensure_v1_code_unchanged(root)
    # This validates all unchanged source Chunk/Embedding/Index contracts, including complete
    # vector reconstruction. No Gold V1 binding is bypassed or changed.
    base=discover_local(root)
    from vector_indexing import faiss_module
    require(faiss_module().__version__==PROTOCOL["faiss_version"],"Frozen FAISS CPU version differs")
    mapping_root=paths(root)["mappings"];mapping=read(mapping_root/"mappings_manifest.json")
    release_sha=sha(paths(root)["release"]/"release_manifest.json")
    require(mapping["schema_version"]=="gold_mappings_v2" and mapping["version"]==VERSION and
            mapping["status"]=="complete" and mapping["ready_for_evaluation"] is True and
            mapping["release_manifest_sha256"]==release_sha and
            mapping["source_fingerprint"]==release["source_fingerprint"],"V2 Mapping is provisional/stale or belongs to another Gold")
    verify_files(mapping_root,mapping["files_sha256"])
    query_root=paths(root)["queries"];queries=read(query_root/"queries_manifest.json")
    config=config_for(root)
    require(queries["schema_version"]=="query_embeddings_v2" and queries["version"]==VERSION and
            queries["status"]=="complete" and queries["gold_release_manifest_sha256"]==release_sha and
            queries["embedding_config"]==config and queries["config_fingerprint"]==fingerprint(config),
            "V2 Query Embedding catalog differs")
    _,jobs,contents=inputs(root)
    require(len(queries["artifacts"])==4 and {q["name"] for q in queries["artifacts"]}==set(SPLITS),
            "All four V2 Query Embedding artifacts are required")
    specs={}
    import json
    for job in jobs:
        entry=next(a for a in queries["artifacts"] if a["name"]==job["name"])
        folder=safe_path(query_root,entry["path"])
        require(sha(folder/"manifest.json")==entry["manifest_sha256"],"V2 Query manifest differs")
        projected=[json.loads(line) for line in contents[job["name"]].decode().splitlines()]
        manifest=verify_query(folder,job,projected,config)
        require(entry["row_count"]==job["row_count"] and entry["files_sha256"]==manifest["files_sha256"],
                "V2 Query aggregate differs")
        specs[job["name"]]=dict(path=folder.relative_to(root).as_posix(),manifest_sha256=entry["manifest_sha256"],
                               row_count=job["row_count"],id_field=job["id_field"],source_sha256=job["source_sha256"])
    require(queries["query_count"]==sum(j["row_count"] for j in jobs),"V2 Query count differs")
    require(len(mapping["mappings"])==5 and len({m["name"] for m in mapping["mappings"]})==5,"Five V2 mappings are required")
    mapped={m["name"]:m for m in mapping["mappings"]}
    methods=[]
    gold=list(rows(paths(root)["release"]/"adapter/gold_questions.jsonl"))
    canonical={r["evidence_id"]:r for r in rows(paths(root)["release"]/"adapter/canonical_source_spans.jsonl")}
    question_metadata={q["id"]:{k:q[k] for k in ("origin","legacy_id","split","language","category")} for q in gold}
    for original in base["methods"]:
        method=dict(original);entry=mapped[method["name"]]
        require(entry["experiment_id"]==method["experiment_id"],"V2 method identity differs")
        source_catalog=read(root/"data/chunking_baselines/datasets_manifest.json")
        dataset=next(d for d in source_catalog["datasets"] if d["experiment_id"]==method["experiment_id"])
        require(entry["dataset_sha256"]==dataset["sha256"],"V2 mapping Document Dataset differs")
        labels={}
        valid_ids={r["chunk_id"] for r in rows(root/method["index_path"]/"chunk_ids.jsonl")}
        primary_labels={}
        for split in SPLITS:
            source=safe_path(mapping_root,entry["paths"][split])
            original_rows=list(rows(source))
            require(all(r["gold_version"]==VERSION and r["experiment_id"]==method["experiment_id"] for r in original_rows),
                    "Mapping contains a wrong Gold version or method")
            records=[minimal_label(r) for r in original_rows]
            field=specs[split]["id_field"]
            expected=[json.loads(line)[field] for line in contents[split].decode().splitlines()]
            require([r[field] for r in records]==expected,"V2 Mapping/query ID order differs")
            require(all(r["question_id"] in question_metadata and r["split"]==question_metadata[r["question_id"]]["split"]
                        for r in records),"Gold V1/V2 or split mix detected")
            for record in records:
                validate_label(record,valid_ids,split.split("_")[0])
                for evidence in record["evidence_mappings"]:
                    approved=canonical[evidence["evidence_id"]]
                    require(approved["question_id"]==record["question_id"] and approved["doc_id"]==evidence["doc_id"] and
                            approved["source_spans"]==evidence["source_spans"],"Mapping differs from approved canonical source evidence")
                if not split.endswith("_variants"):primary_labels[record["question_id"]]=record
                else:
                    original=primary_labels[record["question_id"]]
                    require(all(record[k]==original[k] for k in ("relevant_chunk_ids","evidence_mappings")),
                            "V2 variants must inherit primary Gold labels")
            labels[split]=dict(path=f"labels_v2/{method['name']}/{split}.jsonl",sha256=digest_bytes(jsonl_bytes(records)),
                               source_path=source.relative_to(root).as_posix(),source_sha256=sha(source),row_count=len(records))
        method["labels"]=labels;methods.append(method)
    return dict(base,gold_version=VERSION,queries=specs,methods=methods,question_metadata=question_metadata,
                v2_migration_code_sha256=migration_hashes(),v2_analysis_plan=SUBGROUP_PLAN,
                provenance=dict(base["provenance"],v1_freeze_sha256=v1_freeze_sha,
                    v2_release_manifest_sha256=release_sha,v2_mapping_manifest_sha256=sha(mapping_root/"mappings_manifest.json"),
                    v2_query_manifest_sha256=sha(query_root/"queries_manifest.json")))


def verify_freeze(path,bundle):
    require(bundle["gold_version"]==VERSION and bundle["v2_migration_code_sha256"]==migration_hashes() and
            bundle["v2_analysis_plan"]==SUBGROUP_PLAN,"V2 code/subgroup plan changed")
    freeze=approved_manifest(path,payload(bundle))
    require(freeze.get("gold_version")==VERSION,"Gold V1 Freeze cannot authorize V2 Test")
    return freeze
