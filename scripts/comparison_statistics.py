"""Predeclared paired analyses; official retrieval metrics remain in retrieval_metrics.py."""
import hashlib
import math

import numpy as np

from embedding_io import require
from retrieval_metrics import METRIC_NAMES,macro_average

ANALYSIS_PLAN=dict(
    schema_version="centralized_analysis_v1",baseline="CH01",
    primary_unit="Gold Question ID; primary queries only",
    variants="supplementary; bootstrap clusters by original Question ID",
    bootstrap=dict(replicates=10000,seed=20261203,confidence=0.95,method="paired percentile",
                   quantile_method="linear",batch_size=512),
    multiplicity=dict(method="Bonferroni",comparisons=20,scope="4 methods x 5 metrics within each primary split"),
    tie_epsilon=1e-12,metric_validation_atol=1e-12,
    official_metrics=list(METRIC_NAMES),overall_score=None,
    selection="Dev only; no configuration tuning after viewing Test",
    context_size="sum of retrieved text characters and stored chunk token_count at k=5,10; overlap retained",
    latency="not measured by retrieval_results_v1; no latency claims from comparison wall time",
)


def stable_seed(key):
    suffix=int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:4],"big")
    return (ANALYSIS_PLAN["bootstrap"]["seed"]+suffix)%(2**32)


def paired_bootstrap(differences,cluster_ids,key,replicates=None):
    """Resample matched Question-ID clusters. Multiple variants in a cluster stay together."""
    values=np.asarray(differences,dtype=np.float64)
    require(values.ndim==1 and len(values)>0 and np.isfinite(values).all(),"Invalid paired bootstrap values")
    require(len(cluster_ids)==len(values),"Unpaired bootstrap cluster IDs")
    clusters=sorted(set(cluster_ids))
    arrays=[values[np.array([c==cluster for c in cluster_ids])] for cluster in clusters]
    sums=np.array([a.sum() for a in arrays]);counts=np.array([len(a) for a in arrays])
    spec=ANALYSIS_PLAN["bootstrap"];n=spec["replicates"] if replicates is None else replicates
    require(type(n) is int and n>0,"Invalid bootstrap replicate count")
    generator=np.random.default_rng(stable_seed(key))
    draws=np.empty(n,dtype=np.float64)
    for start in range(0,n,spec["batch_size"]):
        end=min(n,start+spec["batch_size"])
        sample=generator.integers(0,len(clusters),size=(end-start,len(clusters)))
        draws[start:end]=sums[sample].sum(axis=1)/counts[sample].sum(axis=1)
    alpha=1-spec["confidence"]
    def interval(error):
        return np.quantile(draws,[error/2,1-error/2],method=spec["quantile_method"]).tolist()
    return dict(mean_difference=float(values.mean()),ci=interval(alpha),confidence=spec["confidence"],
                multiplicity_adjusted_ci=interval(alpha/ANALYSIS_PLAN["multiplicity"]["comparisons"]),
                adjusted_confidence=1-alpha/ANALYSIS_PLAN["multiplicity"]["comparisons"],
                question_clusters=len(clusters),query_count=len(values),replicates=n,seed=stable_seed(key),
                degenerate=len(clusters)<2,method="paired percentile cluster bootstrap")


def win_tie_loss(differences):
    epsilon=ANALYSIS_PLAN["tie_epsilon"]
    return dict(win=sum(v>epsilon for v in differences),tie=sum(abs(v)<=epsilon for v in differences),
                loss=sum(v < -epsilon for v in differences))


def improvement(value,baseline):
    return dict(absolute_delta=value-baseline,
                relative_improvement_percent=100*(value-baseline)/baseline if baseline else None,
                relative_status="defined" if baseline else "undefined_baseline_zero")


def aggregate_groups(records,field):
    result=[]
    keys=sorted({(r["experiment_id"],r["query_family"],str(r[field])) for r in records})
    for method,family,value in keys:
        group=[r for r in records if (r["experiment_id"],r["query_family"],str(r[field]))==(method,family,value)]
        result.append(dict(experiment_id=method,query_family=family,group=value,query_count=len(group),
                           metrics=macro_average(group)))
    return result


def compare_records(records,split):
    """Return paired deltas/CI and per-query contrasts against CH01 without an overall score."""
    overall=aggregate_groups(records,"query_family")
    by_key={(r["experiment_id"],r["query_family"],r["query_id"]):r for r in records}
    methods=sorted({r["experiment_id"] for r in records})
    require(methods==["CH01","CH02","CH03","CH04","CH05"],"Comparison requires all five experiments")
    pairs=[];contrasts=[]
    for family in ("primary","variants"):
        baseline={r["query_id"]:r for r in records if r["experiment_id"]=="CH01" and r["query_family"]==family}
        ids=sorted(baseline)
        for method in methods[1:]:
            candidate=[by_key[(method,family,q)] for q in ids]
            reference=[baseline[q] for q in ids]
            for metric in METRIC_NAMES:
                delta=[c["metrics"][metric]-b["metrics"][metric] for c,b in zip(candidate,reference,strict=True)]
                base_mean=sum(b["metrics"][metric] for b in reference)/len(ids)
                mean=sum(c["metrics"][metric] for c in candidate)/len(ids)
                pairs.append(dict(split=split,query_family=family,experiment_id=method,baseline="CH01",metric=metric,
                    baseline_mean=base_mean,method_mean=mean,**improvement(mean,base_mean),**win_tie_loss(delta),
                    bootstrap=paired_bootstrap(delta,[r["question_id"] for r in reference],f"{split}/{family}/{metric}/{method}"),
                    inference_scope="primary" if family=="primary" else "supplementary"))
            for candidate_row,reference_row in zip(candidate,reference,strict=True):
                contrasts.append(dict(experiment_id=method,baseline="CH01",query_family=family,
                    query_id=candidate_row["query_id"],question_id=candidate_row["question_id"],
                    baseline_metrics=reference_row["metrics"],method_metrics=candidate_row["metrics"],
                    deltas={m:candidate_row["metrics"][m]-reference_row["metrics"][m] for m in METRIC_NAMES}))
    return dict(overall=overall,baseline_comparisons=pairs,per_query_comparisons=contrasts,
                language=aggregate_groups(records,"language"),category=aggregate_groups(records,"category"))
