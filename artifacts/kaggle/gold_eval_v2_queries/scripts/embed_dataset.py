"""One-dataset embedding operations shared by the multi-worker CLI."""
import gc
import hashlib
import importlib
from importlib.metadata import version
import json
from pathlib import Path
import time
from uuid import uuid4

import numpy as np

from embedding_io import atomic_json, fingerprint, id_digest, line_bytes, read, require, rows, sha, validate_artifact, vector_check

PROBE_TEXTS=["A fixed bilingual consistency sample.","Một mẫu tiếng Việt cố định với Unicode 📚."]
CONSISTENCY_MIN_COSINE=0.9999
CONSISTENCY_MAX_ABS=0.005


def format_input(text, kind, config):
    return config["query_prompt"]+text if kind=="query" else text


def tokenizer_for(config):
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(config["model"],revision=config["tokenizer_revision"],padding_side="left",
                                         trust_remote_code=False)


def preflight(job, tokenizer, config):
    counts=[]
    token_ids=hashlib.sha256()
    ids=[]
    texts=[]
    def measure():
        encoded=tokenizer(texts,add_special_tokens=True,truncation=False,padding=False)
        for identity,tokens in zip(ids,encoded["input_ids"],strict=True):
            length=len(tokens)
            require(length<=config["max_sequence_length"],f"Truncation blocked for {identity}: {length} tokens")
            counts.append(length)
            token_ids.update(line_bytes(tokens))
        texts.clear()
        ids.clear()
    for row in rows(job["input_path"]):
        ids.append(row[job["id_field"]])
        texts.append(format_input(row["text"],job["kind"],config))
        if len(texts)==128:
            measure()
    if texts:
        measure()
    require(len(counts)==job["row_count"],"Preflight row count differs")
    return dict(count=len(counts),min=min(counts),max=max(counts),mean=float(np.mean(counts)),
                total=sum(counts),truncated_rows=0,special_tokens_included=True,token_ids_sha256=token_ids.hexdigest())


class QwenEncoder:
    def __init__(self, config, device):
        import torch
        from transformers import AutoModel
        self.torch=torch
        self.device=device
        self.config=config
        if device!="cpu":
            torch.cuda.set_device(torch.device(device))
        torch.manual_seed(config["seed"])
        self.tokenizer=tokenizer_for(config)
        dtype=torch.float32 if device=="cpu" else torch.float16
        self.model=AutoModel.from_pretrained(config["model"],revision=config["model_revision"],trust_remote_code=False,
                    torch_dtype=dtype,attn_implementation=config["attention_backend"]).to(device).eval()
        self.model.config.use_cache=False
        require(self.model.config.hidden_size==config["dimension"] and
                self.model.config.max_position_embeddings>=config["max_sequence_length"],"Loaded model configuration differs")
        backend=getattr(self.model.config,"_attn_implementation",None)
        require(backend==config["attention_backend"],f"Unexpected attention backend: {backend}")
        if device!="cpu":
            torch.cuda.reset_peak_memory_stats(device)

    def encode(self, texts):
        torch=self.torch
        inputs=self.tokenizer(texts,padding=True,truncation=False,add_special_tokens=True,return_tensors="pt")
        require(inputs["input_ids"].shape[1]<=self.config["max_sequence_length"],"Runtime truncation guard")
        inputs={k:v.to(self.device) for k,v in inputs.items()}
        with torch.inference_mode():
            output=self.model(**inputs,use_cache=False)
            hidden=output.last_hidden_state
            # Left-padded batches have their final real token at the final column.
            require(bool((inputs["attention_mask"][:,-1]==1).all()),"Unexpected padding layout")
            pooled=hidden[:,-1].float()
            result=torch.nn.functional.normalize(pooled,p=2,dim=1).cpu().numpy()
        return result.astype(np.float32,copy=False)

    def recover_oom(self):
        gc.collect()
        if self.device!="cpu":
            self.torch.cuda.empty_cache()

    def telemetry(self):
        torch=self.torch
        return dict(device=self.device,gpu_name=torch.cuda.get_device_name(self.device) if self.device!="cpu" else "CPU",
                    peak_allocated_bytes=torch.cuda.max_memory_allocated(self.device) if self.device!="cpu" else None,
                    peak_reserved_bytes=torch.cuda.max_memory_reserved(self.device) if self.device!="cpu" else None,
                    torch_version=torch.__version__,cuda_version=torch.version.cuda,
                    compute_capability=list(torch.cuda.get_device_capability(self.device)) if self.device!="cpu" else None,
                    total_vram_bytes=torch.cuda.get_device_properties(self.device).total_memory if self.device!="cpu" else None,
                    transformers_version=version("transformers"),attention_backend=self.config["attention_backend"])


def plan_shards(job, shard_size, config_fingerprint):
    require(shard_size>0,"Shard size must be positive")
    result=[]
    start_row=start_byte=0
    h=hashlib.sha256()
    id_hash=hashlib.sha256()
    with Path(job["input_path"]).open("rb") as stream:
        for index,line in enumerate(stream):
            row=json.loads(line)
            h.update(line)
            id_hash.update(line_bytes({job["id_field"]:row[job["id_field"]]}))
            end_byte=stream.tell()
            if index-start_row+1==shard_size:
                result.append(dict(job=job["name"],shard_id=len(result),start_row=start_row,end_row=index+1,
                                   start_byte=start_byte,end_byte=end_byte,input_sha256=h.hexdigest(),
                                   row_ids_sha256=id_hash.hexdigest(),config_fingerprint=config_fingerprint))
                start_row,start_byte=index+1,end_byte
                h,id_hash=hashlib.sha256(),hashlib.sha256()
        total=index+1 if "index" in locals() else 0
    if total>start_row:
        result.append(dict(job=job["name"],shard_id=len(result),start_row=start_row,end_row=total,
                           start_byte=start_byte,end_byte=end_byte,input_sha256=h.hexdigest(),
                           row_ids_sha256=id_hash.hexdigest(),config_fingerprint=config_fingerprint))
    require(total==job["row_count"],"Shard plan count differs")
    return result


def shard_rows(job, shard):
    with Path(job["input_path"]).open("rb") as f:
        f.seek(shard["start_byte"])
        data=f.read(shard["end_byte"]-shard["start_byte"])
    require(hashlib.sha256(data).hexdigest()==shard["input_sha256"],"Shard input changed")
    result=[json.loads(line) for line in data.splitlines()]
    require(len(result)==shard["end_row"]-shard["start_row"] and
            id_digest(result,job["id_field"])==shard["row_ids_sha256"],"Shard IDs differ")
    return result


def shard_folder(output, shard):
    return Path(output)/"checkpoints"/shard["job"]/f"shard_{shard['shard_id']:06d}"


def inspect_checkpoint(folder, shard, dimension):
    checkpoint=Path(folder)/"checkpoint.json"
    if not checkpoint.exists():
        return dict(shard=shard,completed_rows=0,batches=[],status="pending",oom_events=[])
    state=read(checkpoint)
    require(state["shard"]==shard,"Checkpoint configuration/input differs")
    position=shard["start_row"]
    for batch in state["batches"]:
        require(batch["start_row"]==position and batch["end_row"]>position,"Checkpoint gap or duplicate batch")
        file=Path(folder)/batch["file"]
        require(file.parent==Path(folder) and sha(file)==batch["sha256"],"Checkpoint batch checksum differs")
        vector=np.load(file,mmap_mode="r",allow_pickle=False)
        vector_check(vector,dimension)
        require(len(vector)==batch["end_row"]-position,"Checkpoint batch rows differ")
        position=batch["end_row"]
    require(position-shard["start_row"]==state["completed_rows"] and position<=shard["end_row"],"Invalid committed rows")
    require(state["status"]!="complete" or position==shard["end_row"],"Premature complete checkpoint")
    return state


def is_oom(exc):
    # PyTorch CUDA OOM and test encoders both use this explicit exception name.
    return type(exc).__name__=="OutOfMemoryError"


def process_shard(job, shard, output, config, execution, encoder, deadline=float("inf"),worker_id=0):
    folder=shard_folder(output,shard)
    folder.mkdir(parents=True,exist_ok=True)
    state=inspect_checkpoint(folder,shard,config["dimension"])
    if state["status"]=="complete":
        return state
    data=shard_rows(job,shard)
    batch_size=state.get("current_batch_size",execution["initial_batch_size"])
    require(batch_size>=execution["minimum_batch_size"]>0,"Invalid batch size")
    started=time.perf_counter()
    while state["completed_rows"]<len(data):
        if time.time()>=deadline:
            state.update(status="partial",current_batch_size=batch_size,assigned_worker=worker_id)
            atomic_json(folder/"checkpoint.json",state)
            return state
        offset=state["completed_rows"]
        batch=data[offset:offset+batch_size]
        texts=[format_input(r["text"],job["kind"],config) for r in batch]
        tick=time.perf_counter()
        try:
            vectors=encoder.encode(texts)
        except Exception as exc:
            if not is_oom(exc) or not execution["auto_reduce_batch_size"] or batch_size<=execution["minimum_batch_size"]:
                state.update(status="failed",error=str(exc),assigned_worker=worker_id)
                atomic_json(folder/"checkpoint.json",state)
                raise
            # Leave the exception frame before releasing cached allocator blocks.
            oom_message=str(exc)
        else:
            oom_message=None
        if oom_message is not None:
            encoder.recover_oom()
            previous=batch_size
            batch_size=max(execution["minimum_batch_size"],batch_size//2)
            state["oom_events"].append(dict(row=offset,from_batch=previous,to_batch=batch_size,message=oom_message))
            state["current_batch_size"]=batch_size
            atomic_json(folder/"checkpoint.json",state)
            continue
        state["inference_seconds"]=state.get("inference_seconds",0.)+time.perf_counter()-tick
        vector_check(vectors,config["dimension"])
        require(len(vectors)==len(batch),"Encoder returned missing vectors")
        tick=time.perf_counter()
        name=f"batch_{offset:06d}_{uuid4().hex}.npy"
        target=folder/name
        with target.open("xb") as f:
            np.save(f,vectors,allow_pickle=False)
            f.flush()
            import os
            os.fsync(f.fileno())
        require(sha(target),"Batch checksum unavailable")
        vector_check(np.load(target,mmap_mode="r",allow_pickle=False),config["dimension"])
        state["batches"].append(dict(file=name,sha256=sha(target),start_row=shard["start_row"]+offset,
                                    end_row=shard["start_row"]+offset+len(batch)))
        state["completed_rows"]+=len(batch)
        state.update(current_batch_size=batch_size,assigned_worker=worker_id,
                     status="complete" if state["completed_rows"]==len(data) else "partial")
        state["checkpoint_seconds"]=state.get("checkpoint_seconds",0.)+time.perf_counter()-tick
        atomic_json(folder/"checkpoint.json",state)
    state.update(runtime_seconds=state.get("runtime_seconds",0.)+time.perf_counter()-started)
    atomic_json(folder/"checkpoint.json",state)
    return state


def merge(job, shards, output, config, token_statistics=None):
    root=Path(output)
    destination=root/("documents" if job["kind"]=="document" else "queries")/job["name"]
    if (destination/"manifest.json").exists():
        return validate_artifact(destination,job,config),"reused"
    require(not destination.exists(),"Incomplete merge destination must be preserved; choose a new output")
    destination.parent.mkdir(parents=True,exist_ok=True)
    import tempfile
    stage=Path(tempfile.mkdtemp(prefix="."+job["name"]+"-merge-",dir=destination.parent))
    matrix=np.lib.format.open_memmap(stage/"embeddings.npy",mode="w+",dtype=np.float32,
                                     shape=(job["row_count"],config["dimension"]))
    position=0
    for shard in sorted(shards,key=lambda s:s["start_row"]):
        require(shard["start_row"]==position,"Shard gap or overlap")
        folder=shard_folder(root,shard)
        state=inspect_checkpoint(folder,shard,config["dimension"])
        require(state["status"]=="complete","Missing complete shard")
        for batch in state["batches"]:
            start,end=batch["start_row"],batch["end_row"]
            matrix[start:end]=np.load(folder/batch["file"],mmap_mode="r",allow_pickle=False)
        position=shard["end_row"]
    require(position==job["row_count"],"Missing final shard")
    matrix.flush()
    del matrix
    ids_file="chunk_ids.jsonl" if job["kind"]=="document" else "question_ids.jsonl"
    with (stage/ids_file).open("wb") as f:
        for i,row in enumerate(rows(job["input_path"])):
            metadata={k:v for k,v in row.items() if k!="text"}
            f.write(line_bytes(dict(row_index=i,**metadata)))
    manifest=dict(schema_version="embedding_v1",status="complete",validation_status="passed",
                  name=job["name"],kind=job["kind"],experiment_id=job.get("experiment_id"),
                  input_sha256=job["input_sha256"],source_sha256=job["source_sha256"],row_count=job["row_count"],
                  id_field=job["id_field"],ids_file=ids_file,row_ids_sha256=job["row_ids_sha256"],
                  dimension=config["dimension"],storage_dtype="float32",normalization="L2",norm_atol=1e-4,
                  embedding_config=config,config_fingerprint=fingerprint(config),
                  token_preflight=token_statistics,
                  files_sha256={n:sha(stage/n) for n in ("embeddings.npy",ids_file)})
    atomic_json(stage/"manifest.json",manifest)
    validate_artifact(stage,job,config)
    stage.rename(destination)
    return manifest,"complete"


def worker(task_queue, result_queue, config, execution, output, device, worker_id, deadline, factory=None):
    started=time.perf_counter()
    try:
        encoder_type=QwenEncoder
        if factory:
            module,name=factory.split(":")
            encoder_type=getattr(importlib.import_module(module),name)
        encoder=encoder_type(config,device)
        result_queue.put(dict(event="ready",worker=worker_id,load_seconds=time.perf_counter()-started,
                              probe=encoder.encode(PROBE_TEXTS).tolist(),telemetry=encoder.telemetry()))
    except Exception as exc:
        result_queue.put(dict(event="startup_failed",worker=worker_id,error=repr(exc)))
        return
    while True:
        task=task_queue.get()
        if task is None:
            return
        job,shard=task
        try:
            previous=inspect_checkpoint(shard_folder(output,shard),shard,config["dimension"])
            task_started=time.perf_counter()
            task_started_utc=time.time()
            state=process_shard(job,shard,output,config,execution,encoder,deadline,worker_id)
            result_queue.put(dict(event="shard",worker=worker_id,job=job["name"],shard=shard,
                                  status=state["status"],completed_rows=state["completed_rows"],
                                  newly_encoded_rows=state["completed_rows"]-previous["completed_rows"],
                                  active_seconds=time.perf_counter()-task_started,
                                  started_at=task_started_utc,finished_at=time.time(),
                                  oom_count=len(state["oom_events"]),inference_seconds=state.get("inference_seconds",0),
                                  checkpoint_seconds=state.get("checkpoint_seconds",0),telemetry=encoder.telemetry()))
        except Exception as exc:
            result_queue.put(dict(event="shard",worker=worker_id,job=job["name"],shard=shard,status="failed",error=repr(exc)))


def main():
    # The same orchestration can select one named dataset.
    from embed_all_datasets import main as all_main
    all_main(single_dataset=True)


if __name__=="__main__":
    main()
