"""Normalize authoritative Gold JSONLs and validate references and exact quotations.

This replaces the absent normalization script, matching the existing processed schema.
Legacy scalar evidence stays compatible with its authoring validator; extra evidence
uses `additional_evidence`, with the same objects as normalized `evidence`.
No chunking, retrieval, embedding, or random selection is performed.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / 'data/evaluation/processed'


def read_jsonl(path):
    with Path(path).open(encoding='utf-8-sig') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows)
    if not path.exists() or path.read_bytes() != text.encode('utf-8'):
        path.write_text(text, encoding='utf-8', newline='\n')


def unique(values):
    return list(dict.fromkeys(values))


def load_sources(directory=None):
    return [(p, read_jsonl(p)) for p in sorted((directory or ROOT / 'data/evaluation/gold').glob('*.jsonl'))]


def load_references(sources):
    wanted = set()
    for _, rows in sources:
        for row in rows:
            wanted.update(row.get('relevant_chunk_ids', []))
            if row.get('chunk_id'):
                wanted.add(row['chunk_id'])
            for e in (row['evidence'] if isinstance(row['evidence'], list) else []) + row.get('additional_evidence', []):
                wanted.add(e['chunk_id'])
    chunks, parents, docs = {}, {}, set()
    child_count = parent_count = 0
    with (ROOT / 'data/chunked/chunks.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            c = json.loads(line)
            child_count += 1
            docs.add(c['doc_id'])
            if c['chunk_id'] in wanted:
                if c['chunk_id'] in chunks:
                    raise ValueError('Duplicate child ID: ' + c['chunk_id'])
                chunks[c['chunk_id']] = c
    wanted_parents = {c['parent_id'] for c in chunks.values()}
    with (ROOT / 'data/chunked/parents.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            p = json.loads(line)
            parent_count += 1
            if p['parent_id'] in wanted_parents:
                if p['parent_id'] in parents:
                    raise ValueError('Duplicate parent ID: ' + p['parent_id'])
                parents[p['parent_id']] = p
    return chunks, parents, dict(children=child_count, parents=parent_count, documents=len(docs))


def normalize(sources, chunks):
    result = []
    for path, rows in sources:
        for row in rows:
            if isinstance(row['evidence'], str):
                raw_evidence = [dict(doc_id=row['doc_id'], chunk_id=row['chunk_id'],
                                     pdf_path=row['source_file'], pages=row.get('evidence_pages', [row['page']]),
                                     quote=row['evidence'], quote_clean=row.get('evidence_clean'))]
            else:
                raw_evidence = row['evidence']
            evidence = []
            for e in raw_evidence + row.get('additional_evidence', []):
                c = chunks[e['chunk_id']]
                normalized = dict(doc_id=e['doc_id'], chunk_id=e['chunk_id'], parent_id=c['parent_id'],
                                  pdf_path=e['pdf_path'], pages=unique(e['pages']),
                                  page_indices=[p-1 for p in unique(e['pages'])], quote=e['quote'],
                                  quote_clean=e.get('quote_clean'))
                if normalized not in evidence:
                    evidence.append(normalized)
            ids = unique(row.get('relevant_chunk_ids', [e['chunk_id'] for e in evidence]))
            item = dict(id=row['id'], category=path.stem, language=row['language'],
                        question=row['question'], answer=row['answer'],
                        difficulty=row.get('difficulty'), question_type=row.get('question_type'),
                        reasoning_type=row.get('reasoning_type'),
                        relevant_doc_ids=unique(chunks[c]['doc_id'] for c in ids),
                        relevant_chunk_ids=ids,
                        relevant_parent_ids=unique(chunks[c]['parent_id'] for c in ids), evidence=evidence,
                        unquoted_relevant_chunk_ids=[c for c in ids if c not in {e['chunk_id'] for e in evidence}],
                        query_variants=row.get('query_variants', []), key_points=row.get('key_points', []),
                        must_not_claim=row.get('must_not_claim', []), document_title=row.get('document_title'),
                        section_path=row.get('section_path'), source_file=row.get('source_file'))
            for field in ('source_quality_notes', 'source_verification'):
                if row.get(field):
                    item[field] = row[field]
            if row.get('needs_manual_review'):
                item['needs_manual_review'] = row['needs_manual_review']
            result.append(item)
    return result


def variants_for(gold):
    labels = ('language', 'answer', 'relevant_doc_ids', 'relevant_chunk_ids', 'relevant_parent_ids',
              'evidence', 'unquoted_relevant_chunk_ids', 'needs_manual_review', 'source_quality_notes', 'source_verification')
    return [dict(id=f"{g['id']}-QV-{i:02}", question_id=g['id'], variant_index=i,
                 question=q, **{k: g[k] for k in labels if k in g})
            for g in gold for i, q in enumerate(g['query_variants'], 1)]


def block_text(block):
    """Read-only serialization matching src/chunk_dataset.py; never runs chunking."""
    def clean(value):
        return value.strip() if isinstance(value, str) else ''
    def parts(key):
        raw = block.get(key, [])
        if isinstance(raw, str):
            return [raw.strip()] if raw.strip() else []
        return [s for x in raw if (s := clean(x.get('content') if isinstance(x, dict) else x))]
    kind, content = block.get('type'), clean(block.get('content'))
    if kind == 'equation':
        return '\\[\n' + content + '\n\\]' if content else ''
    if kind in ('image', 'chart', 'table'):
        prefix = 'Table' if kind == 'table' else 'Image'
        texts = []
        if parts('captions'):
            texts.append(prefix + ' caption: ' + ' '.join(parts('captions')))
        if kind == 'table' and content:
            texts.append(content)
        if parts('footnotes'):
            texts.append(prefix + ' notes: ' + ' '.join(parts('footnotes')))
        return '\n\n'.join(texts)
    if kind == 'code' and content and not content.startswith('```'):
        return '```\n' + content + '\n```'
    return content


@lru_cache(maxsize=128)
def source_blocks(source_path):
    document = json.loads((ROOT / 'data/mineru' / source_path).read_text(encoding='utf-8'))
    return {(page['page_idx'], i): block for page in document['pages'] for i, block in enumerate(page['blocks'])}


def locate_quote(chunk, quote, preferred_pages=None):
    """Map exact quote to actual contributing MinerU blocks, including page crossings.

    Match only the referenced source blocks. No guess from page_start and no fuzzy
    matching. Ambiguous occurrences with different page sets require manual review.
    """
    blocks = source_blocks(chunk['source_path'])
    spans, text = [], ''
    for ref in chunk['source_blocks']:
        key = (ref['page_idx'], ref['source_index'])
        block = blocks[key]
        value = block_text(block)
        if not value:
            continue
        if text:
            text += ' ' if block.get('continues_prev') else '\n\n'
        start = len(text)
        text += value
        spans.append((start, len(text), ref))
    matches = []
    offset = 0
    while quote and (start := text.find(quote, offset)) >= 0:
        end = start + len(quote)
        refs = [ref for a, b, ref in spans if a < end and b > start]
        matches.append(dict(page_indices=sorted({r['page_idx'] for r in refs}), source_blocks=refs))
        offset = start + 1
    if not matches:
        return None
    if preferred_pages is not None:
        for match in matches:
            if match['page_indices'] == preferred_pages:
                return match
    if len({tuple(m['page_indices']) for m in matches}) != 1:
        return None
    return matches[0]


@lru_cache(maxsize=1)
def pdf_catalog():
    rows = json.loads((ROOT/'metadata/document_rename_catalog.json').read_text(encoding='utf-8'))
    return {r['category_path'].replace('\\','/')+'/'+r['mineru_folder']+'/structured_content.json':
            'data/01_raw/'+r['category_path'].replace('\\','/')+'/'+r['raw_file']
            for r in rows if r['mineru_folder'] and r['raw_file']}


def expected_pdf_path(chunk):
    if chunk['doc_id'] == 'EN_UM_UCB_000_lec01':
        verified = 'TLieu-timthem/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/EN_UM_UCB_000_lec01.pdf'
        if (ROOT/verified).is_file():
            return verified
    conventional = 'data/01_raw/' + Path(chunk['source_path']).parent.as_posix() + '.pdf'
    if (ROOT/conventional).is_file():
        return conventional
    catalog = pdf_catalog().get(chunk['source_path'])
    if catalog and (ROOT/catalog).is_file():
        return catalog
    # Explicit inspected mapping; catalog marks these two naming variants unmatched.
    verified = {
        'EN_UM_COR-CS47_002_CS4700-Games1_v5': 'data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/DOC CS4700 Games1 v5.pdf',
        'EN_UM_COR-CS47_012_CS4700-Search1_v9': 'data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/DOC CS4700 Search1 v9.pdf',
    }
    path = verified.get(chunk['doc_id'])
    return path if path and (ROOT/path).is_file() else None


@lru_cache(maxsize=128)
def pdf_page_count(path):
    from pypdf import PdfReader
    return len(PdfReader(str(ROOT / path)).pages)


def validate(gold, chunks, parents, check_pdf=True):
    errors, warnings, traces = [], [], []
    def issue(target, code, g, **extra):
        target.append(dict(code=code, question_id=g['id'], **extra))
    counts = Counter(g['id'] for g in gold)
    for g in gold:
        if counts[g['id']] != 1:
            issue(errors, 'duplicate_question_id', g)
        for key in ('relevant_chunk_ids', 'relevant_parent_ids', 'relevant_doc_ids'):
            if len(g[key]) != len(set(g[key])):
                issue(errors, 'duplicate_label', g, field=key)
        valid = []
        for cid in g['relevant_chunk_ids']:
            if cid not in chunks:
                issue(errors, 'invalid_chunk_reference', g, chunk_id=cid)
                continue
            c = chunks[cid]
            valid.append(c)
            p = parents.get(c['parent_id'])
            if p is None:
                issue(errors, 'invalid_parent_reference', g, parent_id=c['parent_id'])
            elif cid not in p['child_ids'] or p['doc_id'] != c['doc_id']:
                issue(errors, 'child_parent_mismatch', g, chunk_id=cid)
        if set(g['relevant_parent_ids']) != {c['parent_id'] for c in valid}:
            issue(errors, 'parent_labels_mismatch', g)
        if set(g['relevant_doc_ids']) != {c['doc_id'] for c in valid}:
            issue(errors, 'doc_labels_mismatch', g)
        quoted = set()
        for e in g['evidence']:
            cid = e['chunk_id']
            c = chunks.get(cid)
            if c is None:
                issue(errors, 'invalid_chunk_reference', g, chunk_id=cid)
                continue
            quoted.add(cid)
            if cid not in g['relevant_chunk_ids'] or e['doc_id'] != c['doc_id'] or e['parent_id'] != c['parent_id']:
                issue(errors, 'evidence_reference_mismatch', g, chunk_id=cid)
            if not e['quote'] or e['quote'] not in c['text']:
                issue(errors, 'invalid_quote', g, chunk_id=cid)
            expected_pdf = expected_pdf_path(c)
            if expected_pdf is None:
                issue(warnings, 'source_pdf_unavailable', g, chunk_id=cid, pdf_path=e['pdf_path'])
            elif e['pdf_path'] != expected_pdf or not (ROOT / e['pdf_path']).is_file():
                issue(errors, 'invalid_pdf_reference', g, chunk_id=cid, expected=expected_pdf)
            trace = locate_quote(c, e['quote'], e['page_indices'])
            traces.append(dict(question_id=g['id'], chunk_id=cid, quote=e['quote'],
                               structured_content='data/mineru/' + c['source_path'], trace=trace))
            if not trace:
                issue(warnings, 'unverifiable_source_pages', g, chunk_id=cid)
            elif e['page_indices'] != trace['page_indices']:
                issue(errors, 'invalid_page_reference', g, chunk_id=cid,
                      actual=e['page_indices'], expected=trace['page_indices'])
            if (e['pages'] != [i+1 for i in e['page_indices']] or not e['page_indices']
                    or any(not c['page_start'] <= i <= c['page_end'] for i in e['page_indices'])):
                issue(errors, 'invalid_page_reference', g, chunk_id=cid)
            if check_pdf and (ROOT / e['pdf_path']).is_file():
                if any(p < 1 or p > pdf_page_count(e['pdf_path']) for p in e['pages']):
                    issue(errors, 'invalid_page_reference', g, chunk_id=cid)
        missing = [c for c in g['relevant_chunk_ids'] if c not in quoted]
        for cid in missing:
            issue(warnings, 'missing_evidence', g, chunk_id=cid)
        if g['unquoted_relevant_chunk_ids'] != missing:
            issue(errors, 'stale_unquoted_labels', g)
        for review in g.get('needs_manual_review', []):
            if not any(w['question_id'] == g['id'] and w['code'] == review['code'] for w in warnings):
                issue(warnings, review['code'], g, reason=review['reason'])
    if len(gold) != 150 or Counter(g['language'] for g in gold) != Counter(en=75, vi=75):
        errors.append(dict(code='invalid_question_counts_or_language_balance'))
    if len(variants_for(gold)) != 150:
        errors.append(dict(code='invalid_variant_count'))
    return dict(error_count=len(errors), warning_count=len(warnings), errors=errors, warnings=warnings,
                counts=dict(gold_questions=len(gold), query_variants=len(variants_for(gold)),
                            languages=dict(Counter(g['language'] for g in gold)),
                            relevant_child_ids=sum(len(g['relevant_chunk_ids']) for g in gold),
                            relevant_parent_ids=sum(len(g['relevant_parent_ids']) for g in gold),
                            evidence_count=sum(len(g['evidence']) for g in gold))), traces


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    sources = load_sources()
    chunks, parents, counts = load_references(sources)
    gold = normalize(sources, chunks)
    if args.validate_only:
        assert read_jsonl(PROCESSED / 'gold_eval_150.jsonl') == gold, 'Normalized file differs from authoritative sources'
        assert read_jsonl(PROCESSED / 'query_variants_150.jsonl') == variants_for(gold)
    else:
        write_jsonl(PROCESSED / 'gold_eval_150.jsonl', gold)
        write_jsonl(PROCESSED / 'query_variants_150.jsonl', variants_for(gold))
    report, _ = validate(gold, chunks, parents)
    report['dataset_counts'] = counts
    (PROCESSED / 'validation_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('errors','warnings')}, ensure_ascii=False))
    raise SystemExit(bool(report['errors']))


if __name__ == '__main__':
    main()
