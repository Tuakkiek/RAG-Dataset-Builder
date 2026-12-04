"""Read-only Adaptive Child alignment onto canonical source coordinates."""
from collections import Counter, defaultdict
import hashlib

import map_gold_evidence as legacy
from evidence_mapping_engine import require


def reference_keys(records):
    return {(r["page_idx"],r["source_index"]) for r in records}


def align_child(document, child):
    """Verify the complete child text against its own referenced text blocks."""
    allowed = reference_keys(child["source_blocks"])
    pages = sorted({b["page_idx"] for b in document["blocks"] if
                    (b["page_idx"],b["source_index"]) in allowed and b["char_start"]<b["char_end"]})
    # Metadata-only image pages carry no text and cannot constrain text localization.
    evidence = dict(doc_id=child["doc_id"],quote=child["text"],page_indices=pages,pages=[p+1 for p in pages])
    location = legacy.locate_evidence(document,child,evidence)
    if location["status"] != "verified":
        return None,dict(chunk_id=child["chunk_id"],doc_id=child["doc_id"],**location)
    return dict(chunk_id=child["chunk_id"],doc_id=child["doc_id"],page_indices=pages,
                source_spans=location["source_spans"],
                alignment_proof=dict(match_method=location["match_method"],proof=location["proof"],
                                     source_blocks=location["source_blocks"],child_text_sha256=hashlib.sha256(child["text"].encode()).hexdigest())),None


def build(documents, children, locations):
    needed = defaultdict(set)
    for loc in locations.values():
        needed[loc["doc_id"]].update(reference_keys(loc["source_blocks"]))
    result,errors = defaultdict(list),[]
    methods = Counter()
    for c in children:
        if c["doc_id"] not in needed or not needed[c["doc_id"]] & reference_keys(c["source_blocks"]):
            continue
        record,error = align_child(documents[c["doc_id"]],c)
        if error:
            errors.append(error)
        else:
            result[c["doc_id"]].append(record)
            methods[record["alignment_proof"]["match_method"]] += 1
    return result,dict(candidate_children=sum(map(len,result.values()))+len(errors),
                       aligned_children=sum(map(len,result.values())),methods=dict(methods),unresolved=errors)


def compare_labels(rows):
    result = []
    for r in rows:
        original = r["original_relevant_chunk_ids"]
        mapped = r["relevant_chunk_ids"]
        added,missing = sorted(set(mapped)-set(original)), sorted(set(original)-set(mapped))
        if added or missing:
            result.append(dict(question_id=r["question_id"],original_relevant_chunk_ids=original,
                               derived_relevant_chunk_ids=mapped,added=added,missing=missing,
                               reason="All source-verified child intersections retained under the common binary relevance rule.",
                               verified_matches=[dict(evidence_id=e["evidence_id"],source_spans=e["source_spans"],
                                                      matched_chunks=e["matched_chunks"]) for e in r["evidence_mappings"]]))
    return result
