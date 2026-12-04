"""Regression tests for page provenance, variant inheritance and fixed splits."""
import copy
import unittest
from unittest.mock import patch

import prepare_gold_eval as prep
import split_gold_eval as split


class EvidenceProvenanceTests(unittest.TestCase):
    def chunk(self, refs):
        return dict(source_path='test/structured_content.json',
                    source_blocks=[dict(page_idx=page, source_index=idx) for page, idx in refs])

    def test_quote_crosses_page_boundary(self):
        blocks = {(3, 0):dict(type='text', content='First half'),
                  (4, 0):dict(type='text', content='second half', continues_prev=True)}
        with patch.object(prep, 'source_blocks', return_value=blocks):
            trace = prep.locate_quote(self.chunk(blocks), 'First half second half')
        self.assertEqual(trace['page_indices'], [3, 4])

    def test_quote_on_later_page_does_not_use_chunk_start(self):
        blocks = {(3, 0):dict(type='text', content='Unrelated preface'),
                  (4, 0):dict(type='equation', content='x = y')}
        with patch.object(prep, 'source_blocks', return_value=blocks):
            trace = prep.locate_quote(self.chunk(blocks), '\\[\nx = y\n\\]')
        self.assertEqual(trace['page_indices'], [4])

    def test_repeated_quote_requires_verified_page_preference(self):
        blocks = {(40, 0):dict(type='text', content='Same quote'),
                  (41, 0):dict(type='text', content='Same quote')}
        with patch.object(prep, 'source_blocks', return_value=blocks):
            self.assertIsNone(prep.locate_quote(self.chunk(blocks), 'Same quote'))
            self.assertEqual(prep.locate_quote(self.chunk(blocks), 'Same quote', [41])['page_indices'], [41])
            self.assertIsNone(prep.locate_quote(self.chunk(blocks), 'Same quote', [42]))

    def test_paraphrase_cannot_be_localized(self):
        blocks = {(4, 0):dict(type='text', content='A precise original statement.')}
        with patch.object(prep, 'source_blocks', return_value=blocks):
            self.assertIsNone(prep.locate_quote(self.chunk(blocks), 'An approximate statement.'))


class DatasetIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gold = prep.read_jsonl(prep.PROCESSED/'gold_eval_150.jsonl')
        cls.dev = prep.read_jsonl(split.SPLITS/'dev_30.jsonl')
        cls.test = prep.read_jsonl(split.SPLITS/'test_120.jsonl')

    def test_partition_rejects_missing_or_duplicated_question(self):
        corrupt = copy.deepcopy(self.dev)
        corrupt[0] = corrupt[1]
        with self.assertRaises(AssertionError):
            split.validate_partition(self.gold, corrupt, self.test)

    def test_partition_rejects_stale_answer(self):
        corrupt = copy.deepcopy(self.test)
        corrupt[0]['answer'] = 'Changed answer'
        with self.assertRaises(AssertionError):
            split.validate_partition(self.gold, self.dev, corrupt)

    def test_all_variants_inherit_parent_gold_and_text(self):
        variants = prep.read_jsonl(prep.PROCESSED/'query_variants_150.jsonl')
        index = {g['id']:g for g in self.gold}
        self.assertEqual(len(variants), 150)
        self.assertEqual(len({v['id'] for v in variants}), 150)
        for v in variants:
            g = index[v['question_id']]
            self.assertEqual(v['question'], g['query_variants'][v['variant_index']-1])
            for key in ('answer','relevant_chunk_ids','relevant_parent_ids','relevant_doc_ids','evidence'):
                self.assertEqual(v[key], g[key])


if __name__ == '__main__':
    unittest.main()
