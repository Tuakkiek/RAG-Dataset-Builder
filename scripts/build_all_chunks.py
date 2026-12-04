"""Build or verify the five registered chunking experiments, one MinerU document at a time."""
import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
from uuid import uuid4

import build_baseline_chunks as legacy
from chunking_report import Measurements, comparison, dump
from chunking_strategies import SourceMap, TokenStream, chunk_id, count, records, require

ROOT = legacy.ROOT
BASE = ROOT / "data/chunking_baselines"
REPORT = ROOT / "reports/chunking_comparison"
CONFIG = ROOT / "configs/chunking_experiments.json"
FIXED = BASE / "fixed_512"
ADAPTIVE = ROOT / "data/chunked"
PIN = ROOT / "reports/chunking_baselines/fixed_512/validation_report.json"
sha = legacy.sha


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def relative(path):
    return path.relative_to(ROOT).as_posix()


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def checked_path(name):
    path = (ROOT / name).resolve()
    require(not Path(name).is_absolute() and path.is_relative_to(ROOT), f"Expected repo-relative path: {name}")
    return path


def specifications(config, selected):
    require(config["schema_version"] == "1.0" and config["chunking_tokenizer"] == "cl100k_base", "Unsupported configuration")
    names, ids, outputs = set(), set(), set()
    specs = []
    for s in config["experiments"]:
        path = checked_path(s["output_dir"])
        require(path.parent == BASE and not path.name.startswith(".") and path.name == s["name"],
                f"Unsafe dataset destination: {path}")
        require(path not in outputs and s["name"] not in names and s["id"] not in ids, "Duplicate experiment")
        names.add(s["name"])
        outputs.add(path)
        ids.add(s["id"])
        if s["id"] == "CH01" or path == FIXED:
            require(s["id"] == "CH01" and path == FIXED and s["reuse_existing"] and
                    (s["method"], s["chunk_size"], s["overlap"]) == ("fixed_size", 512, 0), "Protected Fixed 512 configuration")
        elif s["id"] == "CH05" or s["method"] == "adaptive_child" or path == BASE/"adaptive_child":
            require(s["id"] == "CH05" and s["method"] == "adaptive_child" and s["reuse_existing"] and
                    checked_path(s["source_chunks"]) == ADAPTIVE/"chunks.jsonl" and
                    checked_path(s["parents_path"]) == ADAPTIVE/"parents.jsonl", "Protected Adaptive configuration")
        else:
            require(not s["reuse_existing"] and s["method"] in ("fixed_size","sliding_window","recursive"), "Unknown strategy")
            require(0 <= s["overlap"] < s["chunk_size"] and (s["method"] != "fixed_size" or s["overlap"] == 0),
                    "Invalid overlap")
            if s["method"] == "recursive":
                require(s["separators"] == ["paragraph","line","sentence","word"], "Unsupported separator policy")
        if not selected or s["name"] in selected or s["id"] in selected:
            specs.append(s)
    require(not selected or set(selected) <= names | ids, "Unknown method name or experiment ID")
    require(specs, "Empty selection")
    return specs


def protected_files(sources):
    paths = set(sources)
    for folder in ("data/01_raw","data/chunked","data/evaluation","data/embeddings",
                   "reports/chunking_baselines","reports/evidence_mapping","data/chunking_baselines/fixed_512",
                   "data/chunking_baselines/.fixed_512-first-publication-failed"):
        paths.update(p for p in (ROOT/folder).rglob("*") if p.is_file())
    paths.update(ROOT/p for p in ("src/chunk_dataset.py","scripts/build_baseline_chunks.py","scripts/map_gold_evidence.py",
                                  "reports/kaggle_unified_embedding_report.json","kaggle/Kaggle_Embedding_Pipeline_GPU.ipynb",
                                  "metadata/document_rename_catalog.json") if (ROOT/p).is_file())
    release = read(ROOT/"data/evaluation/releases/gold_eval_v1.0/release_manifest.json")
    external = checked_path(release["external_source_pdf"]["path"])
    paths.add(external)
    return {relative(p): sha(p) for p in sorted(paths)}


def compare_hashes(expected, actual, label):
    changed = sorted(p for p in expected.keys() | actual.keys() if expected.get(p) != actual.get(p))
    require(not changed, f"{label} checksum mismatch: {changed[:10]}")


def inventory(config):
    source = checked_path(config["source"]["root"])
    reg = read(checked_path(config["source"]["registry"]))
    rows = {r["source_path"]: r for r in reg["documents"]}
    files = legacy.common.discover_input_files(source)
    paths = [p.relative_to(source).as_posix() for p in files]
    require(len(rows) == len(reg["documents"]) == len({r["doc_id"] for r in rows.values()}) ==
            len(files) == config["source"]["expected_document_count"] and set(rows) == set(paths),
            "MinerU paths, unique document IDs or corpus count differ from registry")
    return reg, [(file, rows[path]) for file,path in zip(files,paths)]


def frozen_inputs(config, hashes):
    pin = read(checked_path(config["legacy_validation"]))
    st = read(FIXED/"chunk_stats.json")
    require(pin["validation"]["status"] == "passed" and pin["chunks"]["count"] == st["chunks"]["count"] == 55409
            and pin["documents"] == st["input"]["document_count"] == 380 and pin["chunks"]["token_count"]["max"] == 512
            and pin["output_sha256"] == st["output_sha256"] and st["config"]["encoding"] == "cl100k_base"
            and (st["config"]["method"],st["config"]["chunk_size"],st["config"]["chunk_overlap"]) == ("fixed_size",512,0),
            "Invalid Fixed 512 validation/configuration")
    pins = {relative(FIXED/k): v for k,v in pin["output_sha256"].items()}
    pins.update(st["protected_sha256_before"])
    pins[relative(FIXED/"chunk_stats.json")] = pin["stats_sha256"]
    pins[relative(ADAPTIVE/"chunks.jsonl")] = pin["adaptive_chunks_sha256"]
    pins[relative(ADAPTIVE/"parents.jsonl")] = pin["adaptive_parents_sha256"]
    release = ROOT/"data/evaluation/releases"/config["gold_version"]
    pins.update({relative(release/k):v for k,v in read(release/"release_manifest.json")["files_sha256"].items()})
    compare_hashes(pins, {k: hashes.get(k) for k in pins}, "Frozen input")
    return st, pin["preprocessing_audit"]


def languages():
    catalog = {}
    for row in read(ROOT/"metadata/document_rename_catalog.json"):
        for name in (row["mineru_folder"], Path(row["raw_file"]).stem):
            if name:
                catalog[(row["category_path"].replace("\\","/"),name)] = row["language"]
    return catalog


def language(row, catalog):
    path = Path(row["source_path"]).parent
    return catalog.get((path.parent.as_posix(),path.name),
                       row["doc_id"][:2] if row["doc_id"].startswith(("VI_", "EN_")) else "unknown")


def rows_from(file):
    return (json.loads(line) for line in file)


def parent_membership(path):
    memberships, ids = {}, set()
    with path.open(encoding="utf-8") as f:
        for p in rows_from(f):
            pid = p["parent_id"]
            require(pid not in ids and len(p["child_ids"]) == p["child_count"], f"Invalid parent {pid}")
            ids.add(pid)
            for child in p["child_ids"]:
                require(child not in memberships, f"Duplicate parent membership: {child}")
                memberships[child] = (pid, p["doc_id"])
    return memberships, len(ids)


def validate_doc(chunks, row, stream, source, spec, seen, parents=None):
    previous_end = previous_start = 0
    refs = {(s["page_idx"], s["source_index"]): s["source_blocks"][0] for s in source.spans} if parents is not None else {}
    require(chunks, f"Missing chunks: {row['doc_id']}")
    for i,c in enumerate(chunks,1):
        cid = c["chunk_id"]
        require(cid and cid not in seen, f"Duplicate chunk ID: {cid}")
        seen.add(cid)
        require(all(c[k] == row[k] for k in ("doc_id","document_title","source_path")), f"Document mismatch: {cid}")
        limit = spec.get("chunk_size",spec.get("max_tokens"))
        require(c["text"] and 0 < c["token_count"] == count(c["text"]) <= limit, f"Invalid token count: {cid}")
        if parents is not None:
            require(parents.pop(cid,None) == (c["parent_id"], c["doc_id"]), f"Parent mismatch: {cid}")
            blocks = c["source_blocks"]
            pages = [r["page_idx"] for r in blocks]
            require(pages and min(pages) == c["page_start"] >= 0 and max(pages) == c["page_end"] and
                    all(refs.get((r["page_idx"],r["source_index"])) == r for r in blocks), f"Adaptive provenance: {cid}")
            continue
        a,b = c["token_start"], c["token_end"]
        require(cid == chunk_id(row["doc_id"], spec, i) and "parent_id" not in c and
                c["chunking_method"] == spec["method"] and c["chunk_overlap"] == spec["overlap"] and
                c["chunk_size"] == limit and c["encoding"] == "cl100k_base", f"Invalid ID/config: {cid}")
        require(0 <= a <= previous_end < b <= stream.size and (a > previous_start if i > 1 else a == 0)
                and b-a == c["source_token_count"] <= limit, f"Gap, redundant chunk or invalid token offsets: {cid}")
        x,y = c["char_start"],c["char_end"]
        require((x,y) == (stream.char[a],stream.char[b]) and c["text"] == stream.text[x:y], f"Invalid source slice: {cid}")
        require(all(c[k] == v for k,v in source.metadata(x,y).items()), f"Source metadata mismatch: {cid}")
        overlap = previous_end-a
        require(0 <= overlap <= spec["overlap"], f"Invalid overlap: {cid}")
        if spec["id"] != "CH01":
            require(c["actual_overlap_tokens"] == overlap and
                    c["actual_stride_tokens"] == (a-previous_start if i>1 else None), f"Incorrect overlap/stride: {cid}")
        previous_start,previous_end = a,b
    if parents is None:
        require(previous_end == stream.size, f"Incomplete span union: {row['doc_id']}")


@contextmanager
def build_lock():
    # The OS releases the advisory lock on process exit, including interruption.
    lock = BASE/".all-chunks.lock"
    with lock.open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def json_stream(stack,path):
    return rows_from(stack.enter_context(path.open(encoding="utf-8")))


def snapshot_config(spec, config, source_hash, runtime):
    return digest(dict(algorithm={k:v for k,v in spec.items() if k != "evaluator"}, tokenizer=config["chunking_tokenizer"],
                       corpus=source_hash, registry=sha(checked_path(config["source"]["registry"])),
                       strategy=runtime["strategy_sha256"], normalizer=runtime["normalizer_sha256"],
                       canonical_builder=runtime["canonical_builder_sha256"], tiktoken=runtime["tiktoken"]))


def publication(path, spec, fingerprint, validate, catalog_entry=None):
    if spec["id"] == "CH01":
        return "frozen"
    manifest = path/"dataset_manifest.json"
    if manifest.exists():
        m = read(manifest)
        require(m["configuration_sha256"] == fingerprint and m["experiment_id"] == spec["id"], f"Configuration changed: {path}")
        require(m["validation_status"] == "passed", f"Incomplete validation in {manifest}")
        if catalog_entry:
            require(m["sha256"] == catalog_entry["sha256"] and
                    digest(m) == catalog_entry["dataset_manifest_digest"], f"Catalog disagrees with {manifest}")
        for name,h in m["files_sha256"].items():
            require(Path(name).name == name and sha(path/name) == h, f"Dataset checksum mismatch: {path/name}")
        return "existing"
    if catalog_entry:
        raise ValueError(f"Registered dataset manifest missing: {manifest}")
    if spec["id"] == "CH05":
        require(not path.exists() or not any(path.iterdir()), f"Unknown Adaptive reference directory: {path}")
    elif path.exists():
        # An old published checksum remains authoritative even if its manifest is missing.
        if (path/"chunk_stats.json").exists():
            stats = read(path/"chunk_stats.json")
            for name,h in stats["output_sha256"].items():
                require(Path(name).name == name and sha(path/name) == h, f"Dataset checksum mismatch: {path/name}")
            require(stats.get("configuration_sha256") == fingerprint, f"Unrecognized or changed build: {path}")
        known = {"chunks.jsonl","documents.jsonl","errors.jsonl","chunk_stats.json"}
        require(all(p.name in known and p.is_file() and not p.is_symlink() for p in path.iterdir()),
                f"Unrecognized files in incomplete output: {path}")
    if validate and spec["id"] != "CH05":
        raise ValueError(f"Dataset missing: {path}")
    return "reference" if spec["id"] == "CH05" else "build"


def publish(stage, path):
    if path.exists():
        path.rename(BASE/f".{path.name}-incomplete-{uuid4().hex}")
    for i in range(16):
        try:
            stage.rename(path)
            return
        except PermissionError:
            if i == 15 or path.exists():
                raise
            time.sleep(min(3., .25*(i+1)))


class Dataset:
    def __init__(self, spec, action, fingerprint, stack, validate):
        self.spec, self.action, self.fingerprint = spec, action, fingerprint
        self.path = checked_path(spec["output_dir"])
        self.chunks_path = checked_path(spec["source_chunks"]) if spec["id"] == "CH05" else self.path/"chunks.jsonl"
        self.stats = Measurements()
        self.seen = set()
        self.stage = None
        self.reader = self.docs = None
        self.parents = None
        if action in ("build","reference") and not validate:
            self.stage = Path(tempfile.mkdtemp(prefix=f".{self.path.name}-building-",dir=BASE))
        if action == "build":
            self.outputs = {}
            self.hashers = {}
            for name in ("chunks.jsonl","documents.jsonl"):
                self.outputs[name] = stack.enter_context((self.stage/name).open("wb"))
                self.hashers[name] = hashlib.sha256()
            (self.stage/"errors.jsonl").touch()
        else:
            self.reader = json_stream(stack,self.chunks_path)
            if spec["id"] == "CH05":
                start = time.perf_counter()
                self.parents, self.parent_count = parent_membership(checked_path(spec["parents_path"]))
                self.stats.validation += time.perf_counter()-start
            else:
                self.docs = json_stream(stack,self.path/"documents.jsonl")

    def write(self, name, record):
        data = (json.dumps(record, ensure_ascii=False)+"\n").encode()
        self.outputs[name].write(data)
        self.hashers[name].update(data)

    def process(self,row,stream,source,doc,legacy_row,lang):
        start = time.perf_counter()
        if self.action == "build":
            chunks = list(records(row,stream,source,self.spec))
            self.write("documents.jsonl",doc)
            for c in chunks:
                self.write("chunks.jsonl",c)
            self.stats.build += time.perf_counter()-start
            start = time.perf_counter()
        elif self.spec["id"] in ("CH01","CH05"):
            n = legacy_row["chunk_count"] if self.docs is not None else row["child_count"]
            chunks = [next(self.reader) for _ in range(n)]
        else:
            chunks = []
            for expected in records(row,stream,source,self.spec):
                c = next(self.reader)
                require(c == expected, f"Non-reproducible chunk: {expected['chunk_id']}")
                chunks.append(c)
        if self.docs is not None:
            require(next(self.docs) == doc, f"Stored document differs from MinerU: {row['doc_id']}")
        validate_doc(chunks,row,stream,source,self.spec,self.seen,self.parents)
        self.stats.document(row,stream,chunks,self.spec,lang)
        self.stats.validation += time.perf_counter()-start

    def finish(self):
        for stream in (self.reader,self.docs):
            require(stream is None or next(stream,None) is None, f"Unexpected trailing records in {self.path}")
        if self.parents is not None:
            require(not self.parents, "Parent dataset has unmatched children")
        if "expected_chunk_count" in self.spec:
            require(len(self.seen) == self.spec["expected_chunk_count"], f"Unexpected count: {self.path}")
        if self.action == "build":
            for name,h in self.hashers.items():
                self.outputs[name].flush()
                require(sha(self.stage/name) == h.hexdigest(), f"Staging readback failed: {name}")

    def manifest(self,config,corpus,runtime,hashes,legacy_stats):
        s = self.spec
        adaptive = s["id"] == "CH05"
        file = self.stage/"chunks.jsonl" if self.action == "build" else self.chunks_path
        stats = self.stats.summary(s,file.stat().st_size,config["embedding"]["dimension"])
        detail = dict(statistics=stats, documents=self.stats.docs, split_structured_blocks=self.stats.split_blocks)
        build_runtime = runtime
        if self.action == "existing" and not adaptive:
            old = read(self.path/"chunk_stats.json")
            build_runtime = old["runtime"]
            for k in ("build_seconds","build_chunks_per_second"):
                stats[k] = old["statistics"][k]
        files = {}
        if self.action == "build":
            files = {name:h.hexdigest() for name,h in self.hashers.items()}
            files["errors.jsonl"] = sha(self.stage/"errors.jsonl")
            legacy.write_json(self.stage/"chunk_stats.json",
                              dict(schema_version=1,config=s,runtime=runtime,output_sha256=files,
                                   configuration_sha256=self.fingerprint, chunks={"count":len(self.seen)},
                                   protected_sha256_before={relative(p):hashes[relative(p)] for p in
                                       (ADAPTIVE/"chunks.jsonl",ADAPTIVE/"parents.jsonl",ADAPTIVE/"chunk_stats.json")},
                                   **detail))
            files["chunk_stats.json"] = sha(self.stage/"chunk_stats.json")
        elif self.action == "existing":
            files = read(self.path/"dataset_manifest.json")["files_sha256"]
        elif s["id"] == "CH01":
            files = dict(legacy_stats["output_sha256"])
            files["chunk_stats.json"] = hashes[relative(FIXED/"chunk_stats.json")]
        entry = dict(experiment_id=s["id"],name=s["name"],method=s["method"],config=s,tokenizer=config["chunking_tokenizer"],
                     chunks_path=relative(self.chunks_path),documents_path=None if adaptive else relative(self.path/"documents.jsonl"),
                     stats_path=relative(ADAPTIVE/"chunk_stats.json" if adaptive else self.path/"chunk_stats.json"),
                     document_count=len(self.stats.docs),chunk_count=len(self.seen),sha256=sha(file),files_sha256=files,
                     source_inventory_sha256=corpus,configuration_sha256=self.fingerprint,schema_version=1,
                     chunk_schema="adaptive-child-native" if adaptive else "baseline-source-spans-v1",
                     offset_capabilities=dict(canonical_char=not adaptive,source_token=not adaptive,source_blocks=True,
                                              page_index_base=0,interval="unavailable" if adaptive else "[start,end)"),
                     provenance=("Historical Adaptive Child dataset; parent links checked" if adaptive else
                                 "Historical Fixed 512, legacy experiment_id=CH02" if s["id"]=="CH01" else
                                 "Built directly from normalized MinerU source documents"),
                     runtime=build_runtime,verification_runtime=runtime,token_statistics=stats["tokens"],embedding_input_field="text",
                     build_status="built" if self.action == "build" else "reused",validation_status="passed")
        if adaptive:
            entry.update(parents_path=s["parents_path"],parents_sha256=hashes[s["parents_path"]],parent_count=self.parent_count,
                         evidence_adapter="native adaptive chunk_id, parent_id and source_blocks; no canonical offsets")
        if self.stage:
            legacy.write_json(self.stage/"dataset_manifest.json",entry)
        if s["id"] != "CH01":
            m = read((self.stage or self.path)/"dataset_manifest.json") if self.stage or self.action=="existing" else entry
            require(all(m[k] == entry[k] for k in ("chunk_count","document_count","sha256","config","token_statistics","source_inventory_sha256")),
                    f"Manifest mismatch: {self.path}")
            entry.update(dataset_manifest_path=relative(self.path/"dataset_manifest.json"),dataset_manifest_digest=digest(m))
        return entry,detail


def execute(config_path, selected=None, validate=False, dry=False):
    config = read(config_path)
    specs = specifications(config,selected)
    reg,inventory_rows = inventory(config)
    files = [p for p,_ in inventory_rows]
    if dry:
        for s in specs:
            dest = checked_path(s["output_dir"])
            label = "verify protected" if s["reuse_existing"] else "verify existing" if (dest/"dataset_manifest.json").exists() else "build in staging"
            print(s["id"],s["name"],label)
        return
    BASE.mkdir(exist_ok=True)
    with ExitStack() as run:
        if not validate:
            run.enter_context(build_lock())
        started = time.perf_counter()
        hashes = protected_files(files)
        before = REPORT/"protected_hashes_before.json"
        if before.exists():
            compare_hashes(read(before),hashes,"Protected inventory")
        elif not validate:
            dump(before,hashes)
        legacy_stats, audit = frozen_inputs(config,hashes)
        old_rows = {r["doc_id"]:r for r in legacy_stats["documents"]}
        corpus = digest({relative(p):hashes[relative(p)] for p in files})
        runtime = dict(python=platform.python_version(),tiktoken=version("tiktoken"),builder_sha256=sha(Path(__file__)),
                       strategy_sha256=sha(Path(__file__).with_name("chunking_strategies.py")),
                       report_sha256=sha(Path(__file__).with_name("chunking_report.py")),
                       normalizer_sha256=hashes["src/chunk_dataset.py"],canonical_builder_sha256=hashes["scripts/build_baseline_chunks.py"])
        global_path = BASE/"datasets_manifest.json"
        catalog = {}
        if global_path.exists():
            stored_catalog = read(global_path)
            require(stored_catalog["experiment_group"] == config["experiment_group"], "Catalog group mismatch")
            catalog = {d["experiment_id"]:d for d in stored_catalog["datasets"]}
            require(len(catalog) == len(stored_catalog["datasets"]), "Duplicate catalog entry")
            if validate and not selected:
                require(set(catalog) == {s["id"] for s in specs} and stored_catalog["config_sha256"] == sha(config_path),
                        "Catalog/config mismatch")
        plans = []
        for s in specs:
            fingerprint = snapshot_config(s,config,corpus,runtime)
            action = publication(checked_path(s["output_dir"]),s,fingerprint,validate,catalog.get(s["id"]))
            if s["id"]=="CH05":
                require((s["soft_min_tokens"],s["target_tokens"],s["max_tokens"]) ==
                        tuple(reg["config"][k] for k in ("min_tokens","target_tokens","max_tokens")), "Adaptive config mismatch")
            plans.append((s,action,fingerprint))
        languages_by_path = languages()
        datasets = []
        shared = 0.
        try:
            with ExitStack() as streams:
                for spec,action,fingerprint in plans:
                    datasets.append(Dataset(spec,action,fingerprint,streams,validate))
                for i,(path,row) in enumerate(inventory_rows,1):
                    tick = time.perf_counter()
                    text,spans,_ = legacy.preprocess(legacy.common.load_structured_content(path))
                    doc = legacy.document_record(row["doc_id"],row["document_title"],row["source_path"],text,spans,hashes[relative(path)])
                    old = old_rows[row["doc_id"]]
                    require(old["text_sha256"] == doc["text_sha256"] and old["source_sha256"] == doc["source_sha256"], "Canonical source drift")
                    stream,source = TokenStream(text),SourceMap(spans,len(text))
                    require(stream.size == old["source_tokens"],"Tokenizer drift")
                    shared += time.perf_counter()-tick
                    for d in datasets:
                        d.process(row,stream,source,doc,old,language(row,languages_by_path))
                    if i%20 == 0 or i == len(files):
                        print(f"Validated {i}/{len(files)} documents",flush=True)
                for d in datasets:
                    d.finish()
            entries,details = [],{}
            for d in datasets:
                entry,detail = d.manifest(config,corpus,runtime,hashes,legacy_stats)
                previous = catalog.get(entry["experiment_id"])
                entry["run_action"] = d.action
                if not validate and not previous and d.action == "existing":
                    # A subset build or an interrupted catalog publication can already
                    # have a complete dataset. Preserve its origin on first registration.
                    entry["build_status"] = read(d.path/"dataset_manifest.json")["build_status"]
                if previous:
                    keys = ("sha256","config","chunks_path","documents_path","stats_path","document_count","chunk_count",
                            "method","tokenizer","token_statistics","source_inventory_sha256","offset_capabilities","validation_status")
                    require(all(previous[k] == entry[k] for k in keys), f"Catalog differs from dataset: {d.path}")
                entries.append(entry)
                details[entry["name"]] = detail
            after = protected_files(files)
            compare_hashes(hashes,after,"Post-run protected inventory")
            summary = dict(time_utc=stamp(),status="passed",mode="validate-only" if validate else "build",
                           elapsed_seconds=time.perf_counter()-started,shared_preprocessing_seconds=shared,
                           protected_files=len(after),datasets=[{k:e[k] for k in ("experiment_id","name","build_status","validation_status","chunk_count","sha256")} for e in entries])
            if not validate:
                for d in datasets:
                    if d.stage:
                        publish(d.stage,d.path)
                if len(specs) == len(config["experiments"]):
                    comparison(REPORT,entries,details,audit)
                    dump(REPORT/"protected_hashes_after.json",after)
                    dump(REPORT/"validation_summary.json",summary)
                    dump(BASE/"build_summary.json",summary)
                    dump(global_path,dict(schema_version=config["schema_version"],experiment_group=config["experiment_group"],
                         config_path=relative(config_path.resolve()),config_sha256=sha(config_path),source_inventory_sha256=corpus,datasets=entries))
                log_run(summary)
            print(json.dumps(summary,ensure_ascii=True),flush=True)
            return summary
        except Exception as exc:
            if not validate:
                log_run(dict(time_utc=stamp(),status="failed",error=str(exc),source_path=locals().get("row",{}).get("source_path"),
                             stages=[relative(d.stage) for d in datasets if d.stage]))
            raise


def log_run(record):
    REPORT.mkdir(parents=True,exist_ok=True)
    with (REPORT/"build_runs.jsonl").open("a",encoding="utf-8",newline="\n") as f:
        legacy.emit(f,record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",type=Path,default=CONFIG)
    parser.add_argument("--methods",nargs="+",metavar="NAME_OR_ID")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run",action="store_true")
    modes.add_argument("--validate-only",action="store_true")
    args = parser.parse_args()
    execute(args.config,args.methods,args.validate_only,args.dry_run)


if __name__ == "__main__":
    main()
