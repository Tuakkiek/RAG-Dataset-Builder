import itertools
import json
import unittest

import finalize_gold_eval as final
import prepare_gold_eval as prep
import split_gold_eval as split


class FinalGoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gold=prep.read_jsonl(prep.PROCESSED/'gold_eval_150.jsonl')
        cls.index={g['id']:g for g in cls.gold}

    def test_resolution_is_sound_but_not_equivalence(self):
        assignments=list(itertools.product((False,True),repeat=3))
        self.assertTrue(all(not ((a or b) and ((not b) or c)) or (a or c) for a,b,c in assignments))
        self.assertTrue(any(((a or b) and ((not b) or c)) != (a or c) for a,b,c in assignments))
        g=self.index['GOLD-01-017']
        self.assertEqual(g['answer'],final.ANSWER)
        self.assertIn('mệnh đề rỗng □',g['answer'])
        self.assertEqual(g['key_points'],final.POINTS)
        self.assertEqual(g['must_not_claim'],final.FORBIDDEN)
        self.assertIsNone(g['evidence'][0]['quote_clean'])
        self.assertEqual(g['source_quality_notes'],[final.NOTE])

    def test_original_quotes_and_labels_preserved(self):
        old=prep.read_jsonl(final.OUT/'backup_before_finalization/processed/gold_eval_150.jsonl')
        for a,b in zip(old,self.gold):
            for k in ('question','id','relevant_chunk_ids','relevant_parent_ids','query_variants'):
                self.assertEqual(a[k],b[k])
            self.assertEqual([e['quote'] for e in a['evidence']],[e['quote'] for e in b['evidence']])
            if a['id']!='GOLD-01-017':
                self.assertEqual(a['answer'],b['answer'])

    def test_pdf_found_and_verified(self):
        g=self.index['GOLD-09-016']
        self.assertEqual(g['evidence'][0]['pdf_path'],final.PDF)
        self.assertEqual(g['evidence'][0]['pages'],[41])
        self.assertEqual(g['source_verification']['status'],'verified_original_pdf')
        self.assertEqual(g['source_verification']['pdf_sha256'],split.sha256(prep.ROOT/final.PDF))

    def test_original_split_membership_order_and_seed(self):
        # The uploaded temporary copy was removed; use the checksummed historical
        # artifact retained INSIDE the frozen release, without modifying the release.
        release=prep.ROOT/'data/evaluation/releases/gold_eval_v1.0'
        relative='reports/gold_evidence_review/finalization/original_split_artifacts/split_manifest.json'
        manifest=json.loads((release/'release_manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(split.sha256(release/relative),manifest['files_sha256'][relative])
        original=json.loads((release/relative).read_text(encoding='utf-8'))
        for name,file in [('dev','dev_30.jsonl'),('test','test_120.jsonl')]:
            self.assertEqual([g['id'] for g in prep.read_jsonl(split.SPLITS/file)],original[name]['question_ids'])
        self.assertEqual(original['seed'],42)

    def test_corrected_metadata_inherited_by_variants(self):
        for v in prep.read_jsonl(prep.PROCESSED/'query_variants_150.jsonl'):
            g=self.index[v['question_id']]
            for k in ('source_quality_notes','source_verification'):
                self.assertEqual(v.get(k),g.get(k))


if __name__=='__main__':
    unittest.main()
