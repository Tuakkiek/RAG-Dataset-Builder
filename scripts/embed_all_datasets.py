"""Persistent spawned GPU workers, dynamic shard scheduling, safe resume and merge."""
import argparse
import csv
import io
import json
import multiprocessing
from pathlib import Path
import queue
import subprocess
import sys
import time

import numpy as np

from embedding_io import atomic_json, copy_immutable, exclusive_lock, fingerprint, line_bytes, read, require, rows, safe_path, sha, source_directory, validate_artifact, vector_check, verify_files
from embed_dataset import CONSISTENCY_MAX_ABS, CONSISTENCY_MIN_COSINE, inspect_checkpoint, merge, plan_shards, preflight, shard_folder, tokenizer_for, worker

ROOT=Path(__file__).resolve().parents[1]
DEFAULT_PACKAGE=ROOT/"artifacts/kaggle/rag_embedding_all_v2"
DEFAULT_OUTPUT=ROOT/"artifacts/embedding_runs/all_v1"


def verify_package(package):
    manifest=read(package/"package_manifest.json")
    require(manifest["schema_version"]=="embedding_package_v1","Unsupported embedding package")
    verify_files(package,manifest["files_sha256"])
    require(fingerprint(manifest["embedding_config"])==manifest["config_fingerprint"],"Package fingerprint differs")
    return manifest


def detect_devices(num_gpus, device):
    require(num_gpus>=1,"num-gpus must be positive")
    if device=="cpu":
        return ["cpu"]
    code="import torch,json; print(json.dumps({'available':torch.cuda.is_available(),'count':torch.cuda.device_count(),'torch':torch.__version__,'cuda':torch.version.cuda}))"
    info=json.loads(subprocess.check_output([sys.executable,"-c",code],encoding="utf-8"))
    require(info["available"] and info["count"]>=num_gpus,f"Requested {num_gpus} GPUs; detected {info}")
    return [f"cuda:{i}" for i in range(num_gpus)]


def compare_probes(reference, candidate):
    left,right=np.asarray(reference,dtype=np.float32),np.asarray(candidate,dtype=np.float32)
    require(left.shape==right.shape,"GPU consistency dimension differs")
    vector_check(left,left.shape[1])
    vector_check(right,right.shape[1])
    cosine=np.sum(left*right,axis=1)
    difference=float(np.max(np.abs(left-right)))
    require(float(np.min(cosine))>=CONSISTENCY_MIN_COSINE and difference<=CONSISTENCY_MAX_ABS,
            f"GPU consistency failed: cosine={cosine.tolist()}, max_abs={difference}")
    return dict(min_cosine=float(np.min(cosine)),max_absolute_error=difference,
                min_cosine_tolerance=CONSISTENCY_MIN_COSINE,max_absolute_tolerance=CONSISTENCY_MAX_ABS)


def schedule(tasks, output, config, execution, devices, deadline, factory=None, previous_probes=None):
    context=multiprocessing.get_context("spawn")
    results=context.Queue()
    queues=[context.Queue() for _ in devices]
    workers=[context.Process(target=worker,args=(queues[i],results,config,execution,str(output),device,i,deadline,factory))
             for i,device in enumerate(devices)]
    pending=iter(tasks)
    assigned={}
    ready={}
    events=[]
    probes=[]
    exhausted=False
    failures=[]
    try:
        for process in workers:
            process.start()
        # Verify every model replica before any worker receives a shard.
        while len(ready)<len(workers):
            try:
                event=results.get(timeout=1)
            except queue.Empty:
                require(all(w.is_alive() for w in workers),"GPU worker exited during startup")
                if time.time()>=deadline:
                    return dict(events=[],workers=[],probes=[],status="partial",failures=[])
                continue
            require(event["event"]=="ready",f"Worker initialization failed: {event}")
            ready[event["worker"]]=event
            probes.append(event["probe"])
        for probe in probes[1:]:
            compare_probes(probes[0],probe)
        stored_probe=Path(output)/"replica_probes.json"
        if stored_probe.exists():
            compare_probes(read(stored_probe)["probes"][0],probes[0])
        if previous_probes:
            compare_probes(previous_probes[0],probes[0])
        atomic_json(stored_probe,dict(config_fingerprint=fingerprint(config),probes=probes,
                                     workers=list(ready.values())))
        def dispatch(index):
            nonlocal exhausted
            if exhausted or time.time()>=deadline:
                return
            task=next(pending,None)
            if task is None:
                exhausted=True
                return
            assigned[index]=task
            queues[index].put(task)
        for i in ready:
            dispatch(i)
        while assigned:
            try:
                event=results.get(timeout=1)
            except queue.Empty:
                dead=[i for i in assigned if not workers[i].is_alive()]
                for i in dead:
                    task=assigned.pop(i)
                    failures.append(dict(worker=i,job=task[0]["name"],error="Worker process exited",shard=task[1]))
                continue
            i=event["worker"]
            require(i in assigned and event["event"]=="shard","Unexpected worker result")
            assigned.pop(i)
            events.append(event)
            print(f"{event['job']} shard {event['shard']['shard_id']}: {event['status']} (worker {i})",flush=True)
            if event["status"]=="failed":
                failures.append(event)
            if event["status"]=="complete":
                dispatch(i)
        status="failed" if failures else "partial" if not exhausted else "complete"
        return dict(events=events,workers=list(ready.values()),probes=probes,status=status,failures=failures)
    finally:
        for q in queues:
            q.put(None)
        for w in workers:
            if w.pid:
                w.join(timeout=5)
                if w.is_alive():
                    w.terminate()
                    w.join(timeout=5)
        for q in queues+[results]:
            q.close()
            q.cancel_join_thread()


def restore(previous, output, expected):
    previous,output=Path(previous),Path(output)
    state=read(previous/"run_manifest.json")
    require(state["run_fingerprint"]==expected,"Cross-session resume configuration/input differs")
    config=state["embedding_config"]
    for plans in state["plans"].values():
        for shard in plans:
            folder=shard_folder(previous,shard)
            checkpoint=folder/"checkpoint.json"
            if not checkpoint.exists():
                continue
            committed=inspect_checkpoint(folder,shard,config["dimension"])
            for name in ("checkpoint.json",*[b["file"] for b in committed["batches"]]):
                copy_immutable(folder/name,shard_folder(output,shard)/name)
    for entry in state.get("artifacts",[]):
        source=safe_path(previous,entry["path"])
        validate_artifact(source,config=config)
        target=safe_path(output,entry["path"])
        for name in ("manifest.json",*entry["manifest"]["files_sha256"]):
            copy_immutable(source/name,target/name)
    copy_immutable(previous/"resolved_config.json",output/"resolved_config.json")
    if (previous/"replica_probes.json").exists():
        copy_immutable(previous/"replica_probes.json",output/"replica_probes.json")
    return state


def pilot_jobs(jobs, output, limit):
    docs=[j for j in jobs if j["kind"]=="document"]
    require(limit>0 and docs,"Pilot requires document rows")
    result=[]
    remaining=limit
    for number,job in enumerate(docs):
        size=min(job["row_count"],max(1,remaining//(len(docs)-number)))
        records=list(rows(job["input_path"]))
        # Evenly cover the deterministic length ordering, including both extremes.
        ordered=sorted(enumerate(records),key=lambda pair:(len(pair[1]["text"]),pair[0]))
        selected=sorted({ordered[int(i)][0] for i in np.linspace(0,len(ordered)-1,size)})
        target=Path(output)/"pilot_inputs"/(job["name"]+".jsonl")
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("wb") as f:
            for i in selected:
                f.write(line_bytes(records[i]))
        item=dict(job,input_path=str(target),input_sha256=sha(target),row_count=len(selected))
        from embedding_io import id_digest
        item["row_ids_sha256"]=id_digest(rows(target),job["id_field"])
        item.pop("existing_artifact",None)
        result.append(item)
        remaining-=len(selected)
        if remaining<=0:
            break
    return result


def run(package, output, selected=None, query_only=False, include_queries=True, include_variants=True, split="all",
        num_gpus=2, device="cuda", initial_batch_size=None, shard_size=None, max_runtime_minutes=None,
        shutdown_buffer_minutes=None, resume_from=None, pilot=False, limit=500, validate_only=False, dry=False,
        encoder_factory=None, test_tokenizer=None, test_devices=None):
    package,output=Path(package).resolve(),Path(output).resolve()
    require(not output.is_relative_to(package) and not package.is_relative_to(output),"Package and run output must be separate")
    manifest=verify_package(package)
    config=dict(manifest["embedding_config"])
    if device=="cpu":
        config["inference_dtype"]="float32"
    if encoder_factory:
        config["test_only_mock"]=True
    execution=dict(manifest["execution"])
    for key,value in (("initial_batch_size",initial_batch_size),("shard_size",shard_size),
                      ("max_runtime_minutes",max_runtime_minutes),("shutdown_buffer_minutes",shutdown_buffer_minutes)):
        if value is not None:
            execution[key]=value
    require(execution["initial_batch_size"]>=execution["minimum_batch_size"]>0 and execution["shard_size"]>0,
            "Invalid execution settings")
    require(execution["max_runtime_minutes"]>=execution["shutdown_buffer_minutes"]>=0,"Invalid runtime limit")
    config_hash=fingerprint(config)
    jobs=[]
    for j in manifest["jobs"]:
        if j["kind"]=="document":
            if query_only or selected and j["name"] not in selected and j.get("experiment_id") not in selected:
                continue
        elif not include_queries or pilot or split!="all" and j["name"].split("_")[0]!=split or not include_variants and j["name"].endswith("_variants"):
            continue
        jobs.append(dict(j,input_path=str(safe_path(package,j["input_path"]))))
    if selected:
        known={j["name"] for j in manifest["jobs"]}|{j.get("experiment_id") for j in manifest["jobs"]}
        require(set(selected)<=known,"Unknown dataset selection")
    require(jobs,"No embedding jobs selected")
    if dry:
        return dict(status="pending",mode="dry-run",jobs=[{k:j[k] for k in ("name","row_count","kind")} for j in jobs],
                    estimated_vector_bytes=sum(j["row_count"] for j in jobs)*config["dimension"]*4)
    if validate_only:
        state=read(output/"run_manifest.json")
        require(state["embedding_config"]==config,"Run configuration differs")
        require(state["package_sha256"]==sha(package/"package_manifest.json"),"Run package differs")
        expected_jobs=state["jobs"] if state["pilot"] else jobs
        expected_plans={j["name"]:plan_shards(j,state["execution"]["shard_size"],config_hash) for j in expected_jobs}
        require(state["plans"]==expected_plans,"Stored shard plan differs from input")
        require([{k:v for k,v in j.items() if k!="input_path"} for j in state["jobs"]]==
                [{k:v for k,v in j.items() if k!="input_path"} for j in expected_jobs],"Stored job contract differs")
        require(state["status"]!="complete" or {a["name"] for a in state["artifacts"]}=={j["name"] for j in expected_jobs},
                "Completed run has missing artifacts")
        for artifact in state["artifacts"]:
            job=next(j for j in expected_jobs if j["name"]==artifact["name"])
            stored=validate_artifact(safe_path(output,artifact["path"]),job,config)
            require(stored==artifact["manifest"],"Artifact and run manifest differ")
        for plans in state["plans"].values():
            for shard in plans:
                inspect_checkpoint(shard_folder(output,shard),shard,config["dimension"])
        require(state["status"] in ("complete","partial"),"Run failed or blocked")
        return dict(status="passed",run_status=state["status"],artifacts=len(state["artifacts"]),
                    ready_for_task04=state["ready_for_task04"])
    started=time.time()
    deadline=started+60*(execution["max_runtime_minutes"]-execution["shutdown_buffer_minutes"])
    with exclusive_lock(output):
        if pilot:
            jobs=pilot_jobs(jobs,output,limit)
        plans={j["name"]:plan_shards(j,execution["shard_size"],config_hash) for j in jobs}
        # Absolute mount locations are deliberately excluded from cross-session identity.
        identity=dict(config=config,plans=plans,jobs=[{k:v for k,v in j.items() if k!="input_path"} for j in jobs],
                      package_sha256=sha(package/"package_manifest.json"),pilot=pilot)
        identity_hash=fingerprint(identity)
        old=None
        if (output/"run_manifest.json").exists():
            old=read(output/"run_manifest.json")
            require(old["run_fingerprint"]==identity_hash,"Resume data/configuration/shard layout differs")
        if resume_from:
            with source_directory(resume_from) as source:
                found=list(source.rglob("run_manifest.json"))
                require(len(found)==1,"Expected one previous run manifest")
                old=restore(found[0].parent,output,identity_hash)
        resolved_path=output/"resolved_config.json"
        if resolved_path.exists():
            require(read(resolved_path)==config,"Resolved configuration changed")
        else:
            atomic_json(resolved_path,config)
        state=dict(schema_version="embedding_run_v1",status="pending",run_fingerprint=identity_hash,
                   package_sha256=sha(package/"package_manifest.json"),embedding_config=config,config_fingerprint=config_hash,
                   jobs=jobs,plans=plans,pilot=pilot,artifacts=[],failures=[],ready_for_task04=False,execution=execution)
        atomic_json(output/"run_manifest.json",state)
        try:
            tokenizer=test_tokenizer
            tick=time.time()
            token_stats={}
            for job in jobs:
                destination=output/("documents" if job["kind"]=="document" else "queries")/job["name"]
                reusable=destination if (destination/"manifest.json").exists() else (
                    safe_path(package,job["existing_artifact"]) if "existing_artifact" in job else None)
                cached=validate_artifact(reusable,job,config).get("token_preflight") if reusable else None
                if cached:
                    token_stats[job["name"]]=cached
                else:
                    tokenizer=tokenizer or tokenizer_for(config)
                    token_stats[job["name"]]=preflight(job,tokenizer,config)
            preflight_seconds=time.time()-tick
            if old and "token_preflight" in old:
                require(old["token_preflight"]==token_stats,"Tokenizer output differs from the previous run")
            state["token_preflight"]=token_stats
            atomic_json(output/"run_manifest.json",state)
            tasks=[]
            for job in jobs:
                destination=output/("documents" if job["kind"]=="document" else "queries")/job["name"]
                if "existing_artifact" in job and not destination.exists():
                    source=safe_path(package,job["existing_artifact"])
                    artifact=validate_artifact(source,job,config)
                    for name in ("manifest.json",*artifact["files_sha256"]):
                        copy_immutable(source/name,destination/name)
                if (destination/"manifest.json").exists():
                    artifact=validate_artifact(destination,job,config)
                    state["artifacts"].append(dict(name=job["name"],kind=job["kind"],path=destination.relative_to(output).as_posix(),
                                                   status="reused",manifest=artifact))
                    continue
                for shard in plans[job["name"]]:
                    checkpoint=inspect_checkpoint(shard_folder(output,shard),shard,config["dimension"])
                    if checkpoint["status"]!="complete":
                        tasks.append((job,shard))
            # Avoid model loading when all selected artifacts already exist.
            telemetry=dict(status="complete",events=[],workers=[],probes=old.get("probes",[]) if old else [],failures=[])
            if tasks and time.time()<deadline:
                devices=test_devices or detect_devices(num_gpus,device)
                telemetry=schedule(tasks,output,config,execution,devices,deadline,encoder_factory,old.get("probes") if old else None)
            elif tasks:
                telemetry["status"]="partial"
            state["probes"]=telemetry["probes"]
            state["failures"]=telemetry["failures"]
            tick=time.time()
            for job in jobs:
                if any(a["name"]==job["name"] for a in state["artifacts"]):
                    continue
                if all(inspect_checkpoint(shard_folder(output,s),s,config["dimension"])["status"]=="complete" for s in plans[job["name"]]):
                    artifact,status=merge(job,plans[job["name"]],output,config,token_stats[job["name"]])
                    prefix="documents" if job["kind"]=="document" else "queries"
                    state["artifacts"].append(dict(name=job["name"],kind=job["kind"],path=f"{prefix}/{job['name']}",status=status,manifest=artifact))
            merge_seconds=time.time()-tick
            state["status"]="failed" if state["failures"] else "complete" if len(state["artifacts"])==len(jobs) else "partial"
            actual_names={a["name"] for a in state["artifacts"]}
            full_names={j["name"] for j in manifest["jobs"]}
            state["ready_for_task04"]=state["status"]=="complete" and actual_names==full_names and not pilot and not encoder_factory
            state.update(token_preflight=token_stats,probes=telemetry["probes"])
            elapsed=time.time()-started
            stats=runtime_statistics(state,output,elapsed,telemetry)
            telemetry["summary"]=[]
            for replica in telemetry["workers"]:
                events=[e for e in telemetry["events"] if e["worker"]==replica["worker"]]
                active=sum(e.get("active_seconds",0) for e in events)
                vectors=sum(e.get("newly_encoded_rows",0) for e in events)
                telemetry["summary"].append(dict(worker_id=replica["worker"],gpu_name=replica["telemetry"]["gpu_name"],
                    processed_shards=len(events),processed_vectors=vectors,active_seconds=active,
                    vectors_per_second=vectors/active if active else None,load_seconds=replica["load_seconds"],
                    peak_allocated_bytes=max((e.get("telemetry",{}).get("peak_allocated_bytes") or 0 for e in events),default=0),
                    peak_reserved_bytes=max((e.get("telemetry",{}).get("peak_reserved_bytes") or 0 for e in events),default=0),
                    errors=sum(e["status"]=="failed" for e in events)))
            atomic_json(output/"gpu_worker_stats.json",telemetry)
            atomic_json(output/"runtime_stats.json",dict(total_seconds=elapsed,preflight_seconds=preflight_seconds,
                        merge_validation_seconds=merge_seconds,total_vectors_per_second=sum(e.get("newly_encoded_rows",0) for e in telemetry["events"])/elapsed))
            atomic_json(output/"embedding_comparison.json",stats)
            fields=("chunk_count","successful_vectors","dimension","output_bytes","inference_seconds",
                    "wall_vectors_per_second","oom_count","failed_vectors","reused_vectors","validation_status")
            names=[j["name"] for j in jobs if j["kind"]=="document"]
            table=[["Metric",*names]]+[[field,*[stats[n][field] for n in names]] for field in fields]
            buffer=io.StringIO(newline="")
            csv.writer(buffer,lineterminator="\n").writerows(table)
            (output/"embedding_comparison.csv").write_text(buffer.getvalue(),encoding="utf-8",newline="\n")
            markdown=["# Embedding run", "", "| "+" | ".join(table[0])+" |",
                      "|"+"|".join(["---"]*len(table[0]))+"|"]
            markdown += ["| "+" | ".join(map(str,row))+" |" for row in table[1:]]
            (output/"report.md").write_text("\n".join(markdown)+"\n",encoding="utf-8",newline="\n")
            atomic_json(output/"validation_summary.json",dict(status=state["status"],ready_for_task04=state["ready_for_task04"],
                        validated_artifacts=[a["name"] for a in state["artifacts"]],failures=state["failures"],
                        norm_atol=1e-4,gpu_consistency_min_cosine=CONSISTENCY_MIN_COSINE,
                        gpu_consistency_max_absolute_error=CONSISTENCY_MAX_ABS))
            atomic_json(output/"embeddings_manifest.json",dict(schema_version="embedding_v1",status=state["status"],
                        ready_for_task04=state["ready_for_task04"],embedding_config=config,documents=[a for a in state["artifacts"] if a["kind"]=="document"],
                        queries=[a for a in state["artifacts"] if a["kind"]=="query"]))
            atomic_json(output/"queries/query_embeddings_manifest.json",dict(status=state["status"],
                        embedding_config=config,queries=[a for a in state["artifacts"] if a["kind"]=="query"]))
        except Exception as exc:
            state.update(status="failed",failures=state["failures"]+[dict(error=repr(exc))])
            atomic_json(output/"run_manifest.json",state)
            atomic_json(output/"resume_manifest.json",state)
            raise
        atomic_json(output/"run_manifest.json",state)
        atomic_json(output/"resume_manifest.json",state)
        return state


def runtime_statistics(state, output, elapsed, telemetry):
    result={}
    for job in state["jobs"]:
        checkpoints=[inspect_checkpoint(shard_folder(output,s),s,state["embedding_config"]["dimension"]) for s in state["plans"][job["name"]]]
        artifact=next((a for a in state["artifacts"] if a["name"]==job["name"]),None)
        events=[e for e in telemetry["events"] if e["job"]==job["name"] and "started_at" in e]
        wall=max(e["finished_at"] for e in events)-min(e["started_at"] for e in events) if events else None
        result[job["name"]]=dict(chunk_count=job["row_count"],successful_vectors=job["row_count"] if artifact else sum(c["completed_rows"] for c in checkpoints),
            failed_vectors="not_available" if state["failures"] else 0,reused_vectors=job["row_count"] if artifact and artifact["status"]=="reused" else 0,
            dimension=state["embedding_config"]["dimension"],token_statistics=state["token_preflight"][job["name"]],
            initial_batch_size=state["execution"]["initial_batch_size"],actual_batch_sizes=sorted({c.get("current_batch_size",state["execution"]["initial_batch_size"]) for c in checkpoints}),
            oom_count=sum(len(c["oom_events"]) for c in checkpoints),inference_seconds=sum(c.get("inference_seconds",0) for c in checkpoints),
            dataset_wall_seconds=wall,wall_vectors_per_second=sum(e.get("newly_encoded_rows",0) for e in events)/wall if wall else "not_measured",
            shard_count=len(checkpoints),completed_shards=sum(c["status"]=="complete" for c in checkpoints),
            output_bytes=sum(p.stat().st_size for p in safe_path(output,artifact["path"]).iterdir() if p.is_file()) if artifact else 0,
            validation_status="passed" if artifact else "pending",gpu_utilization="not_measured")
    return result


def main(single_dataset=False, queries=False):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package",type=Path,default=DEFAULT_PACKAGE)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--methods",nargs="+")
    if single_dataset:
        parser.add_argument("--method",required=True)
    parser.add_argument("--num-gpus",type=int,default=2)
    parser.add_argument("--device",choices=["cuda","cpu"],default="cuda")
    parser.add_argument("--initial-batch-size",type=int)
    parser.add_argument("--shard-size",type=int)
    parser.add_argument("--max-runtime-minutes",type=float)
    parser.add_argument("--shutdown-buffer-minutes",type=float)
    parser.add_argument("--resume",action="store_true")
    parser.add_argument("--resume-from",type=Path)
    parser.add_argument("--pilot",action="store_true")
    parser.add_argument("--limit",type=int,default=500)
    parser.add_argument("--no-queries",action="store_true")
    parser.add_argument("--include-variants",action="store_true")
    parser.add_argument("--split",choices=["dev","test","all"],default="all")
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--validate-only",action="store_true")
    modes.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    result=run(args.package,args.output or (DEFAULT_OUTPUT.parent/"pilot" if args.pilot else DEFAULT_OUTPUT),
               selected=[args.method] if single_dataset else args.methods,query_only=queries,
               include_queries=not args.no_queries,include_variants=args.include_variants or not queries,split=args.split,
               num_gpus=args.num_gpus,device=args.device,initial_batch_size=args.initial_batch_size,shard_size=args.shard_size,
               max_runtime_minutes=args.max_runtime_minutes,shutdown_buffer_minutes=args.shutdown_buffer_minutes,
               resume_from=args.resume_from,pilot=args.pilot,limit=args.limit,validate_only=args.validate_only,dry=args.dry_run)
    print(json.dumps(dict(status=result["status"],ready_for_task04=result.get("ready_for_task04",False))))
    require(result["status"]!="failed","Embedding run failed")


if __name__=="__main__":
    main()
