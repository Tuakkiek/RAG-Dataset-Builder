"""Rebuild Dev/Test ONLY from a fixed manifest; never randomly choose questions.

--capture-existing is a one-time recovery when the original manifest is missing.
It records existing ordered IDs and explicitly leaves historical seed/method unknown.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from prepare_gold_eval import ROOT, PROCESSED, read_jsonl, variants_for, write_jsonl

SPLITS = ROOT / 'data/evaluation/splits'
MANIFEST = SPLITS / 'split_manifest.json'


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def overlaps(dev, test):
    return {key: sorted({v for g in dev for v in g[key]} & {v for g in test for v in g[key]})
            for key in ('relevant_chunk_ids', 'relevant_parent_ids', 'relevant_doc_ids')}


def capture_existing():
    if MANIFEST.exists():
        raise ValueError('Refusing to overwrite an existing manifest')
    gold = read_jsonl(PROCESSED / 'gold_eval_150.jsonl')
    dev, test = read_jsonl(SPLITS / 'dev_30.jsonl'), read_jsonl(SPLITS / 'test_120.jsonl')
    validate_partition(gold, dev, test)
    manifest = dict(schema_version=1, provenance='Recovered from existing ordered Dev/Test JSONL IDs; original manifest absent',
                    random_seed=None, original_split_method=None,
                    reconstruction_method='fixed_question_id_membership_no_resampling',
                    dev_question_ids=[g['id'] for g in dev], test_question_ids=[g['id'] for g in test],
                    baseline_overlaps=overlaps(dev, test),
                    original_file_sha256={str(p.relative_to(ROOT)).replace('\\','/'):sha256(p) for p in
                                          (PROCESSED/'gold_eval_150.jsonl', SPLITS/'dev_30.jsonl', SPLITS/'test_120.jsonl')})
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return manifest


def validate_partition(gold, dev, test):
    ids = [g['id'] for g in gold]
    dids, tids = [g['id'] for g in dev], [g['id'] for g in test]
    assert len(ids) == len(set(ids)) == 150
    assert len(dids) == len(set(dids)) == 30
    assert len(tids) == len(set(tids)) == 120
    assert not set(dids) & set(tids)
    assert set(dids) | set(tids) == set(ids)
    index = {g['id']:g for g in gold}
    assert all(g == index[g['id']] for g in dev+test), 'Split content differs from full Gold'


def rebuild(validate_only=False):
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    gold = read_jsonl(PROCESSED / 'gold_eval_150.jsonl')
    index = {g['id']:g for g in gold}
    dev = [index[qid] for qid in manifest['dev_question_ids']]
    test = [index[qid] for qid in manifest['test_question_ids']]
    validate_partition(gold, dev, test)
    files = {'dev_30.jsonl':dev, 'test_120.jsonl':test,
             'dev_query_variants.jsonl':variants_for(dev), 'test_query_variants.jsonl':variants_for(test)}
    for name, rows in files.items():
        if validate_only:
            assert read_jsonl(SPLITS/name) == rows, 'Stale split: '+name
        else:
            write_jsonl(SPLITS/name, rows)
    current_overlap = overlaps(dev, test)
    new_overlap = {key: sorted(set(value)-set(manifest['baseline_overlaps'][key])) for key,value in current_overlap.items()}
    paths = [PROCESSED/'gold_eval_150.jsonl', PROCESSED/'query_variants_150.jsonl', PROCESSED/'validation_report.json']
    paths += [SPLITS/name for name in files]
    paths += sorted((ROOT/'data/evaluation/gold').glob('*.jsonl'))
    checksums = {p.relative_to(ROOT).as_posix(): sha256(p) for p in paths}
    stats = {name:dict(questions=len(rows), languages=dict(Counter(g['language'] for g in rows)),
                      query_variants=len(variants_for(rows)),
                      relevant_child_ids=sum(len(g['relevant_chunk_ids']) for g in rows),
                      relevant_parent_ids=sum(len(g['relevant_parent_ids']) for g in rows),
                      evidence_count=sum(len(g['evidence']) for g in rows)) for name,rows in [('dev',dev),('test',test)]}
    updates = dict(file_sha256=checksums, statistics=stats, current_overlaps=current_overlap, newly_added_overlaps=new_overlap)
    if validate_only:
        assert all(manifest.get(key)==value for key,value in updates.items()), 'Stale manifest checksums/statistics'
    else:
        manifest.update(updates)
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture-existing', action='store_true')
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    if args.capture_existing:
        capture_existing()
        print('Captured 30 Dev and 120 Test IDs; historical seed/method remain unknown.')
    else:
        m = rebuild(args.validate_only)
        print(json.dumps(dict(statistics=m['statistics'], newly_added_overlaps=m['newly_added_overlaps']), ensure_ascii=False))


if __name__ == '__main__':
    main()
