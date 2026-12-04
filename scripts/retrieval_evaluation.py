"""Exact CPU retrieval, portable package verification and five shared metrics. No model imports."""
import csv
import io
from pathlib import Path
import platform

import numpy as np

from embedding_io import (atomic_json, fingerprint, read, require, rows, safe_path, sha,
                          validate_artifact, vector_check, verify_files)
from evaluation_inputs import load_labels, select_methods, validate_label
from evaluation_protocol import PROTOCOL, approved_manifest, code_hashes, payload
from retrieval_metrics import METRIC_NAMES, macro_average, query_metrics
from vector_indexing import INDEX_CONFIG, faiss_module, read_index


def validate_package(root):
    root=Path(root).resolve()
    manifest=read(root/"package_manifest.json")
    require(manifest["schema_version"]=="retrieval_member_package_v1" and manifest["status"]=="complete",
            "Incomplete member package")
    verify_files(root,manifest["files_sha256"])
    bundle=read(root/"evaluation_bundle.json")
    require(fingerprint(bundle)==manifest["bundle_sha256"],"Packaged bundle differs")
    approved_manifest(root/"freeze_manifest.approved.json",payload(bundle))
    require(manifest["freeze_sha256"]==sha(root/"freeze_manifest.approved.json") and
            manifest["research_eligible"]==bundle["research_eligible"],"Package freeze/research binding differs")
    selected=select_methods(bundle,[manifest["experiment_id"]])
    require(len(selected)==1 and selected[0]["name"]==manifest["name"] and selected[0]["member"]==manifest["member"],
            "Member package assignment differs")
    return bundle,selected


def load_cpu_index(root,method,config):
    folder=safe_path(root,method["index_path"])
    require(sha(folder/"index_manifest.json")==method["index_manifest_sha256"],"Index manifest checksum differs")
    manifest=read(folder/"index_manifest.json")
    require(manifest["schema_version"]=="faiss_index_v1" and manifest["status"]=="complete" and
            manifest["validation_status"]=="passed" and manifest["embedding_config"]==config and
            manifest["files_sha256"]==method["files_sha256"] and
            manifest["input_binding"]["index_config"]==INDEX_CONFIG,"Index contract differs")
    verify_files(folder,method["files_sha256"])  # Before the native reader.
    metadata=list(rows(folder/"chunk_ids.jsonl"))
    ids=[r["chunk_id"] for r in metadata]
    require(len(ids)==method["vector_count"] and len(set(ids))==len(ids) and
            [r["row_index"] for r in metadata]==list(range(len(ids))),"Invalid Chunk ID row mapping")
    faiss=faiss_module()
    require(faiss.__version__==PROTOCOL["faiss_version"],"FAISS version differs from frozen CPU protocol")
    faiss.omp_set_num_threads(PROTOCOL["faiss_threads"])
    index=read_index(folder/"index.faiss")
    require(isinstance(index,faiss.IndexFlatIP) and index.metric_type==faiss.METRIC_INNER_PRODUCT and
            index.is_trained and index.d==method["dimension"]==config["dimension"] and index.ntotal==len(ids)>0,
            "Expected complete CPU IndexFlatIP")
    for start in range(0,index.ntotal,8192):
        vector_check(index.reconstruct_n(start,min(8192,index.ntotal-start)),index.d)
    return index,ids


def rank_query(index,query,ids):
    query=np.asarray(query,dtype=np.float32).reshape(1,-1)
    vector_check(query,index.d)
    # Search all rows so a tie at rank 10 has a deterministic global resolution.
    scores,positions=index.search(np.ascontiguousarray(query),index.ntotal)
    scores,positions=scores[0],positions[0]
    require(np.isfinite(scores).all() and len(set(map(int,positions)))==index.ntotal and
            (positions>=0).all() and (positions<index.ntotal).all(),"Invalid FAISS search results")
    order=np.lexsort((positions,-scores))[:PROTOCOL["search_k"]]
    return [dict(rank=i+1,chunk_id=ids[int(positions[j])],row_index=int(positions[j]),score=float(scores[j]))
            for i,j in enumerate(order)]


def summarize(records):
    result=dict(query_count=len(records),metrics=macro_average(records))
    for field in ("language","category"):
        values=sorted({r[field] for r in records})
        result["by_"+field]={v:dict(query_count=sum(r[field]==v for r in records),
                                   metrics=macro_average([r for r in records if r[field]==v])) for v in values}
    return result


def evaluate_bundle(root,bundle,methods,split,packaged=False,freeze_path=None):
    require(split in ("dev","test","all"),"Unknown evaluation split")
    if split in ("test","all"):
        approved_manifest(freeze_path or Path(root)/"artifacts/evaluation_freeze/freeze_manifest.approved.json",payload(bundle))
    results=[];summaries=[]
    splits=("dev","test") if split=="all" else (split,)
    queries={}
    for base in splits:
        for family in (base,base+"_variants"):
            spec=bundle["queries"][family]
            folder=safe_path(root,spec["path"])
            require(sha(folder/"manifest.json")==spec["manifest_sha256"],"Query manifest changed")
            manifest=validate_artifact(folder,config=bundle["embedding_config"])
            require(manifest["kind"]=="query" and manifest["name"]==family and manifest["row_count"]==spec["row_count"] and
                    manifest["id_field"]==spec["id_field"] and manifest["ids_file"]=="question_ids.jsonl",
                    "Query embedding contract differs")
            queries[family]=(np.load(folder/"embeddings.npy",mmap_mode="r",allow_pickle=False),
                             list(rows(folder/"question_ids.jsonl")))
    for method in methods:
        index,ids=load_cpu_index(root,method,bundle["embedding_config"])
        valid_ids=set(ids)
        for base in splits:
            for family in (base,base+"_variants"):
                labels=load_labels(root,method["labels"][family],packaged)
                vectors,metadata=queries[family];field=bundle["queries"][family]["id_field"]
                require([r[field] for r in labels]==[r[field] for r in metadata],"Query vector/label order differs")
                group=[]
                for query,label in zip(vectors,labels,strict=True):
                    validate_label(label,valid_ids,base)
                    ranking=rank_query(index,query,ids)
                    record=dict(experiment_id=method["experiment_id"],name=method["name"],split=base,
                                query_family="variants" if family.endswith("_variants") else "primary",
                                query_id=label[field],question_id=label["question_id"],language=label["language"],
                                category=label["category"],ranking=ranking,
                                metrics=query_metrics([r["chunk_id"] for r in ranking],label))
                    results.append(record);group.append(record)
                summaries.append(dict(experiment_id=method["experiment_id"],name=method["name"],split=base,
                                      query_family=group[0]["query_family"],**summarize(group)))
        # Drop the native FAISS allocation before opening the next method's index.
        del index,ids,valid_ids
    return results,summaries


def check_output(root,path):
    root=Path(root).resolve();path=Path(path).resolve()
    protected=[root/"data",root/"configs",root/"scripts",root/"notebooks",root/"docs",
               root/"artifacts",root/"reports/evaluation",root/"reports/indexing",root/"reports/embedding_comparison"]
    require(path!=root and not root.is_relative_to(path),"Output must be a dedicated directory")
    for protected_path in protected:
        require(not path.is_relative_to(protected_path) and not protected_path.is_relative_to(path),
                "Output overlaps protected inputs/artifacts")
    if (root/"package_manifest.json").is_file():
        require(not path.is_relative_to(root),"Write member results outside the read-only package")
    return path


def save_results(output,results,summaries,bundle,freeze,methods,split):
    output=Path(output)
    binding=dict(bundle_sha256=fingerprint(bundle),protocol=PROTOCOL,
                 code_sha256=code_hashes(),
                 freeze_sha256=freeze["payload_sha256"] if freeze else None,
                 experiment_ids=[m["experiment_id"] for m in methods],split=split)
    from evaluation_inputs import jsonl_bytes
    content=jsonl_bytes(results)
    summary=dict(schema_version="retrieval_results_v1",research_eligible=bundle["research_eligible"],
                 binding=binding,results=summaries)
    if output.exists():
        manifest=read(output/"run_manifest.json")
        require(manifest["binding"]==binding,"Existing results belong to another experiment/freeze")
        verify_files(output,manifest["files_sha256"])
        require((output/"per_query.jsonl").read_bytes()==content and read(output/"summary.json")==summary,
                "Existing results differ; use a new output directory")
        return dict(status="reused",output=str(output),query_count=len(results))
    import tempfile
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".retrieval-",dir=output.parent) as temporary:
        stage=Path(temporary)/"result";stage.mkdir()
        (stage/"per_query.jsonl").write_bytes(content)
        atomic_json(stage/"summary.json",summary)
        stream=io.StringIO(newline="")
        writer=csv.DictWriter(stream,fieldnames=["experiment_id","name","split","query_family","query_count",*METRIC_NAMES])
        writer.writeheader()
        for row in summaries:
            writer.writerow({**{k:row[k] for k in ("experiment_id","name","split","query_family","query_count")},**row["metrics"]})
        (stage/"metrics.csv").write_text(stream.getvalue(),encoding="utf-8",newline="")
        atomic_json(stage/"run_manifest.json",dict(schema_version="retrieval_run_v1",status="complete",binding=binding,
                    research_eligible=bundle["research_eligible"],runtime=dict(python=platform.python_version(),
                    numpy=np.__version__,faiss=faiss_module().__version__,device="cpu",threads=1),
                    files_sha256={n:sha(stage/n) for n in ("per_query.jsonl","summary.json","metrics.csv")}))
        stage.rename(output)
    return dict(status="complete",output=str(output),query_count=len(results))
