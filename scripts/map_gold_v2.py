"""Reuse TASK-02 canonical source-span alignment in a separate Gold V2 namespace."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from embedding_io import atomic_json,fingerprint,read,require,rows,safe_path,sha,verify_files
from evaluation_inputs import MAPPING_KEYS,SPLITS,jsonl_bytes,validate_label
from gold_v2_audit import audit
from gold_v2_common import VERSION,approved_release,checked_output,paths,staging


def align_chunks(root,dataset,documents,locations):
    import adaptive_evidence_adapter
    root=Path(root)
    source=safe_path(root,dataset["chunks_path"])
    require(sha(source)==dataset["sha256"],"Document Chunk dataset checksum differs")
    if dataset["experiment_id"]=="CH05":
        needed=defaultdict(set)
        for loc in locations:needed[loc["doc_id"]].update((b["page_idx"],b["source_index"]) for b in loc["source_blocks"])
        candidates=[c for c in rows(source) if c["doc_id"] in needed and
                    needed[c["doc_id"]]&{(b["page_idx"],b["source_index"]) for b in c["source_blocks"]}]
        aligned,report=adaptive_evidence_adapter.build(documents,candidates,{(r["question_id"],r["evidence_index"]):r for r in locations})
        require(not report["unresolved"],"Adaptive Child canonical alignment is unresolved")
        return aligned,report
    grouped=defaultdict(list)
    for chunk in rows(source):
        if chunk["doc_id"] not in documents:continue
        doc=documents[chunk["doc_id"]];a,b=chunk["char_start"],chunk["char_end"]
        require(0<=a<b<=len(doc["text"]) and chunk["text"]==doc["text"][a:b] and
                chunk["source_path"]==doc["source_path"],"Chunk canonical source slice differs")
        grouped[chunk["doc_id"]].append({k:chunk[k] for k in ("chunk_id","doc_id","char_start","char_end","page_indices")})
    return grouped,dict(status="passed")


def compute(root,data):
    import evidence_mapping_engine as engine
    root=Path(root);catalog=read(root/"data/chunking_baselines/datasets_manifest.json")
    require(catalog["config_sha256"]==sha(root/"configs/chunking_experiments.json"),"Chunking config changed")
    require(len(catalog["datasets"])==5,"All five Document Chunk datasets required")
    methods=[]
    for dataset in catalog["datasets"]:
        chunks,alignment=align_chunks(root,dataset,data["documents"],data["locations"])
        valid_ids={c["chunk_id"] for group in chunks.values() for c in group}
        records=[]
        for question in data["gold"]:
            evidence=[]
            for location in data["locations"]:
                if location["question_id"]!=question["id"]:continue
                match=engine.align(location,chunks.get(location["doc_id"],[]))
                require(match["status"]=="complete" and match["coverage"]==1,"V2 evidence mapping is incomplete")
                evidence.append(dict(location,**match))
            record=dict(question_id=question["id"],split=question["split"],language=question["language"],category=question["category"],
                        gold_version=VERSION,experiment_id=dataset["experiment_id"],chunking_method=dataset["name"],
                        origin=question["origin"],legacy_id=question["legacy_id"],evidence_mappings=evidence,
                        relevant_chunk_ids=list(dict.fromkeys(c["chunk_id"] for e in evidence for c in e["matched_chunks"])))
            validate_label(record,valid_ids,question["split"]);records.append(record)
        methods.append(dict(dataset=dataset,records=records,alignment=alignment))
    return methods


def run(root,output=None,preview=False):
    root=Path(root).resolve()
    output=checked_output(root,output or (root/"reports/gold_v2_migration/mapping_preview" if preview else paths(root)["mappings"]),
                          "audit" if preview else "mappings")
    release=None if preview else approved_release(root)
    data=audit(root)
    require(not data["issues"] and len(data["locations"])==sum(len(q["evidence"]) for q in data["gold"]),
            "V2 schema/source evidence must pass audit before mapping")
    if release:
        require(data["locations"]==list(rows(paths(root)["release"]/"adapter/canonical_source_spans.jsonl")),
                "Canonical localization changed since Gold approval")
    methods=compute(root,data)
    if output.exists():
        manifest=read(output/"mappings_manifest.json")
        require(manifest["source_fingerprint"]==data["source_fingerprint"] and manifest["status"]==("provisional_preview" if preview else "complete"),
                "Existing mapping belongs to other inputs/status")
        verify_files(output,manifest["files_sha256"])
        for item in methods:
            require(list(rows(output/item["dataset"]["name"]/"gold_mapping.jsonl"))==item["records"],
                    "Stored V2 primary mapping differs from recomputed source alignment")
        return manifest
    with staging(output) as stage:
        entries=[]
        for item in methods:
            dataset=item["dataset"];name=dataset["name"];folder=stage/name;folder.mkdir()
            primary=item["records"];indexed={r["question_id"]:r for r in primary}
            variants=[dict(indexed[q["question_id"]],variant_id=q["query_id"]) for q in data["queries"] if q["query_family"]=="variants"]
            content=dict(gold_mapping=primary,query_variants_mapping=variants)
            for base in ("dev","test"):
                content[base+"_mapping"]=[r for r in primary if r["split"]==base]
                content[base+"_query_variants_mapping"]=[r for r in variants if r["split"]==base]
            for key,records in content.items():(folder/(key+".jsonl")).write_bytes(jsonl_bytes(records))
            atomic_json(folder/"alignment_validation.json",item["alignment"])
            entries.append(dict(experiment_id=dataset["experiment_id"],name=name,dataset_sha256=dataset["sha256"],
                          paths={split:name+"/"+MAPPING_KEYS[split]+".jsonl" for split in SPLITS},
                          question_count=len(primary),variant_count=len(variants),
                          evidence_count=sum(len(r["evidence_mappings"]) for r in primary),source_coverage=1.0))
        (stage/"canonical_source_spans.jsonl").write_bytes(jsonl_bytes(data["locations"]))
        files={p.relative_to(stage).as_posix():sha(p) for p in sorted(stage.rglob("*")) if p.is_file()}
        manifest=dict(schema_version="gold_mappings_v2",version=VERSION,status="provisional_preview" if preview else "complete",
                      source_fingerprint=data["source_fingerprint"],release_manifest_sha256=sha(paths(root)["release"]/"release_manifest.json") if release else None,
                      mappings=entries,files_sha256=files,metric_contract="labeled_source_character_union_v1",
                      candidates_added_to_gold=0,ready_for_evaluation=not preview)
        atomic_json(stage/"mappings_manifest.json",manifest)
    return manifest


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output",type=Path)
    parser.add_argument("--preview",action="store_true")
    args=parser.parse_args();result=run(args.root,args.output,args.preview)
    print(json.dumps(dict(status=result["status"],methods=len(result["mappings"])),ensure_ascii=True))
