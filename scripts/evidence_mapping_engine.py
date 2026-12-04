"""Common source-span alignment and evaluation contract, independent of retrieval."""
import copy
from collections import Counter, defaultdict

import map_gold_evidence as legacy

VERSION = "all_evidence_v1"
COVERAGE_VERSION = "labeled_source_character_union_v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def spans(records):
    return legacy.union([(r["char_start"], r["char_end"]) for r in records])


def intersections(left, right):
    return legacy.union([x for a,b in left for c,d in right if (x := legacy.intersect(a,b,c,d))])


def minimum_cover(source, matches):
    """Exact set cover over elementary source intervals, using dynamic programming."""
    if not source:
        return None
    edges = sorted({x for pair in source for x in pair} |
                   {x for m in matches for pair in spans(m["covered_spans"]) for x in pair})
    atoms = [(a,b) for a,b in zip(edges,edges[1:]) if intersections([(a,b)],source)]
    full = (1 << len(atoms))-1
    states = {0:0}
    for match in matches:
        covered = spans(match["covered_spans"])
        mask = sum(1 << i for i,atom in enumerate(atoms) if intersections([atom],covered))
        for previous,n in list(states.items()):
            key = previous | mask
            states[key] = min(states.get(key,len(matches)+1),n+1)
    return states.get(full)


def align(location, chunks):
    source = spans(location["source_spans"])
    denominator = legacy.length(source)
    matches = []
    for c in chunks:
        require(c["doc_id"] == location["doc_id"], "Cross-document chunk")
        intervals = spans(c["source_spans"]) if "source_spans" in c else [(c["char_start"],c["char_end"])]
        covered = intersections(source,intervals)
        if covered:
            item = dict(chunk_id=c["chunk_id"],doc_id=c["doc_id"],page_indices=c["page_indices"],
                        covered_spans=legacy.dictionaries(covered),covered_characters=legacy.length(covered),
                        coverage=legacy.length(covered)/denominator,
                        contains_full_evidence=covered==source)
            for key in ("char_start","char_end","alignment_proof"):
                if key in c:
                    item[key] = copy.deepcopy(c[key])
            matches.append(item)
    covered = legacy.union([s for m in matches for s in spans(m["covered_spans"])])
    full = sum(m["contains_full_evidence"] for m in matches)
    coverage = legacy.length(covered)/denominator if denominator else 0.
    return dict(matched_chunks=matches,covered_characters=legacy.length(covered),
                source_character_count=denominator,coverage=coverage,
                status="complete" if source and coverage==1 else "partial" if coverage else "unmapped",
                match_type="single_chunk" if full else "cross_chunk" if matches else "unresolved",
                alignment_type="single_chunk" if len(matches)==1 else
                               "multi_chunk_redundant" if full else "cross_chunk_required" if matches else "unresolved",
                contains_full_chunk=bool(full),full_chunk_match_count=full,
                minimum_chunks_for_full_coverage=minimum_cover(source,matches),
                repeated_covered_characters=sum(m["covered_characters"] for m in matches)-legacy.length(covered))


def adapt_legacy(row, experiment_id):
    result = copy.deepcopy(row)
    result.update(experiment_id=experiment_id,mapping_schema_version=VERSION,
                  evidence_coverage_definition_version=COVERAGE_VERSION)
    for e in result["evidence_mappings"]:
        e["evidence_id"] = f"{row['question_id']}_E{e['evidence_index']:03d}"
        for m in e["matched_chunks"]:
            m.update(doc_id=e["doc_id"],contains_full_evidence=m["coverage"]==1)
        full = sum(m["contains_full_evidence"] for m in e["matched_chunks"])
        e.update(full_chunk_match_count=full,contains_full_chunk=bool(full),
                 alignment_type="single_chunk" if len(e["matched_chunks"])==1 else
                                "multi_chunk_redundant" if full else "cross_chunk_required" if e["matched_chunks"] else "unresolved",
                 minimum_chunks_for_full_coverage=minimum_cover(spans(e["source_spans"]),e["matched_chunks"]),
                 repeated_covered_characters=sum(m["covered_characters"] for m in e["matched_chunks"])-e["covered_characters"])
    return result


def map_rows(templates, localizations, chunks, experiment):
    result = []
    for original in templates:
        row = adapt_legacy(original,experiment["experiment_id"])
        row["chunking_method"] = experiment["name"]
        for e in row["evidence_mappings"]:
            location = localizations[(row["question_id"],e["evidence_index"])]
            e.update(align(location,chunks.get(e["doc_id"],[])))
            e["reason"] = None if e["status"]=="complete" else "verified_source_not_fully_covered"
        row["relevant_chunk_ids"] = list(dict.fromkeys(m["chunk_id"] for e in row["evidence_mappings"] for m in e["matched_chunks"]))
        row["mapping_status"] = "complete" if all(e["status"]=="complete" for e in row["evidence_mappings"]) else "partial" if row["relevant_chunk_ids"] else "unmapped"
        row["verified_source_coverage"] = question_coverage(row,row["relevant_chunk_ids"])
        row["evidence_mean_coverage"] = sum(e["coverage"] for e in row["evidence_mappings"])/len(row["evidence_mappings"])
        result.append(row)
    return result


def question_coverage(row, retrieved_ids):
    """Coverage of labeled Evidence characters, grouped by document ID."""
    wanted = set(retrieved_ids)
    source,covered = defaultdict(list),defaultdict(list)
    for e in row["evidence_mappings"]:
        source[e["doc_id"]].extend(spans(e["source_spans"]))
        for m in e["matched_chunks"]:
            if m["chunk_id"] in wanted:
                covered[e["doc_id"]].extend(spans(m["covered_spans"]))
    total = sum(legacy.length(s) for s in source.values())
    value = sum(legacy.length(intersections(s,covered[doc])) for doc,s in source.items())
    return value/total if total else 0.


def overlap_report(rows):
    dev = [r for r in rows if r["split"]=="dev"]
    test = [r for r in rows if r["split"]=="test"]
    pairs = []
    for d in dev:
        for t in test:
            docs = sorted(set(d["relevant_doc_ids"]) & set(t["relevant_doc_ids"]))
            shared_chunks = sorted(set(d["relevant_chunk_ids"]) & set(t["relevant_chunk_ids"]))
            shared_source = []
            for doc in docs:
                ds = [s for e in d["evidence_mappings"] if e["doc_id"]==doc for s in spans(e["source_spans"])]
                ts = [s for e in t["evidence_mappings"] if e["doc_id"]==doc for s in spans(e["source_spans"])]
                shared = intersections(ds,ts)
                if shared:
                    shared_source.append(dict(doc_id=doc,source_spans=legacy.dictionaries(shared)))
            if docs or shared_chunks or shared_source:
                pairs.append(dict(dev_question_id=d["question_id"],test_question_id=t["question_id"],
                                  shared_doc_ids=docs,shared_chunk_ids=shared_chunks,shared_source_spans=shared_source))
    return dict(shared_chunk_ids=sorted({c for p in pairs for c in p["shared_chunk_ids"]}),
                shared_doc_ids=sorted({c for p in pairs for c in p["shared_doc_ids"]}),
                shared_source_characters=sum(legacy.length(spans(x["source_spans"])) for p in pairs for x in p["shared_source_spans"]),
                question_pairs=pairs)


def summary(rows):
    base = legacy.summary(rows)
    ev = [e for r in rows for e in r["evidence_mappings"]]
    base.update(single_match=sum(len(e["matched_chunks"])==1 for e in ev),
                multiple_matches=sum(len(e["matched_chunks"])>1 for e in ev),
                cross_chunk_required=sum(e["minimum_chunks_for_full_coverage"] is not None and e["minimum_chunks_for_full_coverage"]>1 for e in ev),
                full_chunk_match=sum(e["full_chunk_match_count"]>0 for e in ev),
                redundant_full_matches=sum(e["full_chunk_match_count"]>1 for e in ev),
                overlap_affected=sum(e["repeated_covered_characters"]>0 for e in ev),
                repeated_covered_characters=sum(e["repeated_covered_characters"] for e in ev),
                minimum_cover_distribution=dict(Counter(str(e["minimum_chunks_for_full_coverage"]) for e in ev)),
                partial_evidence=sum(0<e["coverage"]<1 for e in ev),
                zero_coverage=sum(e["coverage"]==0 for e in ev),
                ambiguous=sum(e.get("reason")=="ambiguous_source_occurrence" for e in ev))
    return base


def statistics(rows):
    result = summary(rows)
    for field in ("split","language","category"):
        result["by_"+field] = {v:summary([r for r in rows if r[field]==v]) for v in sorted({r[field] for r in rows})}
    result["by_role"] = {role:dict(count=sum(e["evidence_role"]==role for r in rows for e in r["evidence_mappings"]))
                         for role in sorted({e["evidence_role"] for r in rows for e in r["evidence_mappings"]})}
    return result


def validate(rows, templates, locations, chunks, experiment):
    expected = map_rows(templates,locations,chunks,experiment)
    require(rows==expected,"Mapping differs from recomputed source-span alignment")
    for row in rows:
        require(len(row["relevant_chunk_ids"])==len(set(row["relevant_chunk_ids"])),"Duplicate labels")
        for e in row["evidence_mappings"]:
            require(0<=e["coverage"]<=1,"Coverage outside [0,1]")
            require(all(0<m["coverage"]<=1 for m in e["matched_chunks"]),"Invalid chunk coverage")
    return dict(status="passed",error_count=0,exact_recompute=True)
