"""Five frozen retrieval metrics over binary chunk relevance and labeled source spans."""
import math
from collections import defaultdict

METRIC_VERSION="retrieval_metrics_v1"
METRIC_NAMES=("hit_at_5","recall_at_5","mrr_at_10","ndcg_at_10","evidence_coverage_at_5")


def require(condition,message):
    if not condition:
        raise ValueError(message)


def union(records):
    spans=[]
    for s in records:
        a,b=s["char_start"],s["char_end"]
        require(type(a) is int and type(b) is int and 0<=a<b,"Invalid source span")
        spans.append((a,b))
    result=[]
    for a,b in sorted(spans):
        if result and a<=result[-1][1]:
            result[-1]=(result[-1][0],max(b,result[-1][1]))
        else:
            result.append((a,b))
    return result


def length(spans):
    return sum(b-a for a,b in spans)


def evidence_coverage(mapping,retrieved_ids):
    """Same labeled_source_character_union_v1 contract established by TASK-02."""
    wanted=set(retrieved_ids)
    source,covered=defaultdict(list),defaultdict(list)
    for evidence in mapping["evidence_mappings"]:
        doc=evidence["doc_id"]
        source[doc].extend(evidence["source_spans"])
        for match in evidence["matched_chunks"]:
            if match["chunk_id"] in wanted:
                covered[doc].extend(match["covered_spans"])
    denominator=sum(length(union(s)) for s in source.values())
    numerator=0
    for doc,records in source.items():
        target=union(records)
        found=union(covered[doc])
        numerator+=sum(max(0,min(b,d)-max(a,c)) for a,b in target for c,d in found)
    return numerator/denominator if denominator else 0.


def query_metrics(retrieved_ids,mapping):
    require(len(retrieved_ids)==len(set(retrieved_ids)),"Duplicate retrieved Chunk IDs")
    relevant=set(mapping["relevant_chunk_ids"])
    top5=retrieved_ids[:5]
    relevance=[int(c in relevant) for c in retrieved_ids[:10]]
    dcg=sum(gain/math.log2(rank+1) for rank,gain in enumerate(relevance,1))
    ideal=sum(1/math.log2(rank+1) for rank in range(1,min(10,len(relevant))+1))
    first=next((rank for rank,gain in enumerate(relevance,1) if gain),None)
    return dict(hit_at_5=float(bool(set(top5)&relevant)),
                recall_at_5=len(set(top5)&relevant)/len(relevant) if relevant else 0.,
                mrr_at_10=1/first if first else 0.,
                ndcg_at_10=dcg/ideal if ideal else 0.,
                evidence_coverage_at_5=evidence_coverage(mapping,top5))


def macro_average(records):
    require(records,"Cannot summarize an empty query set")
    return {key:sum(r["metrics"][key] for r in records)/len(records) for key in METRIC_NAMES}
