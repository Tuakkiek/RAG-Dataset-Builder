from copy import deepcopy
import unittest
from pathlib import Path
import tempfile
from test_gold_v2_support import fixture
from gold_v2_audit import audit
from gold_v2_acceptance import acceptance_records,validate_bulk
from embedding_io import atomic_json,sha,read
from evaluation_inputs import jsonl_bytes
from release_gold_v2 import run
from gold_v2_common import approved_release,paths

class BulkAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=fixture(Path(self.tmp.name));self.data=audit(self.root)
        self.reviews,self.approval=acceptance_records(self.data,"FIXTURE research lead","Explicit fixture bulk acceptance without independent review")

    def test_release_and_downstream_validator_accept_honest_bulk(self):
        r=self.root/'reviews.jsonl';r.write_bytes(jsonl_bytes(self.reviews))
        a=self.root/'approval.json';self.approval['review_records_sha256']=sha(r);atomic_json(a,self.approval)
        result=run(self.root,a,r)
        self.assertFalse(result['independent_review_performed'])
        self.assertEqual(approved_release(self.root),result)
        labels=read(paths(self.root)['release']/'adapter/label_decisions.json')
        self.assertTrue(any(x['excluded_unverified_candidate_ids'] for x in labels))
        self.assertTrue(any(x['excluded_source_labels_without_quote'] for x in labels))

    def test_bulk_rejects_fabricated_review_flags(self):
        for field in ('question_answer_variant_checked','evidence_pages_source_checked','independent_review_performed'):
            rows=deepcopy(self.reviews);rows[0][field]=True
            with self.subTest(field=field),self.assertRaises(ValueError):validate_bulk(self.data,rows,self.approval)

    def test_integrity_and_authority_fail_closed(self):
        for field,value in [('source_fingerprint','wrong'),('authorization_sha256','wrong'),('approved_role','unknown'),('independent_review_performed',True)]:
            approval=dict(self.approval,**{field:value})
            with self.subTest(field=field),self.assertRaises(ValueError):validate_bulk(self.data,self.reviews,approval)
        for rows in (self.reviews[:-1],self.reviews+[self.reviews[0]]):
            with self.assertRaises(ValueError):validate_bulk(self.data,rows,self.approval)
        bad=deepcopy(self.reviews);bad[0]['question_fingerprint']='wrong'
        with self.assertRaises(ValueError):validate_bulk(self.data,bad,self.approval)

    def test_source_errors_and_candidate_promotion_blocked(self):
        data=dict(self.data,issues=[dict(code='source_error')])
        with self.assertRaises(ValueError):validate_bulk(data,self.reviews,self.approval)
        bad=deepcopy(self.reviews)
        row=next(r for r in bad if r['candidate_decisions'])
        row['candidate_decisions']={k:'include_in_gold' for k in row['candidate_decisions']}
        with self.assertRaises(ValueError):validate_bulk(self.data,bad,self.approval)

if __name__=='__main__':unittest.main()
