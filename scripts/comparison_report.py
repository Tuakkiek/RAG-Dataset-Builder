"""Publication artifacts from validated Local rankings; no retrieval, model, or synthetic results."""
import csv
import io
from pathlib import Path
import platform
import os

import numpy as np

from embedding_io import atomic_json,read,rows,safe_path,sha
from comparison_statistics import ANALYSIS_PLAN,aggregate_groups,compare_records
from retrieval_metrics import METRIC_NAMES


def write_csv(path,records,fields=None):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fields=fields or (list(records[0]) if records else [])
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=fields,extrasaction="raise")
    writer.writeheader();writer.writerows(records)
    path.write_text(stream.getvalue(),encoding="utf-8",newline="")


def flat_metrics(records):
    return [{**{k:v for k,v in r.items() if k!="metrics"},**r["metrics"]} for r in records]


def physical_memory():
    try:
        if os.name=="nt":
            import ctypes
            class Memory(ctypes.Structure):
                _fields_=[("length",ctypes.c_ulong),("load",ctypes.c_ulong),
                          *[(name,ctypes.c_ulonglong) for name in
                            ("total","available","page_total","page_available","virtual_total","virtual_available","extended")]]
            value=Memory();value.length=ctypes.sizeof(value)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(value)):return value.total
        else:
            return os.sysconf("SC_PHYS_PAGES")*os.sysconf("SC_PAGE_SIZE")
    except (AttributeError,OSError,ValueError):
        return None
    return None


def resource_context(root,bundle,validated):
    """Stream original chunks one method at a time; do not load an embedding model or index."""
    root=Path(root)
    datasets={r["name"]:r for r in read(root/"data/chunking_baselines/datasets_manifest.json")["datasets"]}
    resource_rows=[];contexts={}
    all_records=[r for result in validated.values() for r in result["records"]]
    for method in bundle["methods"]:
        method_records=[r for r in all_records if r["experiment_id"]==method["experiment_id"]]
        wanted={c["chunk_id"] for r in method_records for c in r["ranking"]}
        metadata={};character_counts=[];token_counts=[];missing_tokens=0
        for chunk in rows(safe_path(root,datasets[method["name"]]["chunks_path"])):
            characters=len(chunk["text"]);tokens=chunk.get("token_count")
            if type(tokens) is not int or tokens<0:tokens=None
            character_counts.append(characters)
            if tokens is None:missing_tokens+=1
            else:token_counts.append(tokens)
            if chunk["chunk_id"] in wanted:metadata[chunk["chunk_id"]]=(characters,tokens)
        folder=safe_path(root,method["index_path"])
        resource_rows.append(dict(experiment_id=method["experiment_id"],name=method["name"],
            chunk_count=method["vector_count"],dimension=method["dimension"],index_bytes=(folder/"index.faiss").stat().st_size,
            ids_bytes=(folder/"chunk_ids.jsonl").stat().st_size,
            document_vector_payload_bytes=method["vector_count"]*method["dimension"]*4,
            mean_chunk_characters=float(np.mean(character_counts)),
            mean_stored_chunk_tokens=float(np.mean(token_counts)) if token_counts and not missing_tokens else None,
            token_count_missing_chunks=missing_tokens,latency_ms=None,latency_status="not_measured",
            peak_retrieval_ram_bytes=None,peak_retrieval_ram_status="not_measured"))
        for record in method_records:
            key=(record["split"],record["experiment_id"],record["query_family"],record["query_id"])
            sizes={}
            for cutoff in (5,10):
                selected=[metadata[c["chunk_id"]] for c in record["ranking"][:cutoff]]
                sizes[f"context_characters_at_{cutoff}"]=sum(c[0] for c in selected)
                sizes[f"context_tokens_at_{cutoff}"]=sum(c[1] for c in selected) if all(c[1] is not None for c in selected) else None
            contexts[key]=sizes
    machine=dict(cpu=platform.processor() or platform.machine(),logical_cpus=os.cpu_count(),
                 physical_ram_bytes=physical_memory(),os=platform.platform(),python=platform.python_version(),
                 numpy=np.__version__,comparison_device="cpu",
                 note="Host information for comparison; retrieval latency/peak RAM were not measured.")
    return resource_rows,contexts,machine


def evidence_features(label):
    evidence=label["evidence_mappings"];n=len(label["relevant_chunk_ids"])
    documents={e["doc_id"] for e in evidence};roles=sorted({e["evidence_role"] for e in evidence})
    return dict(evidence_count=len(evidence),evidence_structure="single_evidence" if len(evidence)==1 else "multiple_evidence",
                document_structure="single_document" if len(documents)==1 else "multiple_documents",
                relevant_chunk_structure="1" if n==1 else "2_to_5" if n<=5 else "more_than_5",
                relevant_chunk_count=n,evidence_roles="|".join(roles),recall_ceiling_at_5=min(5,n)/n)


def enrich(records,labels,contexts):
    enriched=[]
    for row in records:
        features=evidence_features(labels[(row["experiment_id"],row["query_family"],row["query_id"])])
        context=contexts[(row["split"],row["experiment_id"],row["query_family"],row["query_id"])]
        enriched.append(dict(row,**features,**context))
    return enriched


def write_figures(output,split,overall,pairs):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    primary=[r for r in overall if r["query_family"]=="primary"]
    ids=[r["experiment_id"] for r in primary]
    fig,axes=plt.subplots(1,5,figsize=(16,3.8),layout="constrained")
    for metric,axis in zip(METRIC_NAMES,axes,strict=True):
        axis.bar(ids,[r["metrics"][metric] for r in primary],color="#3674a8")
        axis.set_ylim(0,1.05);axis.set_title(metric.replace("_"," "));axis.tick_params(axis="x",rotation=35)
        axis.set_ylabel("Macro mean");axis.grid(axis="y",alpha=.2)
    fig.suptitle(f"{split.upper()} primary questions — five separate metrics")
    for extension in ("png","svg"):fig.savefig(output/(split+"_overall."+extension),dpi=160)
    plt.close(fig)
    fig,axes=plt.subplots(1,5,figsize=(16,3.8),layout="constrained")
    for metric,axis in zip(METRIC_NAMES,axes,strict=True):
        selected=[p for p in pairs if p["query_family"]=="primary" and p["metric"]==metric]
        for x,row in enumerate(selected):
            low,high=row["bootstrap"]["ci"];mean=row["absolute_delta"]
            axis.plot([x,x],[low,high],color="#3674a8")
            axis.plot(x,mean,"o",color="#173b59")
        axis.axhline(0,color="grey",linewidth=.8)
        axis.set_xticks(range(len(selected)),[r["experiment_id"] for r in selected],rotation=35)
        axis.set_title(metric.replace("_"," "));axis.set_ylabel("Delta vs CH01")
    fig.suptitle(f"{split.upper()} paired percentile 95% CI (pointwise, primary)")
    for extension in ("png","svg"):fig.savefig(output/(split+"_paired_ci."+extension),dpi=160)
    plt.close(fig)
    return matplotlib.__version__


def table_markdown(overall):
    headers=["ID","Query family","N",*METRIC_NAMES]
    lines=["| "+" | ".join(headers)+" |","| "+" | ".join(["---"]*len(headers))+" |"]
    for row in overall:
        lines.append("| "+" | ".join([row["experiment_id"],row["query_family"],str(row["query_count"]),
                                      *[f'{row["metrics"][m]:.6f}' for m in METRIC_NAMES]])+" |")
    return "\n".join(lines)


def write_publication(folder,split,overall,pairs):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    write_csv(folder/(split+"_metrics.csv"),flat_metrics(overall))
    write_csv(folder/(split+"_paired_ci.csv"),[
        dict(experiment_id=p["experiment_id"],baseline=p["baseline"],query_family=p["query_family"],metric=p["metric"],
             baseline_mean=p["baseline_mean"],method_mean=p["method_mean"],absolute_delta=p["absolute_delta"],
             relative_improvement_percent=p["relative_improvement_percent"],win=p["win"],tie=p["tie"],loss=p["loss"],
             ci_lower=p["bootstrap"]["ci"][0],ci_upper=p["bootstrap"]["ci"][1],
             adjusted_ci_lower=p["bootstrap"]["multiplicity_adjusted_ci"][0],
             adjusted_ci_upper=p["bootstrap"]["multiplicity_adjusted_ci"][1],
             confidence=p["bootstrap"]["confidence"],adjusted_confidence=p["bootstrap"]["adjusted_confidence"],
             question_clusters=p["bootstrap"]["question_clusters"]) for p in pairs])
    lines=[r"\begin{tabular}{llr"+"r"*5+"}",r"\hline",
           "ID & Family & N & Hit@5 & Recall@5 & MRR@10 & nDCG@10 & Evidence Coverage@5 "+r"\\",r"\hline"]
    for row in overall:
        lines.append(" & ".join([row["experiment_id"],row["query_family"],str(row["query_count"]),
                                 *[f'{row["metrics"][m]:.6f}' for m in METRIC_NAMES]])+r" \\")
    lines.extend([r"\hline",r"\end{tabular}"])
    (folder/(split+"_metrics.tex")).write_text("\n".join(lines)+"\n",encoding="utf-8")


def build_report(output,root,bundle,validated):
    output=Path(output)
    resources,contexts,machine=resource_context(root,bundle,validated)
    artifacts={};versions={}
    reports=[];findings=[]
    for split,result in validated.items():
        records=enrich(result["records"],result["labels"],contexts)
        analyses=compare_records(records,split)
        analyses["evidence_structure"]={field:aggregate_groups(records,field) for field in
            ("evidence_structure","document_structure","relevant_chunk_structure","evidence_roles")}
        ceiling=[];context_summary=[]
        for method in bundle["methods"]:
            for family in ("primary","variants"):
                group=[r for r in records if r["experiment_id"]==method["experiment_id"] and r["query_family"]==family]
                mean_ceiling=sum(r["recall_ceiling_at_5"] for r in group)/len(group)
                actual=sum(r["metrics"]["recall_at_5"] for r in group)/len(group)
                ceiling.append(dict(experiment_id=method["experiment_id"],query_family=family,query_count=len(group),
                                    mean_recall_ceiling_at_5=mean_ceiling,observed_recall_at_5=actual,
                                    mean_ceiling_gap=mean_ceiling-actual))
                context_summary.append(dict(experiment_id=method["experiment_id"],query_family=family,
                    **{f"mean_{field}":float(np.mean([r[field] for r in group])) if all(r[field] is not None for r in group) else None
                       for field in ("context_characters_at_5","context_characters_at_10","context_tokens_at_5","context_tokens_at_10")}))
        analyses["recall_ceiling"]=ceiling;analyses["retrieved_context_size"]=context_summary
        errors=[dict(experiment_id=r["experiment_id"],query_id=r["query_id"],question_id=r["question_id"],
                     query_family=r["query_family"],language=r["language"],category=r["category"],
                     no_hit_at_5=r["metrics"]["hit_at_5"]==0,
                     partial_source_coverage=0<r["metrics"]["evidence_coverage_at_5"]<1,
                     no_source_coverage=r["metrics"]["evidence_coverage_at_5"]==0,
                     first_relevant_rank=next((c["rank"] for c in r["ranking"] if c["chunk_id"] in
                        result["labels"][(r["experiment_id"],r["query_family"],r["query_id"])]["relevant_chunk_ids"]),None),
                     metrics=r["metrics"]) for r in records
                if r["metrics"]["hit_at_5"]==0 or r["metrics"]["evidence_coverage_at_5"]<1]
        analyses["error_analysis"]=errors
        folder=output/split;folder.mkdir(parents=True)
        atomic_json(folder/"analysis.json",analyses)
        write_csv(folder/"overall_metrics.csv",flat_metrics(analyses["overall"]))
        write_csv(folder/"language.csv",flat_metrics(analyses["language"]))
        write_csv(folder/"category.csv",flat_metrics(analyses["category"]))
        for field,groups in analyses["evidence_structure"].items():
            write_csv(folder/(field+".csv"),flat_metrics(groups))
        write_csv(folder/"recall_ceiling.csv",ceiling)
        write_csv(folder/"retrieved_context_size.csv",context_summary)
        write_csv(folder/"error_analysis.csv",flat_metrics(errors),
                  fields=["experiment_id","query_id","question_id","query_family","language","category","no_hit_at_5",
                          "partial_source_coverage","no_source_coverage","first_relevant_rank",*METRIC_NAMES])
        write_csv(folder/"per_query_comparisons.csv",[
            dict(experiment_id=r["experiment_id"],baseline=r["baseline"],query_family=r["query_family"],
                 query_id=r["query_id"],question_id=r["question_id"],
                 **{"baseline_"+m:r["baseline_metrics"][m] for m in METRIC_NAMES},
                 **{"method_"+m:r["method_metrics"][m] for m in METRIC_NAMES},
                 **{"delta_"+m:r["deltas"][m] for m in METRIC_NAMES}) for r in analyses["per_query_comparisons"]])
        per_query=[dict(experiment_id=r["experiment_id"],query_id=r["query_id"],question_id=r["question_id"],
                  language=r["language"],category=r["category"],query_family=r["query_family"],
                  evidence_count=r["evidence_count"],relevant_chunk_count=r["relevant_chunk_count"],
                  recall_ceiling_at_5=r["recall_ceiling_at_5"],context_characters_at_5=r["context_characters_at_5"],
                  context_characters_at_10=r["context_characters_at_10"],context_tokens_at_5=r["context_tokens_at_5"],
                  context_tokens_at_10=r["context_tokens_at_10"],**r["metrics"]) for r in records]
        write_csv(folder/"per_query_primary.csv",[r for r in per_query if r["query_family"]=="primary"])
        write_csv(folder/"per_query_variants.csv",[r for r in per_query if r["query_family"]=="variants"])
        write_publication(output/"publication",split,analyses["overall"],analyses["baseline_comparisons"])
        versions["matplotlib"]=write_figures(output/"figures",split,analyses["overall"],analyses["baseline_comparisons"])
        reports.append("## "+split.upper()+"\n\n"+table_markdown(analyses["overall"])+"\n")
        primary=[r for r in analyses["overall"] if r["query_family"]=="primary"]
        baseline=next(r for r in primary if r["experiment_id"]=="CH01")
        lines=["## Nhận xét định lượng "+split.upper(),""]
        for metric in METRIC_NAMES:
            best=max(r["metrics"][metric] for r in primary)
            names=", ".join(r["experiment_id"] for r in primary if abs(r["metrics"][metric]-best)<=ANALYSIS_PLAN["tie_epsilon"])
            lines.append(f"- {metric}: giá trị quan sát cao nhất {best:.6f} ở {names}; CH01 = {baseline['metrics'][metric]:.6f}.")
        lines.extend(["","Các đối chiếu ghép cặp primary so với CH01:","",
                      "| ID | Metric | Delta | CI 95% | CI điều chỉnh 99,75% | Win/Tie/Loss |",
                      "|---|---|---:|---|---|---|"])
        for p in analyses["baseline_comparisons"]:
            if p["query_family"]!="primary":continue
            low,high=p["bootstrap"]["ci"];a,b=p["bootstrap"]["multiplicity_adjusted_ci"]
            lines.append(f"| {p['experiment_id']} | {p['metric']} | {p['absolute_delta']:.6f} | "
                         f"[{low:.6f}, {high:.6f}] | [{a:.6f}, {b:.6f}] | {p['win']}/{p['tie']}/{p['loss']} |")
        findings.append("\n".join(lines)+"\n")
        artifacts[split]=dict(primary_records=result["primary_records"],variant_records=result["variant_records"],
                              question_ids_verified=True,metrics_recomputed=True,all_five_experiments=True)
    (output/"resources").mkdir()
    write_csv(output/"resources/resource_analysis.csv",resources)
    atomic_json(output/"resources/runtime.json",dict(comparison_host=machine,
                evaluation_runtime={s:v["runtime"] for s,v in validated.items()}))
    warning=("KẾT QUẢ FIXTURE — KHÔNG PHẢI KẾT QUẢ NGHIÊN CỨU.\n\n" if not bundle["research_eligible"] else "")
    text=("# Báo cáo so sánh Retrieval tập trung\n\n"+warning+
          "Nguồn là kết quả Local đã kiểm định theo ID, split, config và checksum. Năm metric được tính lại bằng Shared Metrics Engine "
          "từ top-10 ranking và Gold Mapping. CH01 là baseline; không tạo Overall Score và không mặc định CH05 tốt nhất.\n\n"+
          "\n".join(reports)+"\n"+"\n".join(findings)+
          "\n## Phân tích đối sánh\n\n"
          "publication/*_paired_ci.csv chứa delta tuyệt đối, cải thiện tương đối, Win/Tie/Loss, CI bootstrap ghép cặp 95% và CI điều chỉnh "
          "Bonferroni cho 20 đối chiếu primary trên mỗi split. Baseline bằng 0 làm cải thiện tương đối không xác định. "
          "Variants là phân tích bổ sung, bootstrap theo cụm Question ID gốc. Khoảng ước lượng không phải kiểm định nhân quả hoặc p-value; "
          "nhóm nhỏ và khoảng suy biến cần diễn giải thận trọng. Không dùng Test để điều chỉnh cấu hình.\n\n"
          "Các CSV theo language, category và evidence structure có số query để nhận biết nhóm nhỏ. Recall ceiling dựa trên min(5, |R|)/|R|, "
          "phân biệt giới hạn nhãn với phần hụt retrieval. Error analysis mô tả các lỗi quan sát được, không tự gán nguyên nhân ngữ nghĩa.\n\n"
          "Retrieved context size là tổng độ dài text và token_count đã lưu của chunk trong top-5/top-10, giữ phần chồng lấn khi ghép context; "
          "đây không phải số ký tự evidence hợp và không phải tokenizer Qwen. Thiếu token_count được ghi null.\n\n"
          "Resource analysis ghi số chunk, dimension, kích thước index/ID và payload vector. Không có số đo retrieval latency hoặc peak RAM "
          "trong schema hiện tại nên các giá trị này được ghi null/not_measured. Thời gian chạy comparison không được dùng thay latency retrieval.\n\n"
          "Thiết kế hiện tại là question-level split; không suy diễn thành document holdout. Evidence Coverage chỉ đo evidence được gán nhãn. "
          "Xem comparison_manifest.json và validation_summary.json để truy nguyên dữ liệu, freeze và cấu hình phân tích.\n")
    (output/"final_report.md").write_text(text,encoding="utf-8")
    (output/"executive_summary.md").write_text(
        "# Tổng hợp điều hành\n\n"+warning+
        f"Đã kiểm định {len(validated)} split, đủ CH01–CH05. "
        "Primary và variants được báo cáo riêng. Các bảng điểm từng metric và cải thiện so với CH01 nằm trong publication/. "
        "Không dùng điểm tổng hợp để chọn phương pháp.\n\n"+"\n".join(reports),encoding="utf-8")
    return dict(splits=artifacts,versions=versions,machine=machine)
