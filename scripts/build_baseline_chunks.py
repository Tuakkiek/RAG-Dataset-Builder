"""Build CH02 directly from MinerU, using Adaptive's block normalization only.

Default: fixed_size, cl100k_base, 512 tokens maximum, zero overlap.
No sentence/section/page boundary heuristics. UTF-8-safe token boundaries are
required to preserve text. This may produce a non-final chunk below 512 tokens.
Sliding/recursive methods are deliberately deferred; unsupported CLI values fail.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
import chunk_dataset as common

SOURCE_ROOT = ROOT/'data/mineru'
BASELINES = ROOT/'data/chunking_baselines'
SCHEMA_VERSION = 1


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def emit(stream, value):
    stream.write(json.dumps(value, ensure_ascii=False)+'\n')


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8', newline='\n')


def protected_inputs(files):
    paths = list((ROOT/'data/chunked').glob('*'))
    paths += list((ROOT/'data/evaluation/releases/gold_eval_v1.0').rglob('*'))
    for directory in ('gold','processed','splits'):
        paths += list((ROOT/'data/evaluation'/directory).glob('*'))
    paths += [ROOT/'src/chunk_dataset.py'] + list(files)
    return {p.resolve().relative_to(ROOT).as_posix():sha(p) for p in sorted(set(paths)) if p.is_file()}


def preprocess(document):
    """Canonical document text + exact Python code-point offsets for normalized blocks.

    Append nonempty block.text using Adaptive's continues_prev join rule, without
    calling split_group, split_table_content, build_parent_child or any chunker.
    Zero-text media blocks have a point anchor and remain available as metadata.
    """
    raw = common.flatten_pages(document)
    kept, excluded, errors = common.filter_blocks(raw)
    stack, spans, pieces = [], [], []
    cursor = 0
    for block in kept:
        page = block.get('page_idx')
        if not isinstance(page,int) or page < 0:
            raise ValueError('Invalid zero-based page index')
        unit = common.normalize_block(block, common.update_heading_stack(stack,block))
        if unit is None:
            continue
        text = unit['text']
        if text and cursor:
            separator = ' ' if unit['continues_prev'] else '\n\n'
            pieces.append(separator)
            cursor += len(separator)
        start = cursor
        if text:
            pieces.append(text)
            cursor += len(text)
        spans.append(dict(char_start=start,char_end=cursor, **unit))
    if errors:
        raise ValueError('Malformed blocks: '+json.dumps(errors,ensure_ascii=False))
    text = ''.join(pieces)
    if not text:
        raise ValueError('Document has no normalized text')
    # Do not silently repair malformed UTF-8 / isolated Unicode surrogates.
    text.encode('utf-8',errors='strict')
    refs = [(s['page_idx'],s['source_index']) for s in spans]
    if len(refs)!=len(set(refs)):
        raise ValueError('Duplicate page_idx/source_index in a document')
    return text,spans,dict(raw=len(raw),kept_after_filter=len(kept),
                           normalized=len(spans),filtered_by_type=excluded)


def fixed_windows(text, size, encoding=None):
    """Partition the original document token stream; decode strictly, never replace.

    Return [start,end) code-point and original token offsets, with the ACTUAL
    re-encoded chunk token_count (which can differ from original token span).
    No trimming, inserted characters, repeated tokens or lost trailing content.
    """
    enc = encoding or common.ENCODING
    tokens = enc.encode(text,disallowed_special=())
    pieces = [enc.decode_single_token_bytes(token) for token in tokens]
    raw = b''.join(pieces)
    if raw != text.encode('utf-8'):
        raise ValueError('Tokenizer bytes do not roundtrip')
    byte_offsets = [0]
    for piece in pieces:
        byte_offsets.append(byte_offsets[-1]+len(piece))
    windows=[]
    token_start=char_start=0
    while token_start<len(tokens):
        nominal = min(token_start+size,len(tokens))
        token_end=nominal
        while token_end>token_start:
            byte_end=byte_offsets[token_end]
            if byte_end<len(raw) and raw[byte_end]&0xC0==0x80:
                token_end-=1
                continue
            value=raw[byte_offsets[token_start]:byte_end].decode('utf-8',errors='strict')
            count=len(enc.encode(value,disallowed_special=()))
            if count<=size:
                break
            token_end-=1
        if token_end==token_start:
            raise ValueError(f'Chunk size {size} cannot contain a complete Unicode character at token {token_start}')
        char_end=char_start+len(value)
        assert text[char_start:char_end]==value
        windows.append(dict(char_start=char_start,char_end=char_end,token_start=token_start,
            token_end=token_end,token_count=count,source_token_count=token_end-token_start,
            boundary_adjustment_tokens=nominal-token_end,text=value))
        char_start=char_end
        token_start=token_end
    assert char_start==len(text)
    assert ''.join(w['text'] for w in windows)==text
    return windows,len(tokens)


def materialize_chunks(doc_id,title,source_path,text,spans,size):
    windows,total_tokens=fixed_windows(text,size)
    chunks=[]
    starts=[w['char_start'] for w in windows]
    assigned=[[] for _ in windows]
    for span in spans:
        a,b=span['char_start'],span['char_end']
        i=max(0,bisect.bisect_right(starts,a)-1)
        if a==b:
            assigned[i].append(span)
        else:
            while i<len(windows) and windows[i]['char_start']<b:
                if windows[i]['char_end']>a:
                    assigned[i].append(span)
                i+=1
    for i,(window,members) in enumerate(zip(windows,assigned),1):
        a,b=window['char_start'],window['char_end']
        refs=[]
        media={k:[] for k in ('images','tables','equations')}
        for span in members:
            start,end=max(a,span['char_start']),min(b,span['char_end'])
            refs.append(dict(**span['source_blocks'][0],char_start=start,char_end=end,
                block_char_start=span['char_start'],block_char_end=span['char_end'],
                chunk_char_start=start-a,chunk_char_end=end-a,metadata_only=span['char_start']==span['char_end']))
            for key in media:
                media[key].extend(span[key])
        pages=sorted({s['page_idx'] for s in members})
        section_paths=[]
        for s in members:
            if s['section_path'] not in section_paths:
                section_paths.append(s['section_path'])
        chunks.append(dict(schema_version=SCHEMA_VERSION,
            chunk_id=f'{doc_id}_FIXED{size}_C{i:06d}',doc_id=doc_id,document_title=title,
            chunking_method='fixed_size',chunk_size=size,chunk_overlap=0,encoding='cl100k_base',
            source_path=source_path,**window,page_start=min(pages) if pages else None,
            page_end=max(pages) if pages else None,page_indices=pages,source_blocks=refs,
            section_paths=section_paths,block_types=list(dict.fromkeys(s['type'] for s in members)),
            **{key:common.unique_items(value) for key,value in media.items()}))
    assert ''.join(c['text'] for c in chunks)==text
    assert all(0<c['token_count']<=size for c in chunks)
    return chunks,total_tokens


def document_record(doc_id,title,source_path,text,spans,source_sha):
    return dict(schema_version=SCHEMA_VERSION,doc_id=doc_id,document_title=title,source_path=source_path,
        source_sha256=source_sha,text=text,text_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest(),
        char_count=len(text),offset_unit='Python Unicode code points; zero-based half-open [start,end)',
        blocks=[{k:v for k,v in s.items() if k not in ('text','continues_prev','heading_level')} for s in spans])


def audit_adaptive(registry,canonicals,totals):
    """Read-only comparison with existing outputs; never use their text to build CH02."""
    expected=registry['blocks']
    config_match=registry['encoding']=='cl100k_base' and set(registry['config']['excluded_types'])==common.EXCLUDED_TYPES
    selected=set(canonicals)
    blocks_match=all(totals[k]==expected[k] for k in ('raw','kept_after_filter','filtered_by_type')) if len(selected)==len(registry['documents']) else None
    direct=set(); referenced=set(); failures=[]; by_doc=Counter(); titles={}
    with (ROOT/'data/chunked/chunks.jsonl').open(encoding='utf-8') as stream:
        return _audit_stream(stream, registry,canonicals,totals,config_match,blocks_match)


def _audit_stream(stream,registry,canonicals,totals,config_match,blocks_match):
    selected=set(canonicals)
    direct=set(); referenced=set(); failures=[]; by_doc=Counter()
    for line in stream:
        c=json.loads(line)
        if c['source_path'] not in selected:
            continue
        entry=canonicals[c['source_path']]
        if c['doc_id']!=entry['doc_id'] or c['document_title']!=entry['title']:
            raise ValueError('Adaptive registry identity mismatch: '+c['chunk_id'])
        by_doc[c['doc_id']]+=1
        for ref in c['source_blocks']:
            key=(ref['page_idx'],ref['source_index'])
            qualified=(c['source_path'],*key)
            block=entry['blocks'].get(key)
            if block is None or ref['type']!=block['type']:
                failures.append(dict(chunk_id=c['chunk_id'],source_ref=ref))
                continue
            referenced.add(qualified)
            if block['text'] and block['text'] in c['text']:
                direct.add(qualified)
    text_blocks={(path,*key) for path,e in canonicals.items() for key,b in e['blocks'].items() if b['text']}
    missing_refs=sorted(text_blocks-referenced)
    registry_counts={row['doc_id']:row['child_count'] for row in registry['documents'] if row['source_path'] in selected}
    if dict(by_doc)!=registry_counts:
        raise ValueError('Adaptive child counts do not match registry')
    result=dict(config_matches_recorded_adaptive=config_match,full_corpus_filter_counts_match=blocks_match,
        adaptive_documents_seen=len(by_doc),adaptive_child_counts_match_registry=True,text_blocks=len(text_blocks),
        text_blocks_exact_in_at_least_one_existing_child=len(text_blocks&direct),
        text_blocks_not_whole_in_any_child=len(text_blocks-direct),text_blocks_without_adaptive_reference=len(missing_refs),
        missing_reference_examples=missing_refs[:30],invalid_source_refs=failures[:30],invalid_source_ref_count=len(failures),
        historical_preprocessing_source_hash_available=False,
        interpretation='Same current block functions, recorded tokenizer/filter config, and measured filter counts. Exact whole-block matches are observed evidence; split/merged blocks and table-header repetition prevent claiming byte-identical full Adaptive document input. Baseline uses original normalized blocks once, never repeats table headers or uses Adaptive chunks as input.',
        adaptive_child_counts=dict(by_doc))
    if not config_match or blocks_match is False or failures:
        raise ValueError('Adaptive preprocessing audit failed: '+json.dumps(result,ensure_ascii=False))
    return result


def token_distribution(values):
    values=sorted(values)
    def percentile(p):
        return values[max(0,math.ceil(p*len(values))-1)]
    return dict(min=values[0],max=values[-1],mean=round(statistics.mean(values),6),
        p50=percentile(.50),p95=percentile(.95),p99=percentile(.99),histogram=dict(sorted(Counter(values).items())))


def validate_output(output,files,registry,source_root,size):
    stats=json.loads((output/'chunk_stats.json').read_text(encoding='utf-8'))
    for name,h in stats['output_sha256'].items():
        if sha(output/name)!=h:
            raise ValueError('Output checksum mismatch: '+name)
    assert stats['config']['chunk_size']==size
    with (output/'chunks.jsonl').open(encoding='utf-8') as chunks_file, (output/'documents.jsonl').open(encoding='utf-8') as docs_file:
        return _validate_records(chunks_file,docs_file,stats,files,registry,source_root,size)


def _validate_records(chunks_file,docs_file,stats,files,registry,source_root,size):
    index={r['source_path']:r for r in registry['documents']}
    chunk_stream=(json.loads(s) for s in chunks_file)
    doc_stream=(json.loads(s) for s in docs_file)
    count=0
    for path in files:
        rel=path.relative_to(source_root).as_posix()
        row=index[rel]
        text,spans,_=preprocess(common.load_structured_content(path))
        doc=document_record(row['doc_id'],row['document_title'],rel,text,spans,sha(path))
        assert next(doc_stream)==doc, 'Canonical document drift: '+rel
        chunks,_=materialize_chunks(row['doc_id'],row['document_title'],rel,text,spans,size)
        for c in chunks:
            assert next(chunk_stream)==c, 'Chunk/provenance differs: '+c['chunk_id']
            count+=1
    sentinel=object()
    assert next(chunk_stream,sentinel) is sentinel and next(doc_stream,sentinel) is sentinel
    assert count==stats['chunks']['count']
    for p,h in stats['protected_sha256_before'].items():
        assert sha(ROOT/p)==h, 'Protected input changed: '+p
    return dict(status='passed',documents=len(files),chunks=count,exact_source_reconstruction=True,
                offsets_metadata_tokens_and_ids_recomputed=True,protected_inputs_unchanged=True)


def build(args):
    source_root=args.source_root.resolve()
    files=common.discover_input_files(args.input)
    if len(files)!=args.expected_documents:
        raise ValueError(f'Expected {args.expected_documents} documents, found {len(files)}')
    registry=json.loads(args.registry.read_text(encoding='utf-8'))
    index={r['source_path']:r for r in registry['documents']}
    assert len(index)==len(registry['documents']) and len({r['doc_id'] for r in registry['documents']})==len(index)
    for p in files:
        rel=p.relative_to(source_root).as_posix()
        if rel not in index:
            raise ValueError('Source absent in authoritative Adaptive document registry: '+rel)
    output=(args.output_dir or BASELINES/f'fixed_{args.chunk_size}').resolve()
    # Keep writes away from source data, Adaptive, Gold, scripts and repository root.
    if not output.is_relative_to(BASELINES.resolve()) or output==BASELINES.resolve():
        raise ValueError('Output must be a dedicated subdirectory of data/chunking_baselines/')
    if args.validate_only:
        result=validate_output(output,files,registry,source_root,args.chunk_size)
        print(json.dumps(result,ensure_ascii=False))
        return
    if output.exists():
        raise FileExistsError(f'Refusing to overwrite {output}; use --validate-only or a new --output-dir')
    protected=protected_inputs(files)
    output.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='.'+output.name+'-building-',dir=output.parent))
    errors=[];documents=[];canonicals={};values=[]
    totals=dict(raw=0,kept_after_filter=0,normalized=0,filtered_by_type=Counter())
    try:
        with (stage/'chunks.jsonl').open('w',encoding='utf-8',newline='\n') as chunk_out, (stage/'documents.jsonl').open('w',encoding='utf-8',newline='\n') as doc_out:
            for number,path in enumerate(files,1):
                rel=path.relative_to(source_root).as_posix()
                row=index[rel]
                text,spans,counts=preprocess(common.load_structured_content(path))
                chunks,source_tokens=materialize_chunks(row['doc_id'],row['document_title'],rel,text,spans,args.chunk_size)
                record=document_record(row['doc_id'],row['document_title'],rel,text,spans,sha(path))
                emit(doc_out,record)
                for c in chunks:
                    emit(chunk_out,c)
                    values.append(c['token_count'])
                canonicals[rel]=dict(doc_id=row['doc_id'],title=row['document_title'],
                    blocks={(b['page_idx'],b['source_index']):dict(text=b['text'],type=b['type']) for b in spans})
                for k in ('raw','kept_after_filter','normalized'):
                    totals[k]+=counts[k]
                totals['filtered_by_type'].update(counts['filtered_by_type'])
                documents.append(dict(doc_id=row['doc_id'],source_path=rel,source_sha256=record['source_sha256'],
                    text_sha256=record['text_sha256'],char_count=len(text),source_tokens=source_tokens,
                    chunk_count=len(chunks),chunk_tokens=sum(c['token_count'] for c in chunks),
                    boundary_adjusted_chunks=sum(c['boundary_adjustment_tokens']>0 for c in chunks),
                    nonfinal_chunks_below_size=sum(c['token_count']<args.chunk_size for c in chunks[:-1]),
                    tail_token_count=chunks[-1]['token_count'],content_preserved=True,blocks=counts))
                if number%20==0 or number==len(files):
                    print(f'Processed {number}/{len(files)} documents; chunks={len(values)}',flush=True)
        totals['filtered_by_type']=dict(totals['filtered_by_type'])
        audit=audit_adaptive(registry,canonicals,totals)
        write_json(stage/'preprocessing_audit.json',audit)
        changed=[p for p,h in protected.items() if sha(ROOT/p)!=h]
        if changed:
            raise ValueError('Protected inputs changed: '+repr(changed))
        (stage/'errors.jsonl').write_text('',encoding='utf-8')
        stats=dict(schema_version=SCHEMA_VERSION,experiment_id='CH02' if args.chunk_size==512 else None,
            pipeline='scripts/build_baseline_chunks.py',config=dict(method='fixed_size',chunk_size=args.chunk_size,
                chunk_overlap=0,encoding='cl100k_base',excluded_types=sorted(common.EXCLUDED_TYPES),
                boundary_policy='max token window; back off to whole UTF-8 character and reencoded token_count <= size; never sentence-aware',
                text_join='space if continues_prev else two newlines; no leading separator, no trimming chunk slices',
                char_offsets='Python Unicode code points, zero-based half-open in documents.jsonl text; includes inserted join separators',
                token_offsets='zero-based half-open in the ORIGINAL full document cl100k_base token stream',
                metadata_only_policy='zero-length canonical anchor assigned to containing/following window; EOF attaches to final window'),
            runtime=dict(python=platform.python_version(),tiktoken=importlib.metadata.version('tiktoken'),
                normalizer_sha256=sha(ROOT/'src/chunk_dataset.py'),builder_sha256=sha(Path(__file__))),
            input=dict(document_count=len(files),source_root=source_root.relative_to(ROOT).as_posix(),
                registry_path=args.registry.resolve().relative_to(ROOT).as_posix(),registry_sha256=sha(args.registry)),
            blocks=totals,chunks=dict(count=len(values),token_count=token_distribution(values),
                exactly_full=sum(x==args.chunk_size for x in values),below_size=sum(x<args.chunk_size for x in values),
                source_tokens=sum(d['source_tokens'] for d in documents),reencoded_chunk_tokens=sum(values),
                boundary_adjusted_chunks=sum(d['boundary_adjusted_chunks'] for d in documents),
                nonfinal_chunks_below_size=sum(d['nonfinal_chunks_below_size'] for d in documents)),
            preservation=dict(all_documents_exactly_reconstructed=True,character_coverage='contiguous, no overlap/gaps',
                input_hashes_unchanged=True,protected_files_checked=len(protected)),
            error_count=0,documents=documents,protected_sha256_before=protected,
            output_sha256={name:sha(stage/name) for name in ('chunks.jsonl','documents.jsonl','errors.jsonl','preprocessing_audit.json')})
        write_json(stage/'chunk_stats.json',stats)
        # Publish only a completely successful build, without overwriting old runs.
        # Indexers/antivirus can briefly keep newly written directories open on Windows.
        # Retry only this reversible publication step, never overwrite an existing run.
        for attempt in range(8):
            try:
                os.rename(stage,output)
                break
            except PermissionError:
                if output.exists() or attempt==7:
                    raise
                time.sleep(.25*(attempt+1))
        print(json.dumps(dict(output=output.as_posix(),documents=len(files),chunks=len(values),errors=0),ensure_ascii=False))
    except Exception as exc:
        errors.append(dict(severity='error',error=type(exc).__name__,message=str(exc),source_path=locals().get('rel')))
        if (stage/'chunk_stats.json').exists():
            # Do not invalidate checksummed chunking errors after a publication failure.
            write_json(stage/'publication_failure.json',errors)
        else:
            with (stage/'errors.jsonl').open('w',encoding='utf-8') as stream:
                for error in errors:
                    emit(stream,error)
        print(f'FAILED; unpublished diagnostics: {stage}',file=sys.stderr)
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,default=SOURCE_ROOT)
    parser.add_argument('--source-root',type=Path,default=SOURCE_ROOT)
    parser.add_argument('--registry',type=Path,default=ROOT/'data/chunked/chunk_stats.json')
    parser.add_argument('--method',choices=['fixed_size'],default='fixed_size')
    parser.add_argument('--chunk-size',type=int,default=512)
    parser.add_argument('--chunk-overlap',type=int,choices=[0],default=0)
    parser.add_argument('--expected-documents',type=int,default=380)
    parser.add_argument('--output-dir',type=Path)
    parser.add_argument('--validate-only',action='store_true')
    args=parser.parse_args()
    if args.chunk_size<=0 or args.expected_documents<=0:
        parser.error('chunk-size and expected-documents must be positive')
    build(args)


if __name__=='__main__':
    main()
