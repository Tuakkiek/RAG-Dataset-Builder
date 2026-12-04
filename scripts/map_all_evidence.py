"""Prepare and verify evidence mappings for all experiments in the chunking catalog."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from uuid import uuid4

import adaptive_evidence_adapter as adaptive_adapter
import build_all_chunks as chunking
import evidence_mapping_engine as engine
import map_gold_evidence as legacy
from chunking_report import dump

ROOT = legacy.ROOT
BASE = ROOT/"data/evaluation/mappings"
REPORT = ROOT/"reports/evidence_mapping_comparison"
CONFIG = ROOT/"configs/chunking_experiments.json"
CATALOG = ROOT/"data/chunking_baselines/datasets_manifest.json"
FROZEN = BASE/"fixed_512"
ROLES = ROOT/"reports/gold_evidence_review/review_decisions.jsonl"
read = chunking.read
sha = legacy.baseline.sha
require = engine.require


def path(value):
    return chunking.checked_path(value)


def rel(value):
    return value.relative_to(ROOT).as_posix()


def now():
    return datetime.now(timezone.utc).isoformat()


def fingerprint(value):
    return chunking.digest(value)


def file_hashes(directory):
    return {p.name:sha(p) for p in sorted(directory.iterdir()) if p.is_file()}


def verify_hashes(root, hashes):
    for name,h in hashes.items():
        target = (root/name).resolve()
        require(target.is_relative_to(root.resolve()) and sha(target)==h, f"Checksum mismatch: {target}")


def protected():
    before = REPORT/"protected_hashes_before.json"
    if before.exists():
        original = read(before)
        current = {p:sha(path(p)) for p in original}
        chunking.compare_hashes(original,current,"Protected input")
        return current
    return initial_inventory()


def initial_inventory():
    paths = set()
    for folder in ("data/01_raw","data/chunked","data/chunking_baselines","data/embeddings",
                   "data/evaluation/releases","data/evaluation/gold","data/evaluation/processed",
                   "data/evaluation/splits","reports/chunking_comparison","reports/evidence_mapping",
                   "reports/gold_evidence_review"):
        paths.update(p for p in (ROOT/folder).rglob("*") if p.is_file())
    paths.update((ROOT/"data/mineru").rglob("structured_content.json"))
    paths.update(p for p in FROZEN.rglob("*") if p.is_file())
    paths.update(p for p in (ROOT/"configs").glob("*.json"))
    paths.update(ROOT/p for p in ("src/chunk_dataset.py","scripts/map_gold_evidence.py","scripts/build_baseline_chunks.py"))
    return {rel(p):sha(p) for p in sorted(paths)}


def discover(config_path, manifest_path, selected):
    config,catalog = read(config_path),read(manifest_path)
    require(catalog["config_sha256"]==sha(config_path) and catalog["experiment_group"]==config["experiment_group"],
            "Chunking config/catalog mismatch")
    specs = {s["id"]:s for s in config["experiments"]}
    datasets = catalog["datasets"]
    require(len(datasets)==len(specs)==5 and {d["experiment_id"] for d in datasets}==set(specs),"Incomplete chunking catalog")
    for d in datasets:
        s = specs[d["experiment_id"]]
        require(d["config"]==s and d["name"]==s["name"] and d["validation_status"]=="passed" and
                d["document_count"]==config["source"]["expected_document_count"]==380,"Dataset not validated")
        require(d["name"].replace("_","").isalnum(),"Unsafe method name")
        require(path(d["chunks_path"]).is_file(),"Chunk dataset missing")
        require(sha(path(d["chunks_path"]))==d["sha256"],"Chunk dataset checksum mismatch")
        if d["experiment_id"]!="CH01":
            m = read(path(d["dataset_manifest_path"]))
            require(fingerprint(m)==d["dataset_manifest_digest"],"Dataset manifest checksum mismatch")
        folder = path(s["output_dir"])
        verify_hashes(folder,d["files_sha256"])
        require(d["source_inventory_sha256"]==catalog["source_inventory_sha256"],"Source corpus mismatch")
    names = {d["name"] for d in datasets}|set(specs)
    require(not selected or set(selected)<=names,"Unknown method")
    chosen = [d for d in datasets if not selected or d["name"] in selected or d["experiment_id"] in selected]
    require(chosen,"Empty method selection")
    return config,datasets,chosen


def load_inputs(config, datasets):
    fixed = next(d for d in datasets if d["experiment_id"]=="CH01")
    release = ROOT/"data/evaluation/releases"/config["gold_version"]
    args = SimpleNamespace(gold_release=release,chunks=path(fixed["chunks_path"]),dev_only=False,role_decisions=ROLES)
    loaded = legacy.load_inputs(args)
    manifest,gold,variants,dev,test,splits,documents,original_children,fixed_chunks,roles,_ = loaded
    old_manifest = read(FROZEN/"mapping_manifest.json")
    verify_hashes(FROZEN,old_manifest["output_sha256"])
    require(old_manifest["gold_sha256"]==manifest["gold_sha256"] and old_manifest["target_chunks_sha256"]==fixed["sha256"]
            and old_manifest["mapping_script_sha256"]==sha(Path(legacy.__file__)),"Frozen mapping provenance mismatch")
    verify_hashes(ROOT,old_manifest["protected_sha256"])
    templates = legacy.read(FROZEN/"gold_mapping.jsonl")
    recomputed = [legacy.map_question(g,splits[g["id"]],documents,original_children,fixed_chunks,roles,"fixed_512",manifest["version"]) for g in gold]
    require(templates==recomputed,"Frozen mapping semantics differ")
    expected_files = partitions(templates,variants,dev,test)
    for name,rows in expected_files.items():
        require(legacy.read(FROZEN/name)==rows,f"Frozen mapping partition differs: {name}")
    validation = legacy.validate_rows(templates,gold,documents,fixed_chunks,variants,expected_files["query_variants_mapping.jsonl"])
    require(validation["error_count"]==0,"Frozen mapping validation failed")
    stats = legacy.summary(templates)
    require((stats["questions"],stats["evidence_count"],stats["unique_relevant_chunks"],
             stats["total_relevant_chunk_labels"],stats["coverage_min"],stats["unresolved"])==(150,171,197,201,1,0),
            "Frozen mapping reference statistics differ")
    locations = {}
    for row in templates:
        for e in row["evidence_mappings"]:
            keys = ("evidence_index","doc_id","original_chunk_id","original_parent_id","original_evidence",
                    "page_indices","pdf_pages","source_blocks","source_spans","evidence_role","role_review","relationship_scope",
                    "proof","match_method","source_character_count","quote_character_count")
            location = {k:e[k] for k in keys}
            location.update(question_id=row["question_id"],evidence_id=f"{row['question_id']}_E{e['evidence_index']:03d}",
                            original_quote=e["original_evidence"]["quote"],status="verified")
            locations[(row["question_id"],e["evidence_index"])] = location
    require(len(locations)==171 and Counter(e["evidence_role"] for e in locations.values())["unclassified"]==161,
            "Shared evidence count or roles changed")
    return manifest,gold,variants,dev,test,documents,templates,locations,fixed_chunks


def partitions(rows, variants, dev, test):
    index = {r["question_id"]:r for r in rows}
    require(len(index)==len(rows),"Duplicate Question ID")
    variant_rows = legacy.inherit_variants(variants,index)
    return {"gold_mapping.jsonl":rows,
            "dev_mapping.jsonl":[index[g["id"]] for g in dev],
            "test_mapping.jsonl":[index[g["id"]] for g in test],
            "query_variants_mapping.jsonl":variant_rows,
            "dev_query_variants_mapping.jsonl":[v for v in variant_rows if v["split"]=="dev"],
            "test_query_variants_mapping.jsonl":[v for v in variant_rows if v["split"]=="test"]}


def read_chunks(dataset, documents, registry):
    chunks = defaultdict(list)
    seen,counts = set(),Counter()
    directory = path(dataset["chunks_path"])
    block_indexes = {doc:{(b["page_idx"],b["source_index"]):b for b in d["blocks"]} for doc,d in documents.items()}
    with directory.open(encoding="utf-8") as stream:
        for c in (json.loads(line) for line in stream):
            cid,doc = c["chunk_id"],c["doc_id"]
            require(cid not in seen and doc in registry,"Duplicate chunk ID or unknown document")
            require(c["source_path"]==registry[doc]["source_path"] and c["text"],"Invalid chunk identity/text")
            seen.add(cid)
            counts[doc] += 1
            if doc not in documents:
                continue
            a,b = c["char_start"],c["char_end"]
            require(0<=a<b<=len(documents[doc]["text"]) and c["text"]==documents[doc]["text"][a:b],"Chunk source slice mismatch")
            pages = {r["page_idx"] for r in c["source_blocks"]}
            require(set(c["page_indices"])==pages and c["page_start"]==min(pages) and c["page_end"]==max(pages),"Invalid chunk pages")
            for r in c["source_blocks"]:
                block = block_indexes[doc][(r["page_idx"],r["source_index"])]
                require((r["block_char_start"],r["block_char_end"])==(block["char_start"],block["char_end"]) and
                        (r["char_start"],r["char_end"])==(max(a,block["char_start"]),min(b,block["char_end"])) and
                        (r["chunk_char_start"],r["chunk_char_end"])==(r["char_start"]-a,r["char_end"]-a),"Invalid block intersection")
            chunks[doc].append({k:c[k] for k in ("chunk_id","doc_id","char_start","char_end","page_indices")})
    require(len(seen)==dataset["chunk_count"] and set(counts)==set(registry),"Dataset corpus/count mismatch")
    return chunks


def adaptive_children(dataset, documents, locations, registry):
    needed = defaultdict(set)
    for loc in locations.values():
        needed[loc["doc_id"]].update(adaptive_adapter.reference_keys(loc["source_blocks"]))
    result,seen,counts = [],set(),Counter()
    parents_needed = {}
    with path(dataset["chunks_path"]).open(encoding="utf-8") as stream:
        for c in (json.loads(line) for line in stream):
            require(c["chunk_id"] not in seen and c["doc_id"] in registry,"Invalid Adaptive ID")
            require(c["source_path"]==registry[c["doc_id"]]["source_path"] and c["text"],"Invalid Adaptive metadata")
            seen.add(c["chunk_id"])
            counts[c["doc_id"]] += 1
            if not needed[c["doc_id"]] & adaptive_adapter.reference_keys(c["source_blocks"]):
                continue
            parents_needed[c["chunk_id"]] = (c["parent_id"],c["doc_id"])
            result.append(c)
    require(len(seen)==dataset["chunk_count"] and set(counts)==set(registry),"Adaptive corpus/count mismatch")
    with path(dataset["parents_path"]).open(encoding="utf-8") as stream:
        for p in (json.loads(line) for line in stream):
            for child in p["child_ids"]:
                if child in parents_needed:
                    require(parents_needed.pop(child)==(p["parent_id"],p["doc_id"]),"Adaptive Parent relationship mismatch")
    require(not parents_needed,"Missing Adaptive parents")
    return adaptive_adapter.build(documents,result,locations)


@contextmanager
def mapping_lock():
    BASE.mkdir(exist_ok=True)
    with (BASE/".all-evidence.lock").open("a+b") as handle:
        handle.seek(0)
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def publish_artifacts(destination, artifacts, manifest_name, provenance, validate_only=False, protected_dir=FROZEN):
    require(destination.parent==BASE and destination!=protected_dir and not destination.is_symlink(),"Protected or unsafe mapping output")
    expected = {}
    for name,value in artifacts.items():
        require(Path(name).name==name,"Unsafe artifact name")
        if name.endswith(".jsonl"):
            text = "".join(json.dumps(row,ensure_ascii=False)+"\n" for row in value)
        else:
            text = json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n"
        expected[name] = text.encode("utf-8")
    hashes = {n:hashlib.sha256(b).hexdigest() for n,b in expected.items()}
    manifest = dict(schema_version=engine.VERSION,provenance=provenance,output_sha256=hashes)
    completed = destination/manifest_name
    if completed.exists():
        stored = read(completed)
        require(stored==manifest,f"Mapping configuration/checksum manifest differs: {destination}")
        verify_hashes(destination,stored["output_sha256"])
        require(set(p.name for p in destination.iterdir())==set(hashes)|{manifest_name},"Unrecognized mapping artifact")
        return manifest,"reused"
    require(not validate_only,f"Mapping missing: {destination}")
    # Orphaned output with a recorded checksum is never treated as an unverified partial build.
    require(not destination.exists() or not any(p.name.endswith("manifest.json") for p in destination.iterdir()),
            f"Unrecognized manifest in incomplete mapping: {destination}")
    stage = Path(tempfile.mkdtemp(prefix=f".{destination.name}-mapping-",dir=BASE))
    for name,data in expected.items():
        (stage/name).write_bytes(data)
    legacy.dump(stage/manifest_name,manifest)
    verify_hashes(stage,hashes)
    if destination.exists():
        require(destination.is_dir() and not any(p.is_dir() or p.is_symlink() for p in destination.iterdir()),"Unsafe incomplete output")
        destination.rename(BASE/f".{destination.name}-incomplete-{uuid4().hex}")
    for i in range(16):
        try:
            stage.rename(destination)
            break
        except PermissionError:
            if destination.exists() or i==15:
                raise
            time.sleep(min(3.,.25*(i+1)))
    return manifest,"built"


def provenance(config_path, catalog_path, gold_manifest, shared_hash=None, dataset=None):
    scripts = ("map_all_evidence.py","evidence_mapping_engine.py","adaptive_evidence_adapter.py","map_gold_evidence.py")
    return dict(config_sha256=sha(config_path),datasets_manifest_sha256=sha(catalog_path),
                gold_version=gold_manifest["version"],gold_sha256=gold_manifest["gold_sha256"],
                frozen_mapping_manifest_sha256=sha(FROZEN/"mapping_manifest.json"),roles_sha256=sha(ROLES),
                shared_source_spans_sha256=shared_hash,dataset_sha256=dataset["sha256"] if dataset else None,
                coverage_definition=engine.COVERAGE_VERSION,
                scripts_sha256={s:sha(Path(__file__).with_name(s)) for s in scripts})


def run(config_path, catalog_path, selected=None, validate_only=False, dry=False):
    config,all_datasets,datasets = discover(config_path,catalog_path,selected)
    if dry:
        for d in datasets:
            print(d["experiment_id"],d["name"],"verify/reuse" if (BASE/d["name"]/"mapping_manifest.json").exists() else "prepare")
        return {"status":"dry-run"}
    hashes = protected()
    if not (REPORT/"protected_hashes_before.json").exists() and not validate_only:
        dump(REPORT/"protected_hashes_before.json",hashes)
    started = time.perf_counter()
    gold_manifest,gold,variants,dev,test,documents,templates,locations,fixed_chunks = load_inputs(config,all_datasets)
    shared = list(locations.values())
    common = provenance(config_path,catalog_path,gold_manifest)
    shared_manifest,shared_action = publish_artifacts(BASE/"shared",
        {"evidence_source_spans.jsonl":shared,
         "localization_stats.json":dict(evidence_count=len(shared),status="verified",methods=dict(Counter(e["match_method"] for e in shared)),
                                       roles=dict(Counter(e["evidence_role"] for e in shared)),source="Verified frozen CH01 localization")},
        "source_spans_manifest.json",common,validate_only)
    shared_hash = shared_manifest["output_sha256"]["evidence_source_spans.jsonl"]
    registry = {r["doc_id"]:r for r in read(path(config["source"]["registry"]))["documents"]}
    entries,stats,overlaps,failures,timings = [],{},{},[],{}
    for dataset in datasets:
        tick = time.perf_counter()
        name = dataset["name"]
        try:
            audit = None
            if dataset["experiment_id"]=="CH01":
                chunks = fixed_chunks
            elif dataset["experiment_id"]=="CH05":
                chunks,audit = adaptive_children(dataset,documents,locations,registry)
            else:
                chunks = read_chunks(dataset,documents,registry)
            rows = engine.map_rows(templates,locations,chunks,dataset)
            if dataset["experiment_id"]=="CH01":
                require(rows==[engine.adapt_legacy(r,"CH01") for r in templates],"CH01 relevance rule differs")
            mapping_seconds = time.perf_counter()-tick
            tick = time.perf_counter()
            validation = engine.validate(rows,templates,locations,chunks,dataset)
            ready = all(r["mapping_status"]=="complete" for r in rows) and not (audit and audit["unresolved"])
            artifacts = partitions(rows,variants,dev,test)
            require([len(artifacts[n]) for n in ("gold_mapping.jsonl","dev_mapping.jsonl","test_mapping.jsonl",
                     "query_variants_mapping.jsonl")]==[150,30,120,150],"Partition count mismatch")
            errors = [dict(question_id=r["question_id"],**e) for r in rows for e in r["evidence_mappings"] if e["status"]!="complete"]
            if audit:
                errors += [dict(error_type="adaptive_alignment",**e) for e in audit["unresolved"]]
            statistics = engine.statistics(rows)
            statistics.update(validation=validation,ready_for_evaluation=ready)
            artifacts.update({"mapping_stats.json":statistics,"mapping_errors.jsonl":errors,"manual_review_required.jsonl":errors})
            if audit is not None:
                artifacts.update({"adaptive_alignment.jsonl":[c for records in chunks.values() for c in records],
                                  "adaptive_alignment_audit.json":audit,"adaptive_label_differences.json":adaptive_adapter.compare_labels(rows)})
            folder = BASE/(name+"_adapter" if dataset["experiment_id"]=="CH01" else name)
            m,action = publish_artifacts(folder,artifacts,"mapping_manifest.json",
                                        provenance(config_path,catalog_path,gold_manifest,shared_hash,dataset),validate_only)
            overlap = engine.overlap_report(rows)
            overlaps[name],stats[name] = overlap,statistics
            entry = dict(experiment_id=dataset["experiment_id"],name=name,method=dataset["method"],
                         dataset_path=dataset["chunks_path"],dataset_sha256=dataset["sha256"],chunk_count=dataset["chunk_count"],
                         document_input_field=config["embedding"]["document_input_field"],dataset_validation_status=dataset["validation_status"],
                         gold_version=gold_manifest["version"],gold_sha256=gold_manifest["gold_sha256"],shared_source_spans_sha256=shared_hash,
                         mapping_schema_version=engine.VERSION,evidence_coverage_definition_version=engine.COVERAGE_VERSION,
                         question_count=len(rows),evidence_count=statistics["evidence_count"],mapped_evidence_count=statistics["evidence_complete"],
                         unique_relevant_chunks=statistics["unique_relevant_chunks"],mapping_coverage=statistics["coverage_mean"],
                         mapping_status="reused" if dataset["experiment_id"]=="CH01" else action,
                         adapter_status=action if dataset["experiment_id"]=="CH01" else None,
                         validation_status=validation["status"],ready_for_evaluation=ready,
                         manifest_path=rel(folder/"mapping_manifest.json"),manifest_sha256=sha(folder/"mapping_manifest.json"),
                         paths={n.removesuffix(".jsonl"):rel(folder/n) for n in artifacts if n.endswith(".jsonl")},
                         artifact_sha256=m["output_sha256"],mapping_engine=m["provenance"]["scripts_sha256"])
            if dataset["experiment_id"]=="CH01":
                entry["original_mapping_path"] = rel(FROZEN)
                entry["original_mapping_sha256"] = read(FROZEN/"mapping_manifest.json")["output_sha256"]
            entries.append(entry)
            timings[name] = dict(mapping_seconds=mapping_seconds,validation_seconds=time.perf_counter()-tick,
                                 artifact_bytes=sum(p.stat().st_size for p in folder.iterdir() if p.is_file()))
            if not ready:
                failures.append(dict(name=name,error="Mapping/localization unresolved",details=errors))
            print(f"{name}: {statistics['evidence_complete']}/{statistics['evidence_count']} evidence; {statistics['unique_relevant_chunks']} relevant IDs; {action}",flush=True)
        except Exception as exc:
            failures.append(dict(name=name,error=type(exc).__name__,message=str(exc)))
            print(f"{name}: FAILED {exc}",file=sys.stderr,flush=True)
    chunking.compare_hashes(hashes,protected(),"Post-run protected input")
    result = dict(time_utc=now(),status="failed" if failures else "passed",mode="validate-only" if validate_only else "mapping",
                  ready_for_task03=not failures and len(entries)==len(all_datasets),
                  elapsed_seconds=time.perf_counter()-started,protected_files=len(hashes),protected_files_changed=[],
                  datasets=entries,failures=failures,timings=timings,shared_status=shared_action)
    if validate_only and not selected:
        stored = read(BASE/"mappings_manifest.json")
        keys = ("experiment_id","name","dataset_sha256","manifest_sha256","artifact_sha256","paths","mapping_coverage","ready_for_evaluation")
        require(len(stored["mappings"])==len(entries) and all(all(a[k]==b[k] for k in keys)
                    for a,b in zip(stored["mappings"],entries)),"Aggregate mapping manifest differs")
    if not validate_only:
        REPORT.mkdir(exist_ok=True,parents=True)
        dump(REPORT/"validation_summary.json",result)
        dump(REPORT/"protected_hashes_after.json",hashes)
        with (REPORT/"mapping_runs.jsonl").open("a",encoding="utf-8",newline="\n") as f:
            legacy.baseline.emit(f,result)
        if not selected:
            dump(BASE/"mapping_summary.json",result)
            dump(BASE/"mappings_manifest.json",dict(schema_version=engine.VERSION,experiment_group=config["experiment_group"],
                 config_path=rel(config_path.resolve()),datasets_manifest_path=rel(catalog_path.resolve()),
                 embedding=config["embedding"],gold_version=gold_manifest["version"],gold_checksum=gold_manifest["gold_sha256"],
                 evidence_count=171,shared_manifest_path=rel(BASE/"shared/source_spans_manifest.json"),
                 shared_manifest_sha256=sha(BASE/"shared/source_spans_manifest.json"),
                 ready_for_task03=result["ready_for_task03"],mappings=entries))
            from evidence_mapping_report import write_report
            write_report(REPORT,stats,overlaps,result)
    require(not failures,"Some mappings failed; see validation_summary.json or stdout")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",type=Path,default=CONFIG)
    parser.add_argument("--datasets-manifest",type=Path,default=CATALOG)
    parser.add_argument("--methods",nargs="+")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run",action="store_true")
    modes.add_argument("--validate-only",action="store_true")
    parser.add_argument("--resume",action="store_true",help="Reuse validated results and stage missing results (also the default)")
    args = parser.parse_args()
    if args.dry_run or args.validate_only:
        result = run(args.config,args.datasets_manifest,args.methods,args.validate_only,args.dry_run)
    else:
        with mapping_lock():
            result = run(args.config,args.datasets_manifest,args.methods)
    print(json.dumps(dict(status=result["status"],ready_for_task03=result.get("ready_for_task03")),ensure_ascii=True))


if __name__=="__main__":
    main()
