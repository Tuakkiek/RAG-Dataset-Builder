import copy
import hashlib
import json
import unittest
from pathlib import Path

import map_gold_evidence as m


def fixture(text='abcdefghij',quote=None,doc_id='D',pages=None,blocks=None):
    blocks=blocks or [dict(char_start=0,char_end=len(text),page_idx=0,source_index=0,type='text')]
    doc=dict(doc_id=doc_id,text=text,blocks=blocks)
    evidence=dict(doc_id=doc_id,chunk_id=doc_id+'_C1',parent_id=doc_id+'_P1',quote=quote or text,
                  pages=[p+1 for p in (pages or [0])],page_indices=pages or [0],pdf_path='source.pdf')
    adaptive=dict(doc_id=doc_id,chunk_id=evidence['chunk_id'],parent_id=evidence['parent_id'],text=quote or text,
        page_start=0,page_end=max(b['page_idx'] for b in blocks),
        source_blocks=[dict(page_idx=b['page_idx'],source_index=b['source_index'],type=b['type']) for b in blocks])
    return doc,adaptive,evidence


def chunks(ranges,doc='D'):
    return [dict(chunk_id=f'{doc}_FIXED_C{i}',doc_id=doc,char_start=a,char_end=b,page_indices=[0]) for i,(a,b) in enumerate(ranges)]


class EvidenceLocationTests(unittest.TestCase):
    def test_single_chunk(self):
        doc,a,e=fixture()
        loc=m.locate_evidence(doc,a,e)
        self.assertEqual(loc['match_method'],'exact')
        matches,cov,_,_=m.map_spans([(0,10)],chunks([(0,10)]),'D')
        self.assertEqual((len(matches),cov),(1,1))

    def test_two_chunks(self):
        matches,cov,_,_=m.map_spans([(1,9)],chunks([(0,5),(5,10)]),'D')
        self.assertEqual((len(matches),cov),(2,1))

    def test_more_than_two_chunks(self):
        matches,cov,_,_=m.map_spans([(0,10)],chunks([(0,3),(3,6),(6,10)]),'D')
        self.assertEqual((len(matches),cov),(3,1))

    def test_multiple_evidence_same_chunk(self):
        doc,a,e=fixture()
        g=self.gold([e,copy.deepcopy(e)])
        row=m.map_question(g,'dev',{'D':doc},{a['chunk_id']:a},{'D':chunks([(0,10)])},{},'fixed','v1')
        self.assertEqual(len(row['relevant_chunk_ids']),1)
        self.assertEqual(len(row['evidence_mappings']),2)

    def gold(self,evidence):
        return dict(id='Q',question='Question',answer='Answer',language='vi',category='01_sach',
                    relevant_doc_ids=['D'],relevant_chunk_ids=['D_C1'],relevant_parent_ids=['D_P1'],evidence=evidence)

    def test_duplicate_occurrence_disambiguated_by_page_and_source_block(self):
        doc,a,e=fixture('same same','same',pages=[1],blocks=[
            dict(char_start=0,char_end=4,page_idx=0,source_index=0,type='text'),
            dict(char_start=5,char_end=9,page_idx=1,source_index=0,type='text')])
        a['source_blocks']=a['source_blocks'][1:]
        self.assertEqual(m.locate_evidence(doc,a,e)['source_spans'],[dict(char_start=5,char_end=9)])

    def test_duplicate_inside_same_block_ambiguous_not_first(self):
        doc,a,e=fixture('same same','same')
        loc=m.locate_evidence(doc,a,e)
        self.assertEqual(loc['reason'],'ambiguous_source_occurrence')
        self.assertEqual(len(loc['candidates']),2)

    def test_adaptive_child_context_disambiguates_same_block(self):
        doc,a,e=fixture('same first; same second','same')
        a['text']='same second'
        self.assertEqual(m.locate_evidence(doc,a,e)['source_spans'],[dict(char_start=12,char_end=16)])

    def test_same_quote_wrong_document_rejected(self):
        doc,a,e=fixture()
        doc['doc_id']='OTHER'
        self.assertEqual(m.locate_evidence(doc,a,e)['reason'],'document_mismatch')
        with self.assertRaises(ValueError):
            m.map_spans([(0,5)],chunks([(0,5)],'OTHER'),'D')

    def test_unicode_vietnamese_original_offsets(self):
        doc,a,e=fixture('Đây là tiếng Việt 📚','tiếng Việt 📚')
        loc=m.locate_evidence(doc,a,e)
        span=loc['source_spans'][0]
        self.assertEqual(doc['text'][span['char_start']:span['char_end']],e['quote'])

    def test_nfc_position_map_preserves_original_codepoints(self):
        doc,a,e=fixture('Cafe\u0301 tiếng Việt','Café tiếng Việt')
        loc=m.locate_evidence(doc,a,e)
        self.assertEqual(loc['match_method'],'normalized_exact')
        self.assertEqual(loc['source_spans'][0]['char_end'],len(doc['text']))

    def test_latex_table_and_code_kept_exact(self):
        for text in (r'\[ A \lor C \]', '| 1 | 2 |\n|---|---|', '```\nx = 12\n```'):
            doc,a,e=fixture(text)
            self.assertEqual(m.locate_evidence(doc,a,e)['match_method'],'exact')

    def test_whitespace_crlf_normalization(self):
        doc,a,e=fixture('alpha\r\n\n beta','alpha beta')
        loc=m.locate_evidence(doc,a,e)
        self.assertEqual(loc['match_method'],'normalized_exact')
        self.assertEqual(loc['source_character_count'],len(doc['text']))

    def test_numbers_logic_and_diacritics_never_erased(self):
        for source,target in [('x = 12','x = 21'),('A ∧ B','A ∨ B'),('má','ma')]:
            doc,a,e=fixture(source,target)
            self.assertEqual(m.locate_evidence(doc,a,e)['status'],'needs_manual_review')

    def test_absent_quote_not_mapped_by_same_page(self):
        doc,a,e=fixture('content','absent')
        self.assertEqual(m.locate_evidence(doc,a,e)['status'],'needs_manual_review')

    def test_partial_coverage(self):
        matches,cov,covered,total=m.map_spans([(0,10)],chunks([(0,4)]),'D')
        self.assertEqual((cov,covered,total),(.4,4,10))

    def test_overlap_union_not_double_counted(self):
        _,cov,covered,total=m.map_spans([(0,10)],chunks([(0,7),(3,10)]),'D')
        self.assertEqual((cov,covered,total),(1,10,10))

    def test_code_indentation_must_not_be_normalized_away(self):
        doc,a,e=fixture('```\nif x:\n    run()\n```','```\nif x:\nrun()\n```')
        doc['blocks'][0]['type']='code'
        self.assertEqual(m.locate_evidence(doc,a,e)['status'],'needs_manual_review')

    def test_overlapping_chunks_full_containment_counts_as_single(self):
        doc,a,e=fixture();g=self.gold([e])
        row=m.map_question(g,'dev',{'D':doc},{a['chunk_id']:a},{'D':chunks([(0,10),(0,7)])},{},'sliding','v1')
        self.assertEqual(row['evidence_mappings'][0]['match_type'],'single_chunk')
        self.assertEqual(len(row['evidence_mappings'][0]['matched_chunks']),2)

    def test_short_unicode_chunk_offsets_not_nominal_size(self):
        matches,cov,_,_=m.map_spans([(3,7)],chunks([(0,4),(4,9)]),'D')
        self.assertEqual([x['covered_characters'] for x in matches],[1,3])
        self.assertEqual(cov,1)

    def test_invalid_offsets(self):
        with self.assertRaises(ValueError):
            m.map_spans([(-1,5)],chunks([(0,5)]),'D')
        with self.assertRaises(ValueError):
            m.map_spans([(0,5)],chunks([(4,2)]),'D')

    def test_discontinuous_source_alignment_excludes_intervening_text(self):
        text='alpha OMITTED beta'
        blocks=[dict(char_start=0,char_end=5,page_idx=0,source_index=0,type='text'),
                dict(char_start=6,char_end=13,page_idx=0,source_index=1,type='text'),
                dict(char_start=14,char_end=18,page_idx=0,source_index=2,type='text')]
        doc,a,e=fixture(text,'alpha\n\nbeta',blocks=blocks)
        a['source_blocks']=[a['source_blocks'][0],a['source_blocks'][2]]
        loc=m.locate_evidence(doc,a,e)
        self.assertEqual(loc['match_method'],'source_block_alignment')
        self.assertEqual(loc['source_character_count'],9)
        self.assertEqual(loc['source_spans'],[dict(char_start=0,char_end=5),dict(char_start=14,char_end=18)])
        _,cov,covered,total=m.map_spans([(0,5),(14,18)],chunks([(0,18)]),'D')
        self.assertEqual((cov,covered,total),(1,9,9))

    def test_invalid_reference_caught(self):
        doc,a,e=fixture()
        g=self.gold([e]);c={'D':chunks([(0,10)])}
        row=m.map_question(g,'dev',{'D':doc},{a['chunk_id']:a},c,{},'fixed','v1')
        row['evidence_mappings'][0]['matched_chunks'][0]['chunk_id']='MISSING'
        result=m.validate_rows([row],[g],{'D':doc},c,[],[])
        self.assertIn('invalid_chunk_reference',[e['code'] for e in result['errors']])

    def test_variants_inherit_and_split_order_preserved(self):
        doc,a,e=fixture();g=self.gold([e])
        row=m.map_question(g,'test',{'D':doc},{a['chunk_id']:a},{'D':chunks([(0,10)])},{},'fixed','v1')
        variants=[dict(id='V2',question_id='Q',variant_index=2,question='second'),dict(id='V1',question_id='Q',variant_index=1,question='first')]
        values=m.inherit_variants(variants,{'Q':row})
        self.assertEqual([v['variant_id'] for v in values],['V2','V1'])
        self.assertTrue(all(v['split']=='test' and v['evidence_mappings']==row['evidence_mappings'] for v in values))

    def test_deterministic_output(self):
        doc,a,e=fixture();g=self.gold([e])
        args=(g,'dev',{'D':doc},{a['chunk_id']:a},{'D':chunks([(0,6),(6,10)])},{},'fixed','v1')
        self.assertEqual(m.map_question(*args),m.map_question(*args))

    def test_statistics_survive_json_roundtrip_without_type_drift(self):
        doc,a,e=fixture();g=self.gold([e])
        row=m.map_question(g,'dev',{'D':doc},{a['chunk_id']:a},{'D':chunks([(0,10)])},{},'fixed','v1')
        stats=m.summary([row])
        self.assertEqual(stats,json.loads(json.dumps(stats)))

    def test_overlap_detected_without_repartition(self):
        doc,a,e=fixture();g=self.gold([e])
        first=m.map_question(g,'dev',{'D':doc},{a['chunk_id']:a},{'D':chunks([(0,10)])},{},'fixed','v1')
        second=copy.deepcopy(first);second.update(question_id='Q2',split='test')
        before=copy.deepcopy([first,second])
        result=m.split_overlap([first,second])
        self.assertEqual(result['shared_chunk_count'],1)
        self.assertTrue(result['question_pairs'][0]['shared_source_evidence'])
        self.assertEqual([first,second],before)

    def test_role_is_unclassified_without_review_and_alternative_preserved(self):
        doc,a,e=fixture();g=self.gold([e])
        args=(g,'dev',{'D':doc},{a['chunk_id']:a},{'D':chunks([(0,10)])})
        row=m.map_question(*args,{},'fixed','v1')
        self.assertEqual(row['evidence_mappings'][0]['evidence_role'],'unclassified')
        review=dict(classification='C. Alternative Evidence')
        row=m.map_question(*args,{('Q',e['chunk_id'],e['quote']):review},'fixed','v1')
        self.assertEqual(row['evidence_mappings'][0]['evidence_role'],'alternative')
        self.assertEqual(row['evidence_groups'],[])

    def test_release_and_chunk_dataset_hashes_match_recorded_integrity(self):
        root=m.ROOT
        release=root/'data/evaluation/releases/gold_eval_v1.0'
        manifest=json.loads((release/'release_manifest.json').read_text(encoding='utf-8'))
        for path,digest in manifest['files_sha256'].items():
            self.assertEqual(m.baseline.sha(release/path),digest)
        stats=json.loads((root/'data/chunking_baselines/fixed_512/chunk_stats.json').read_text(encoding='utf-8'))
        for path in ('data/chunked/chunks.jsonl','data/chunked/parents.jsonl'):
            self.assertEqual(m.baseline.sha(root/path),stats['protected_sha256_before'][path])
        self.assertEqual(m.baseline.sha(root/'data/chunking_baselines/fixed_512/chunks.jsonl'),stats['output_sha256']['chunks.jsonl'])


if __name__=='__main__':
    unittest.main()
