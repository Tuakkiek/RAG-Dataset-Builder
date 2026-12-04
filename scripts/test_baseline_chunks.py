import copy
import json
import random
import tempfile
import unittest
from pathlib import Path

import build_baseline_chunks as baseline


class BaselineChunkTests(unittest.TestCase):
    def fixture(self):
        return dict(pages=[dict(page_idx=0,blocks=[
            dict(type='header',content='REMOVE HEADER'),
            dict(type='doc_title',content='Title'),
            dict(type='text',content='Tiếng Việt và emoji 📚🙂. '*90),
            dict(type='table',content='| A | B |\n|---|---|\n| 1 | 2 |',captions=['Caption']),
            dict(type='equation',content=r'E = mc^2'),
            dict(type='image',image_source='images/a.jpg',captions=['Photo']),
            dict(type='image',image_source='images/metadata-only.jpg'),
        ]),dict(page_idx=1,blocks=[
            dict(type='text',content='continued',continues_prev=True),
            dict(type='code',content='print("hello")'),
            dict(type='footer',content='REMOVE FOOTER'),
            dict(type='page_number',content='REMOVE NUMBER'),
            dict(type='index',content='REMOVE INDEX'),
            dict(type='image',image_source='images/eof.jpg'),
        ])])

    def test_common_preprocessing_and_media(self):
        text,spans,counts=baseline.preprocess(self.fixture())
        self.assertNotIn('REMOVE',text)
        self.assertIn('Table caption: Caption\n\n| A | B |',text)
        self.assertIn('\\[\nE = mc^2\n\\]',text)
        self.assertIn('Image caption: Photo continued',text)
        self.assertIn('```\nprint("hello")\n```',text)
        self.assertEqual(sum(counts['filtered_by_type'].values()),4)
        for s in spans:
            self.assertEqual(text[s['char_start']:s['char_end']],s['text'])

    def test_ascii_fixed_boundaries_ignore_sentences(self):
        text='Here is a sentence.\n\nMore text. '*400
        windows,total=baseline.fixed_windows(text,512)
        self.assertTrue(all(w['source_token_count']==512 for w in windows[:-1]))
        self.assertEqual(''.join(w['text'] for w in windows),text)
        self.assertEqual(sum(w['source_token_count'] for w in windows),total)

    def test_unicode_boundaries_do_not_insert_replacement_characters(self):
        text=('Tiếng Việt 📚🙂漢字 e\u0301\n'*1300)+'\n  '
        windows,total=baseline.fixed_windows(text,512)
        self.assertGreater(sum(w['boundary_adjustment_tokens'] for w in windows),0)
        self.assertEqual(''.join(w['text'] for w in windows).encode(),text.encode())
        self.assertEqual(windows[-1]['token_end'],total)
        for w in windows:
            self.assertEqual(text[w['char_start']:w['char_end']],w['text'])
            self.assertLessEqual(len(baseline.common.ENCODING.encode(w['text'],disallowed_special=())),512)
            self.assertNotIn('\ufffd',w['text'])
        for a,b in zip(windows,windows[1:]):
            self.assertEqual(a['char_end'],b['char_start'])
            self.assertEqual(a['token_end'],b['token_start'])

    def test_spans_pages_and_metadata_only_anchors(self):
        text,spans,_=baseline.preprocess(self.fixture())
        chunks,_=baseline.materialize_chunks('DOC_ID','Title','x/structured_content.json',text,spans,512)
        refs=[r for c in chunks for r in c['source_blocks']]
        self.assertEqual({(r['page_idx'],r['source_index']) for r in refs},
                         {(s['page_idx'],s['source_index']) for s in spans})
        self.assertEqual(sum(any(x['path']=='images/eof.jpg' for x in c['images']) for c in chunks),1)
        self.assertEqual(sum(any(x['path']=='images/metadata-only.jpg' for x in c['images']) for c in chunks),1)
        for c in chunks:
            self.assertEqual(c['text'],text[c['char_start']:c['char_end']])
            for ref in c['source_blocks']:
                self.assertEqual(c['text'][ref['chunk_char_start']:ref['chunk_char_end']],
                                 text[ref['char_start']:ref['char_end']])
            self.assertEqual(c['page_start'],min(c['page_indices']))
            self.assertEqual(c['page_end'],max(c['page_indices']))
        self.assertTrue(any(c['tables'] for c in chunks))
        self.assertTrue(any(c['equations'] for c in chunks))

    def test_repeatability_and_special_token_literals(self):
        text=('Literal <|endoftext|> is data, not a special token. '*200)
        a=baseline.fixed_windows(text,512)
        self.assertEqual(a,baseline.fixed_windows(text,512))
        self.assertEqual(''.join(w['text'] for w in a[0]),text)

    def test_random_multilingual_partition_properties(self):
        rng=random.Random(42)
        for _ in range(20):
            text=''.join(rng.choice(['abc',' ', '\n', 'ộ','🙂','漢','e\u0301']) for _ in range(500))
            windows,_=baseline.fixed_windows(text,64)
            self.assertEqual(''.join(w['text'] for w in windows),text)
            self.assertTrue(all(0<w['token_count']<=64 for w in windows))

    def test_rejects_silently_lost_invalid_blocks_and_empty_documents(self):
        with self.assertRaises(ValueError):
            baseline.preprocess(dict(pages=[dict(page_idx=0,blocks=['bad block'])]))
        with self.assertRaises(ValueError):
            baseline.preprocess(dict(pages=[]))

    def test_validator_rejects_metadata_tampering_even_with_updated_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            source=root/'doc/structured_content.json'
            source.parent.mkdir()
            source.write_text(json.dumps(self.fixture(),ensure_ascii=False),encoding='utf-8')
            output=root/'output'
            output.mkdir()
            text,spans,_=baseline.preprocess(self.fixture())
            chunks,_=baseline.materialize_chunks('DOC','Title','doc/structured_content.json',text,spans,512)
            document=baseline.document_record('DOC','Title','doc/structured_content.json',text,spans,baseline.sha(source))
            for name,rows in [('chunks.jsonl',chunks),('documents.jsonl',[document])]:
                with (output/name).open('w',encoding='utf-8') as stream:
                    for row in rows:
                        baseline.emit(stream,row)
            stats=dict(config=dict(chunk_size=512),chunks=dict(count=len(chunks)),protected_sha256_before={},
                       output_sha256={n:baseline.sha(output/n) for n in ('chunks.jsonl','documents.jsonl')})
            baseline.write_json(output/'chunk_stats.json',stats)
            registry=dict(documents=[dict(source_path='doc/structured_content.json',doc_id='DOC',document_title='Title')])
            self.assertEqual(baseline.validate_output(output,[source],registry,root,512)['status'],'passed')
            chunks[0]['source_blocks'][0]['page_idx']=100
            with (output/'chunks.jsonl').open('w',encoding='utf-8') as stream:
                for row in chunks:
                    baseline.emit(stream,row)
            stats['output_sha256']['chunks.jsonl']=baseline.sha(output/'chunks.jsonl')
            baseline.write_json(output/'chunk_stats.json',stats)
            with self.assertRaises(AssertionError):
                baseline.validate_output(output,[source],registry,root,512)


if __name__=='__main__':
    unittest.main()
