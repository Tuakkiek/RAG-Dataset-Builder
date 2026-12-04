"""Deterministic evidence-to-source-to-chunk mapping; no retrieval model involved.

Exact -> NFC/whitespace exact -> proven Adaptive source-block alignment -> manual.
Character spans are Python code points, zero-based, half-open in baseline documents.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import sys
import tempfile
import time
import unicodedata
from collections import Counter,defaultdict
from pathlib import Path

import build_baseline_chunks as baseline

ROOT=baseline.ROOT
RULES_VERSION='evidence_mapping_v1'


def read(path):
    with Path(path).open(encoding='utf-8') as stream:
        return [json.loads(s) for s in stream if s.strip()]


def dump(path,value):
    baseline.write_json(path,value)


def write_rows(path,rows):
    with path.open('w',encoding='utf-8',newline='\n') as stream:
        for row in rows:
            baseline.emit(stream,row)


def union(spans):
    result=[]
    for a,b in sorted(spans):
        if not (isinstance(a,int) and isinstance(b,int) and 0<=a<b):
            raise ValueError('Invalid character span')
        if result and a<=result[-1][1]:
            result[-1]=(result[-1][0],max(b,result[-1][1]))
        else:
            result.append((a,b))
    return result


def length(spans):
    return sum(b-a for a,b in union(spans))


def dictionaries(spans):
    return [dict(char_start=a,char_end=b) for a,b in union(spans)]


def normalize_with_map(text):
    """Only NFC + collapse whitespace; every output character retains source range.

    No case fold, punctuation/Markdown removal, accent removal, numeric or formula
    rewrite. Combining sequences map back to their entire original code-point span.
    """
    chars=[];positions=[];i=0
    while i<len(text):
        end=i+1
        if text[i].isspace():
            while end<len(text) and text[end].isspace():
                end+=1
            value=' '
        else:
            while end<len(text) and unicodedata.combining(text[end]):
                end+=1
            value=unicodedata.normalize('NFC',text[i:end])
        chars.extend(value)
        positions.extend([(i,end)]*len(value))
        i=end
    return ''.join(chars),positions


def occurrences(text,quote):
    if not quote:
        return []
    result=[];offset=0
    while (a:=text.find(quote,offset))>=0:
        result.append((a,a+len(quote)));offset=a+1
    return result


def intersect(a,b,c,d):
    return (max(a,c),min(b,d)) if max(a,c)<min(b,d) else None


def supported_candidate(spans,blocks,allowed_refs,pages):
    touched=[b for b in blocks if any(intersect(a,z,b['char_start'],b['char_end']) for a,z in spans)]
    return bool(touched) and {(b['page_idx'],b['source_index']) for b in touched}<=allowed_refs and {b['page_idx'] for b in touched}==set(pages)


def locate_evidence(doc,adaptive,evidence):
    quote=evidence['quote'];text=doc['text'];blocks=doc['blocks']
    allowed={(r['page_idx'],r['source_index']) for r in adaptive['source_blocks']}
    pages=evidence['page_indices']
    result=dict(status='needs_manual_review',match_method=None,source_spans=[],candidates=[],
                quote_character_count=len(quote),reason=None)
    if evidence['doc_id']!=doc['doc_id'] or adaptive['doc_id']!=doc['doc_id']:
        result['reason']='document_mismatch';return result
    if not quote or quote not in adaptive['text']:
        result['reason']='quote_not_exact_in_original_adaptive_child';return result
    if evidence['pages']!=[p+1 for p in pages] or not pages or any(not adaptive['page_start']<=p<=adaptive['page_end'] for p in pages):
        result['reason']='invalid_gold_pages';return result
    rejected=[]
    def normalization_allowed(spans):
        # Whitespace is executable syntax in code (not merely typography).
        return '```' not in quote and not any(b['type']=='code' and any(
            intersect(a,z,b['char_start'],b['char_end']) for a,z in spans) for b in blocks)
    def select(candidates,method):
        valid=[]
        for spans,proof in candidates:
            spans=union(spans)
            if supported_candidate(spans,blocks,allowed,pages):
                if not any(spans==s for s,_ in valid):
                    valid.append((spans,proof))
            else:
                rejected.append(dict(match_method=method,spans=dictionaries(spans),reason='page_or_adaptive_source_blocks_mismatch'))
        if len(valid)>1:
            contexts=occurrences(text,adaptive['text'])
            contextual=[(s,p) for s,p in valid if any(all(a<=x and y<=b for x,y in s) for a,b in contexts)]
            if contextual:
                valid=contextual
        if len(valid)>1:
            result.update(reason='ambiguous_source_occurrence',candidates=[dict(source_spans=dictionaries(s),proof=p) for s,p in valid])
            return True
        if len(valid)==1:
            spans,proof=valid[0]
            touched=[b for b in blocks if any(intersect(a,z,b['char_start'],b['char_end']) for a,z in spans)]
            result.update(status='verified',match_method=method,source_spans=dictionaries(spans),proof=proof,
                source_blocks=[dict(page_idx=b['page_idx'],source_index=b['source_index'],type=b['type'],
                    char_start=b['char_start'],char_end=b['char_end']) for b in touched],
                reason=None,source_character_count=length(spans))
            return True
        return False
    if select([([(a,b)],dict(kind='literal',source_text=text[a:b])) for a,b in occurrences(text,quote)],'exact'):
        return result
    normalized,position_map=normalize_with_map(text)
    target,_=normalize_with_map(quote)
    candidates=[]
    for a,b in occurrences(normalized,target):
        x,y=position_map[a][0],position_map[b-1][1]
        if normalization_allowed([(x,y)]) and normalize_with_map(text[x:y])[0]==target:
            candidates.append(([(x,y)],dict(kind='NFC_and_whitespace_only',source_text=text[x:y])))
    if select(candidates,'normalized_exact'):
        return result
    # Reconstruct ONLY blocks referenced by the original Adaptive Child; virtual
    # joiners may bridge omitted blocks. Text characters map back to actual source.
    local=[];positions=[];joiners=[]
    previous=None
    for block in blocks:
        if (block['page_idx'],block['source_index']) not in allowed or block['char_start']==block['char_end']:
            continue
        a,b=block['char_start'],block['char_end']
        if previous is not None:
            actual=text[previous:a]
            # Only known joiner representations: never skip missing non-whitespace
            # inside a block. A virtual joiner is explicitly excluded from coverage.
            separator=actual if actual in (' ','\n\n') else (' ' if block.get('continues_prev') else '\n\n')
            local.extend(separator)
            positions.extend([(previous+i,previous+i+1) if actual==separator else None for i in range(len(separator))])
        local.extend(text[a:b]);positions.extend((i,i+1) for i in range(a,b));previous=b
    local=''.join(local)
    alignment=[]
    for a,b in occurrences(local,quote):
        spans=[p for p in positions[a:b] if p is not None]
        alignment.append((spans,dict(kind='exact_quoted_text_in_ordered_adaptive_blocks',
            virtual_joiner_characters=sum(p is None for p in positions[a:b]),verified_text=local[a:b])))
    # Whitespace/NFC differences are allowed with the same explicit positional map.
    if not alignment:
        nl,pm=normalize_with_map(local)
        for a,b in occurrences(nl,target):
            x,y=pm[a][0],pm[b-1][1]
            if normalize_with_map(local[x:y])[0]!=target:
                continue
            ranges=[p for p in positions[x:y] if p is not None]
            if not normalization_allowed(ranges):
                continue
            alignment.append((ranges,dict(
                kind='NFC_whitespace_exact_in_ordered_adaptive_blocks',verified_text=local[x:y],
                virtual_joiner_characters=sum(p is None for p in positions[x:y]))))
    if select(alignment,'source_block_alignment'):
        return result
    result.update(reason='no_content_and_provenance_verified_occurrence',candidates=rejected)
    return result


def map_spans(spans,chunks,doc_id):
    spans=union(spans);denominator=length(spans)
    matched=[];all_covered=[]
    for c in chunks:
        if c['doc_id']!=doc_id:
            raise ValueError('Cross-document chunk supplied')
        a,b=c['char_start'],c['char_end']
        if a<0 or b<=a:
            raise ValueError('Invalid chunk offsets')
        covered=union([x for start,end in spans if (x:=intersect(start,end,a,b))])
        if covered:
            matched.append(dict(chunk_id=c['chunk_id'],char_start=a,char_end=b,page_indices=c['page_indices'],
                covered_spans=dictionaries(covered),covered_characters=length(covered),
                coverage=length(covered)/denominator))
            all_covered.extend(covered)
    coverage=length(all_covered)/denominator if denominator else 0.0
    return matched,coverage,length(all_covered),denominator


def map_question(g,split,documents,adaptive,chunks,roles,method,version):
    mappings=[]
    for i,e in enumerate(g['evidence']):
        c=adaptive.get(e['chunk_id'])
        if c is None or e['doc_id'] not in documents:
            location=dict(status='needs_manual_review',reason='missing_document_or_adaptive_child',source_spans=[],match_method=None,candidates=[])
        else:
            if c['parent_id']!=e['parent_id']:
                raise ValueError('Evidence Parent mismatch')
            location=locate_evidence(documents[e['doc_id']],c,e)
        review=roles.get((g['id'],e['chunk_id'],e['quote']))
        role='unclassified'
        if review:
            role={'A':'direct','B':'supporting','C':'alternative'}[review['classification'][0]]
        m=dict(evidence_index=i,doc_id=e['doc_id'],original_chunk_id=e['chunk_id'],original_parent_id=e['parent_id'],
            original_evidence=copy.deepcopy(e),evidence_role=role,role_review=review,
            relationship_scope='reviewed partial/full contribution; no all-evidence AND requirement inferred' if review else 'unclassified',
            page_indices=e['page_indices'],pdf_pages=e['pages'],**location,matched_chunks=[],coverage=0.0,
            covered_characters=0,match_type='unresolved')
        m.setdefault('source_character_count',0)
        if location['status']=='verified':
            spans=[(s['char_start'],s['char_end']) for s in location['source_spans']]
            matches,coverage,covered,total=map_spans(spans,chunks.get(e['doc_id'],[]),e['doc_id'])
            m.update(matched_chunks=matches,coverage=coverage,covered_characters=covered,source_character_count=total,
                match_type='single_chunk' if any(c['coverage']==1.0 for c in matches) else 'cross_chunk' if matches else 'unresolved',
                status='complete' if coverage==1.0 else 'partial' if coverage>0 else 'unmapped',
                reason=None if coverage==1.0 else 'target_chunks_do_not_cover_verified_source')
        else:
            m['candidate_chunks']=[]
            for candidate in location.get('candidates',[]):
                ranges=candidate.get('source_spans',candidate.get('spans',[]))
                if ranges:
                    suggestions,_,_,_=map_spans([(s['char_start'],s['char_end']) for s in ranges],chunks.get(e['doc_id'],[]),e['doc_id'])
                    m['candidate_chunks'].append(dict(source_candidate=candidate,chunk_ids=[c['chunk_id'] for c in suggestions],confirmed=False))
        mappings.append(m)
    statuses=[e['status'] for e in mappings]
    relevant=list(dict.fromkeys(c['chunk_id'] for e in mappings for c in e['matched_chunks']))
    total=sum(e['source_character_count'] for e in mappings)
    mapped=sum(e['covered_characters'] for e in mappings)
    verified=all(e['source_character_count']>0 for e in mappings)
    source_by_doc=defaultdict(list);covered_by_doc=defaultdict(list)
    for e in mappings:
        source_by_doc[e['doc_id']].extend((s['char_start'],s['char_end']) for s in e['source_spans'])
        for c in e['matched_chunks']:
            covered_by_doc[e['doc_id']].extend((s['char_start'],s['char_end']) for s in c['covered_spans'])
    denominator=sum(length(s) for s in source_by_doc.values())
    numerator=sum(length(s) for s in covered_by_doc.values())
    return dict(question_id=g['id'],gold_version=version,chunking_method=method,split=split,
        question=g['question'],answer=g['answer'],language=g['language'],category=g['category'],
        relevant_doc_ids=g['relevant_doc_ids'],original_relevant_chunk_ids=g['relevant_chunk_ids'],
        original_relevant_parent_ids=g['relevant_parent_ids'],relevant_chunk_ids=relevant,evidence_mappings=mappings,
        source_quality_notes=g.get('source_quality_notes',[]),source_verification=g.get('source_verification'),
        evidence_groups=[],evidence_group_policy='No AND/OR groups inferred without explicit reviewed relationships; alternatives may replace only part of an answer.',
        mapping_status='complete' if all(s=='complete' for s in statuses) else 'partial' if relevant else 'unmapped',
        all_source_locations_verified=verified,verified_source_coverage=numerator/denominator if denominator else 0.0,
        verified_source_union_by_doc={doc:dictionaries(spans) for doc,spans in source_by_doc.items()},
        evidence_mean_coverage=sum(e['coverage'] for e in mappings)/len(mappings))


def inherit_variants(variants,index):
    return [dict(variant_id=v['id'],question_id=v['question_id'],variant_index=v['variant_index'],
                 query=v['question'],**{k:copy.deepcopy(value) for k,value in index[v['question_id']].items()
                 if k not in ('question_id','question')}) for v in variants]


def split_overlap(rows):
    dev=[r for r in rows if r['split']=='dev'];test=[r for r in rows if r['split']=='test']
    shared=sorted({c for r in dev for c in r['relevant_chunk_ids']} & {c for r in test for c in r['relevant_chunk_ids']})
    pairs=[]
    for d in dev:
        for t in test:
            common=sorted(set(d['relevant_chunk_ids'])&set(t['relevant_chunk_ids']))
            if not common:
                continue
            evidence_shared=[]
            for de in d['evidence_mappings']:
                for te in t['evidence_mappings']:
                    if de['doc_id']==te['doc_id']:
                        ds=[(s['char_start'],s['char_end']) for s in de['source_spans']]
                        ts=[(s['char_start'],s['char_end']) for s in te['source_spans']]
                        spans=[x for a,b in ds for c,z in ts if (x:=intersect(a,b,c,z))]
                        if spans:
                            evidence_shared.append(dict(doc_id=de['doc_id'],source_spans=dictionaries(spans)))
            pairs.append(dict(dev_question_id=d['question_id'],test_question_id=t['question_id'],
                              shared_chunk_ids=common,shared_source_evidence=evidence_shared))
    return dict(shared_chunk_count=len(shared),shared_chunk_ids=shared,question_pairs=pairs,
        interpretation='Chunk co-location is not the same as shared source Evidence. Preserve original splits; question-level holdout is not document-level holdout.')


def summary(rows):
    ev=[e for r in rows for e in r['evidence_mappings']]
    counts=[len(r['relevant_chunk_ids']) for r in rows]
    return dict(questions=len(rows),evidence_count=len(ev),evidence_complete=sum(e['status']=='complete' for e in ev),
        single_chunk=sum(e['match_type']=='single_chunk' for e in ev),cross_chunk=sum(e['match_type']=='cross_chunk' for e in ev),
        match_methods=dict(Counter(e['match_method'] or 'unresolved' for e in ev)),
        unresolved=sum(e['status']!='complete' for e in ev),manual_review=sum(e['status']=='needs_manual_review' for e in ev),
        coverage_mean=sum(e['coverage'] for e in ev)/len(ev) if ev else 0,
        coverage_min=min((e['coverage'] for e in ev),default=0),question_status=dict(Counter(r['mapping_status'] for r in rows)),
        unique_relevant_chunks=len({c for r in rows for c in r['relevant_chunk_ids']}),total_relevant_chunk_labels=sum(counts),
        relevant_chunks_mean=sum(counts)/len(counts) if counts else 0,relevant_chunks_max=max(counts,default=0),
        relevant_chunk_count_distribution={str(k):v for k,v in sorted(Counter(counts).items())},evidence_roles=dict(Counter(e['evidence_role'] for e in ev)))


def validate_rows(rows,gold,documents,chunks,variants,variant_rows):
    errors=[]
    def check(condition,code,**context):
        if not condition:
            errors.append(dict(code=code,**context))
    check([r['question_id'] for r in rows]==[g['id'] for g in gold],'question_ids_or_order')
    check(len({r['question_id'] for r in rows})==len(rows),'duplicate_question_ids')
    chunk_index={c['chunk_id']:c for values in chunks.values() for c in values}
    for row,g in zip(rows,gold):
        qid=g['id']
        check(row['question']==g['question'] and row['answer']==g['answer'],'changed_question_or_answer',question_id=qid)
        expected=[]
        for mapping,e in zip(row['evidence_mappings'],g['evidence']):
            check(mapping['original_evidence']==e,'changed_original_evidence',question_id=qid)
            spans=[(s['char_start'],s['char_end']) for s in mapping['source_spans']]
            doc=documents.get(e['doc_id'])
            valid_spans=all(0<=a<b<=len(doc['text']) for a,b in spans) if doc else False
            check(valid_spans,'invalid_source_offsets',question_id=qid)
            check(0<=mapping['coverage']<=1,'invalid_coverage',question_id=qid)
            covered=[]
            for m in mapping['matched_chunks']:
                c=chunk_index.get(m['chunk_id'])
                check(c is not None,'invalid_chunk_reference',question_id=qid,chunk_id=m['chunk_id'])
                if c is None:
                    continue
                check(c['doc_id']==e['doc_id'],'invalid_document_reference',question_id=qid)
                actual=[(s['char_start'],s['char_end']) for s in m['covered_spans']]
                intersection=union([x for a,b in spans if (x:=intersect(a,b,c['char_start'],c['char_end']))])
                check(actual==intersection,'invalid_covered_offsets',question_id=qid)
                covered.extend(actual);expected.append(c['chunk_id'])
            if spans:
                check(math.isclose(length(covered)/length(spans),mapping['coverage'],abs_tol=1e-12),'incorrect_union_coverage',question_id=qid)
                touched=[b for b in doc['blocks'] if any(intersect(a,z,b['char_start'],b['char_end']) for a,z in spans)]
                check({b['page_idx'] for b in touched}==set(e['page_indices']),'invalid_page_reference',question_id=qid)
                if mapping['match_method']=='exact':
                    check(len(spans)==1 and doc['text'][spans[0][0]:spans[0][1]]==e['quote'],'invalid_exact_proof',question_id=qid)
                elif mapping['match_method']=='normalized_exact':
                    check(len(spans)==1 and normalize_with_map(doc['text'][spans[0][0]:spans[0][1]])[0]==normalize_with_map(e['quote'])[0],'invalid_normalized_proof',question_id=qid)
                elif mapping['match_method']=='source_block_alignment':
                    check(normalize_with_map(mapping['proof']['verified_text'])[0]==normalize_with_map(e['quote'])[0],'invalid_alignment_proof',question_id=qid)
            if mapping['status']=='complete':
                check(bool(spans) and mapping['coverage']==1 and bool(mapping.get('proof')),'unverified_complete',question_id=qid)
        check(row['relevant_chunk_ids']==list(dict.fromkeys(expected)),'question_labels_mismatch',question_id=qid)
        check(len(row['evidence_mappings'])==len(g['evidence']),'missing_evidence_record',question_id=qid)
        if row['mapping_status']=='complete':
            check(all(e['status']=='complete' for e in row['evidence_mappings']),'incomplete_question_marked_complete',question_id=qid)
    check(variant_rows==inherit_variants(variants,{r['question_id']:r for r in rows}),'incorrect_variant_inheritance')
    return dict(error_count=len(errors),errors=errors)


def load_inputs(args):
    release=args.gold_release.resolve()
    manifest=json.loads((release/'release_manifest.json').read_text(encoding='utf-8'))
    for rel,digest in manifest['files_sha256'].items():
        if baseline.sha(release/rel)!=digest:
            raise ValueError('Gold release checksum mismatch: '+rel)
    dataset=release/'data/evaluation'
    gold=read(dataset/'processed/gold_eval_150.jsonl')
    dev=read(dataset/'splits/dev_30.jsonl');test=read(dataset/'splits/test_120.jsonl')
    assert len(gold)==150 and len(dev)==30 and len(test)==120
    assert Counter(g['language'] for g in gold)==Counter(vi=75,en=75)
    assert len({g['id'] for g in dev+test})==150
    index={g['id']:g for g in gold}
    assert all(g==index[g['id']] for g in dev+test)
    variants=read(dataset/'processed/query_variants_150.jsonl')
    assert len(variants)==150 and len({v['id'] for v in variants})==150
    split_ids={g['id']:'dev' for g in dev}|{g['id']:'test' for g in test}
    if args.dev_only:
        gold=[index[g['id']] for g in dev]
        variants=[v for v in variants if v['question_id'] in {g['id'] for g in dev}]
    needed_docs={e['doc_id'] for g in gold for e in g['evidence']}
    needed_chunks={e['chunk_id'] for g in gold for e in g['evidence']}
    adaptive={}
    with (ROOT/'data/chunked/chunks.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            c=json.loads(line)
            if c['chunk_id'] in needed_chunks:
                adaptive[c['chunk_id']]=c
    assert len(adaptive)==len(needed_chunks),'Missing Adaptive references'
    parent_ids={c['parent_id'] for c in adaptive.values()}
    with (ROOT/'data/chunked/parents.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            p=json.loads(line)
            if p['parent_id'] in parent_ids:
                assert all(c['chunk_id'] in p['child_ids'] and c['doc_id']==p['doc_id'] for c in adaptive.values() if c['parent_id']==p['parent_id'])
                parent_ids.remove(p['parent_id'])
    assert not parent_ids,'Missing Parent references'
    directory=args.chunks.resolve().parent
    stats=json.loads((directory/'chunk_stats.json').read_text(encoding='utf-8'))
    assert baseline.sha(args.chunks)==stats['output_sha256']['chunks.jsonl']
    assert baseline.sha(directory/'documents.jsonl')==stats['output_sha256']['documents.jsonl']
    assert stats['runtime']['normalizer_sha256']==baseline.sha(ROOT/'src/chunk_dataset.py')
    for rel in ('data/chunked/chunks.jsonl','data/chunked/parents.jsonl','data/chunked/chunk_stats.json'):
        assert baseline.sha(ROOT/rel)==stats['protected_sha256_before'][rel], 'Adaptive integrity mismatch: '+rel
    protected_paths=list(release.rglob('*'))+[ROOT/'data/chunked'/name for name in ('chunks.jsonl','parents.jsonl','chunk_stats.json')]
    protected_paths+=list(directory.glob('*'))+[ROOT/'src/chunk_dataset.py',ROOT/'scripts/build_baseline_chunks.py',args.role_decisions]
    protected_paths+=list((ROOT/'data/mineru').rglob('structured_content.json'))
    protected_paths += [ROOT/'data/evaluation/splits/split_manifest.json']
    protected={p.resolve().relative_to(ROOT).as_posix():baseline.sha(p) for p in protected_paths if p.is_file()}
    documents={}
    with (directory/'documents.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            record=json.loads(line)
            if record['doc_id'] not in needed_docs:
                continue
            path=ROOT/'data/mineru'/record['source_path']
            assert baseline.sha(path)==record['source_sha256']
            text,spans,_=baseline.preprocess(baseline.common.load_structured_content(path))
            expected=baseline.document_record(record['doc_id'],record['document_title'],record['source_path'],text,spans,baseline.sha(path))
            assert expected==record,'Canonical source map drift: '+record['doc_id']
            record['blocks']=[dict(page_idx=b['page_idx'],source_index=b['source_index'],type=b['type'],
                char_start=b['char_start'],char_end=b['char_end'],continues_prev=b['continues_prev']) for b in spans]
            documents[record['doc_id']]=record
    assert set(documents)==needed_docs
    chunks=defaultdict(list);seen=set()
    block_indexes={doc_id:{(b['page_idx'],b['source_index']):b for b in doc['blocks']} for doc_id,doc in documents.items()}
    with args.chunks.open(encoding='utf-8') as stream:
        for line in stream:
            c=json.loads(line)
            if c['chunk_id'] in seen:
                raise ValueError('Duplicate target chunk ID')
            seen.add(c['chunk_id'])
            if c['doc_id'] not in needed_docs:
                continue
            doc=documents[c['doc_id']];a,b=c['char_start'],c['char_end']
            if not 0<=a<b<=len(doc['text']) or c['text']!=doc['text'][a:b]:
                raise ValueError('Invalid chunk offsets/text: '+c['chunk_id'])
            assert c['source_path']==doc['source_path']
            blocks=block_indexes[c['doc_id']]
            for r in c['source_blocks']:
                original=blocks[(r['page_idx'],r['source_index'])]
                assert original['char_start']==r['block_char_start'] and original['char_end']==r['block_char_end']
                assert a<=r['char_start']<=r['char_end']<=b
                assert (r['char_start'],r['char_end'])==(max(a,original['char_start']),min(b,original['char_end']))
                assert (r['chunk_char_start'],r['chunk_char_end'])==(r['char_start']-a,r['char_end']-a)
            assert set(c['page_indices'])=={r['page_idx'] for r in c['source_blocks']}
            assert c['page_start']==min(c['page_indices']) and c['page_end']==max(c['page_indices'])
            chunks[c['doc_id']].append({k:c[k] for k in ('chunk_id','doc_id','char_start','char_end','page_indices')})
    assert len(seen)==stats['chunks']['count']
    roles={(r['question_id'],r['chunk_id'],r['quote']):r for r in read(args.role_decisions) if r['action']=='add_evidence'}
    return manifest,gold,variants,dev,test,split_ids,documents,adaptive,chunks,roles,protected


def write_reports(args,rows,stats,verification):
    report_dir=ROOT/'reports/evidence_mapping'/args.output_dir.name
    report_dir.mkdir(parents=True,exist_ok=True)
    details=[dict(question_id=r['question_id'],split=r['split'],question=r['question'],answer=r['answer'],
        language=r['language'],category=r['category'],**e) for r in rows for e in r['evidence_mappings']]
    write_rows(report_dir/'mapping_details.jsonl',details)
    file=report_dir/'verification_runs.json'
    records=json.loads(file.read_text(encoding='utf-8')) if file.exists() else {}
    records['latest_'+('validate_only' if args.validate_only else 'build')]=verification
    dump(file,records)
    lines=['# Gold Evidence Mapping: '+args.method,'','Ngày: 2026-12-02 (Asia/Saigon).',
        '', '## Kết quả', '', '| Chỉ số | Giá trị |','|---|---:|']
    for key in ('questions','evidence_count','evidence_complete','single_chunk','cross_chunk','unresolved','manual_review',
                'coverage_mean','coverage_min','unique_relevant_chunks','total_relevant_chunk_labels','relevant_chunks_mean','relevant_chunks_max'):
        lines.append(f'| {key} | {stats[key]} |')
    lines+=['', 'Phương pháp đối chiếu: '+json.dumps(stats['match_methods'],ensure_ascii=False)+'.',
        'Phân phối số chunk mỗi câu: '+json.dumps(stats['relevant_chunk_count_distribution'],ensure_ascii=False)+'.',
        'Trạng thái câu hỏi: '+json.dumps(stats['question_status'],ensure_ascii=False)+'.',
        f"Có {stats['multi_evidence_same_chunk_questions']} câu mà các Evidence dùng chung ít nhất một chunk; vẫn giữ mapping Evidence riêng và loại trùng nhãn cấp câu.",
        '', '## Dev/Test, ngôn ngữ, nhóm tài liệu', '',
        '| Nhóm | Câu | Evidence | Complete | Single | Cross | Chunk duy nhất | Tổng nhãn | Coverage min |','|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for label,groups in [('split',stats['by_split']),('language',stats['by_language']),('category',stats['by_category'])]:
        for name,s in groups.items():
            lines.append(f"| {label}: {name} | {s['questions']} | {s['evidence_count']} | {s['evidence_complete']} | {s['single_chunk']} | {s['cross_chunk']} | {s['unique_relevant_chunks']} | {s['total_relevant_chunk_labels']} | {s['coverage_min']} |")
    overlap=stats['split_overlap']
    lines+=['', '## Giao nhãn Dev/Test', '',
        f"Chunk chung: {overlap['shared_chunk_count']}; cặp câu liên quan: {len(overlap['question_pairs'])}.",
        'Chi tiết chunk/cặp câu và phần giao Evidence nguồn nằm trong mapping_stats.json: '+json.dumps(overlap['question_pairs'],ensure_ascii=False),
        'Dùng chung chunk là cùng ngữ cảnh retrieval có thể lẫn thông tin giữa câu Dev/Test; không đồng nghĩa dùng chung Evidence. Giữ nguyên split và nhãn hợp lệ; không coi đây là document holdout. Khi đánh giá cần công bố giao chunk và tránh tối ưu theo Test.',
        '', '## So sánh Adaptive', '',
        json.dumps(stats['adaptive_comparison'],ensure_ascii=False),
        'Phân biệt unique ID trên toàn tập với tổng nhãn cộng theo từng câu; không so sánh các số này như thể cùng một đại lượng.',
        '', '## Ngữ nghĩa Evidence và coverage', '',
        'Vai trò lấy đúng quote/Question ID/Child ID từ review_decisions.jsonl: '+json.dumps(stats['evidence_roles'],ensure_ascii=False)+'.',
        'Chưa có quyết định thì unclassified. Không tự tạo nhóm AND/OR; alternative có thể chỉ thay một phần đáp án. Danh sách relevant_chunk_ids là hợp các chunk có giao Evidence, không phải khẳng định mọi chunk đều bắt buộc đồng thời.',
        'Coverage mỗi Evidence là độ dài hợp các khoảng nguồn thực sự được xác minh và bao phủ, chia độ dài hợp source_spans; không tính khoảng văn bản bị bỏ qua giữa các đoạn rời, không cộng trùng overlap. Quote nguyên văn và quote_character_count luôn được lưu; source_character_count có thể khác sau chuẩn hóa whitespace/NFC hoặc bỏ virtual joiner. Evidence chưa xác minh vị trí có coverage 0, không được gắn complete. Coverage nguồn đã xác minh ở cấp câu là union theo Document ID; all_source_locations_verified báo riêng phần chưa xác định. Đây là Mapping Coverage, chưa đo Retrieval Evidence Coverage.',
        '', '## Quy tắc và khả năng tái lập', '',
        'Exact trước; NFC/whitespace exact sau; cuối cùng đối chiếu nội dung trong các source blocks được Adaptive Child tham chiếu theo thứ tự nguồn. Không xóa Markdown, dấu tiếng Việt, toán tử hay số liệu. Các lần xuất hiện được xác nhận bằng Doc ID, trang, refs và khi cần nội dung Adaptive Child; nhiều vị trí còn hợp lệ thì manual. Không chọn occurrence đầu tiên hoặc dùng retrieval/similarity.',
        'Nguồn canonical được tái tạo trực tiếp từ MinerU bằng preprocess của build_baseline_chunks.py và so từng record documents.jsonl. Char offsets là Unicode code point 0-based half-open; không suy từ token index*512. Chunk Unicode ngắn và mọi ranh giới thực đều được sử dụng. Cùng engine dùng được chunk có overlap/gap khi tuân thủ canonical/source-map contract; không tự tạo Parent ID.',
        'Thời gian thực hiện và config/script/input/output checksum trong mapping_manifest.json. --validate-only tái tính mapping và so sánh toàn bộ record/stats/checksum, đồng thời kiểm tra SHA-256 đầu vào trước/sau. Bộ quy tắc được kiểm thử trên Dev trước khi chạy toàn tập; Test chỉ dùng xác định nhãn nguồn, không có retrieval evaluation.',
        '', '## Validation, kiểm thử và dữ liệu bất biến', '',
        f"Validation: {stats['validation']['error_count']} lỗi. Mọi Evidence chưa complete nằm trong mapping_errors.jsonl và manual_review_required.jsonl, kể cả candidate chưa xác nhận.",
        'verification_runs.json ghi kết quả build/validate-only, số file bảo vệ, thời gian và lệnh kiểm thử đã chạy. Mapping_details.jsonl lưu từng Evidence và proof. Không sửa Gold release, Adaptive/Fixed chunks, Parent, MinerU hoặc thành phần/thứ tự split.',
        'Test Gold cũ được sửa ở bản mã làm việc: đọc manifest gốc lưu trong release, kiểm checksum rồi giữ nguyên assertion seed/ID/thứ tự. Không sửa bản test hoặc dữ liệu nào bên trong release.',
        '', '## Điều kiện thực nghiệm tiếp theo', '',
        'Có thể chuyển sang Embedding và chuẩn bị Retrieval Evaluation nếu mọi Evidence complete và validation không lỗi; phải công bố các giới hạn trên và giao Dev/Test. Chưa chạy Embedding, Vector Index, BM25, Reranker hay Retrieval Evaluation trong nhiệm vụ này.',
        '', '## File và lệnh', '',
        'Output: gold_mapping.jsonl, dev_mapping.jsonl, test_mapping.jsonl, query_variants_mapping.jsonl, dev_query_variants_mapping.jsonl, test_query_variants_mapping.jsonl, mapping_stats.json, mapping_errors.jsonl, manual_review_required.jsonl, mapping_manifest.json.',
        'Mã mới: scripts/map_gold_evidence.py; scripts/test_gold_evidence_mapping.py; docs/evidence_mapping.md. Mã cập nhật: scripts/test_gold_finalization.py. Các pilot Dev có thư mục riêng, không phải nhãn chính thức toàn tập.',
        '```powershell',
        '.venv/Scripts/python.exe scripts/map_gold_evidence.py --validate-only',
        '.venv/Scripts/python.exe -m unittest discover -s scripts -p "test_*.py" -v',
        '```','']
    (report_dir/'report.md').write_text('\n'.join(lines),encoding='utf-8')


def run(args):
    started=time.perf_counter()
    manifest,gold,variants,dev,test,splits,documents,adaptive,chunks,roles,protected=load_inputs(args)
    rows=[map_question(g,splits[g['id']],documents,adaptive,chunks,roles,args.method,manifest['version']) for g in gold]
    index={r['question_id']:r for r in rows}
    variant_rows=inherit_variants(variants,index)
    validation=validate_rows(rows,gold,documents,chunks,variants,variant_rows)
    if validation['errors']:
        raise ValueError(json.dumps(validation,ensure_ascii=False))
    dev_rows=[index[g['id']] for g in dev if g['id'] in index]
    test_rows=[index[g['id']] for g in test if g['id'] in index]
    files={'gold_mapping.jsonl':rows,'dev_mapping.jsonl':dev_rows,'test_mapping.jsonl':test_rows,
        'query_variants_mapping.jsonl':variant_rows,
        'dev_query_variants_mapping.jsonl':[v for v in variant_rows if v['split']=='dev'],
        'test_query_variants_mapping.jsonl':[v for v in variant_rows if v['split']=='test']}
    unresolved=[dict(question_id=r['question_id'],split=r['split'],**e) for r in rows for e in r['evidence_mappings'] if e['status']!='complete']
    files['mapping_errors.jsonl']=unresolved
    files['manual_review_required.jsonl']=unresolved
    stats=summary(rows)
    stats.update(by_split={k:summary([r for r in rows if r['split']==k]) for k in ('dev','test')},
        by_language={k:summary([r for r in rows if r['language']==k]) for k in ('vi','en')},
        by_category={k:summary([r for r in rows if r['category']==k]) for k in sorted({r['category'] for r in rows})},
        split_overlap=split_overlap(rows),validation=validation,
        adaptive_comparison=dict(unique_child_ids=len({c for g in gold for c in g['relevant_chunk_ids']}),
            total_child_labels=sum(len(g['relevant_chunk_ids']) for g in gold),
            unique_parent_ids=len({c for g in gold for c in g['relevant_parent_ids']}),
            total_parent_labels=sum(len(g['relevant_parent_ids']) for g in gold)),
        multi_evidence_same_chunk_questions=sum(len([c for e in r['evidence_mappings'] for c in e['matched_chunks']])>len(r['relevant_chunk_ids']) for r in rows))
    changed=[p for p,h in protected.items() if baseline.sha(ROOT/p)!=h]
    assert not changed,'Protected data changed: '+repr(changed)
    output=args.output_dir.resolve()
    allowed=(ROOT/'data/evaluation/mappings').resolve()
    if not output.is_relative_to(allowed) or output==allowed:
        raise ValueError('Output must be a subdirectory of data/evaluation/mappings/')
    if args.validate_only:
        stored_manifest=json.loads((output/'mapping_manifest.json').read_text(encoding='utf-8'))
        assert stored_manifest['mapping_script_sha256']==baseline.sha(Path(__file__))
        assert stored_manifest['protected_sha256']==protected,'Mapping inputs changed'
        for name,digest in stored_manifest['output_sha256'].items():
            assert baseline.sha(output/name)==digest,'Mapping output tampering: '+name
        for name,records in files.items():
            assert read(output/name)==records,'Non-deterministic or stale mapping: '+name
        assert json.loads((output/'mapping_stats.json').read_text(encoding='utf-8'))==stats
        verification=dict(status='passed',deterministic_recompute=True,protected_files=len(protected),
                          protected_files_changed=changed,runtime_seconds=round(time.perf_counter()-started,6),**summary(rows))
        write_reports(args,rows,stats,verification)
        print(json.dumps(verification,ensure_ascii=False))
        return
    if output.exists():
        raise FileExistsError('Use --validate-only or a new output directory')
    output.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='.'+output.name+'-building-',dir=output.parent))
    for name,records in files.items():
        write_rows(stage/name,records)
    dump(stage/'mapping_stats.json',stats)
    output_hashes={p.name:baseline.sha(p) for p in stage.iterdir() if p.is_file()}
    dump(stage/'mapping_manifest.json',dict(schema_version=1,rules_version=RULES_VERSION,
        gold_version=manifest['version'],gold_release_manifest_sha256=baseline.sha(args.gold_release/'release_manifest.json'),
        gold_sha256=manifest['gold_sha256'],chunking_method=args.method,target_chunks_sha256=baseline.sha(args.chunks),
        mapping_script_sha256=baseline.sha(Path(__file__)),normalization='NFC combining sequences + whitespace collapse only; original quote only',
        offsets='0-based half-open Python Unicode code points on canonical documents.jsonl; source token offsets unused',
        coverage='union of covered verified source character spans / union of verified source character spans; no overlap double count; unknown source => 0 evidence coverage',
        config=dict(dev_only=args.dev_only,gold_release=args.gold_release.relative_to(ROOT).as_posix(),chunks=args.chunks.relative_to(ROOT).as_posix()),
        counts=summary(rows),validation=validation,protected_sha256=protected,output_sha256=output_hashes,
        target_chunking_config=json.loads((args.chunks.parent/'chunk_stats.json').read_text(encoding='utf-8'))['config'],
        runtime_seconds=round(time.perf_counter()-started,6)))
    for attempt in range(8):
        try:
            os.rename(stage,output);break
        except PermissionError:
            if attempt==7 or output.exists():
                raise
            time.sleep(.25*(attempt+1))
    write_reports(args,rows,stats,dict(status='passed',protected_files=len(protected),protected_files_changed=changed,
                                    runtime_seconds=round(time.perf_counter()-started,6),validation=validation))
    print(json.dumps(dict(output=output.as_posix(),**summary(rows)),ensure_ascii=False))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gold-release',type=Path,default=ROOT/'data/evaluation/releases/gold_eval_v1.0')
    parser.add_argument('--chunks',type=Path,default=ROOT/'data/chunking_baselines/fixed_512/chunks.jsonl')
    parser.add_argument('--method',default='fixed_512')
    parser.add_argument('--output-dir',type=Path,default=ROOT/'data/evaluation/mappings/fixed_512')
    parser.add_argument('--role-decisions',type=Path,default=ROOT/'reports/gold_evidence_review/review_decisions.jsonl')
    parser.add_argument('--dev-only',action='store_true')
    parser.add_argument('--validate-only',action='store_true')
    args=parser.parse_args()
    for key in ('gold_release','chunks','output_dir','role_decisions'):
        setattr(args,key,getattr(args,key).resolve())
    run(args)


if __name__=='__main__':
    main()
