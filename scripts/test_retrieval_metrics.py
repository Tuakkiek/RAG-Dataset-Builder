import math
import unittest

from retrieval_metrics import METRIC_NAMES,evidence_coverage,macro_average,query_metrics,union


def evidence(doc,start,end,matches):
    return dict(doc_id=doc,source_spans=[dict(char_start=start,char_end=end)],
                matched_chunks=[dict(chunk_id=chunk,covered_spans=[dict(char_start=a,char_end=b)]) for chunk,a,b in matches])


class MetricsTests(unittest.TestCase):
    def label(self):
        return dict(relevant_chunk_ids=["a","b","c"],evidence_mappings=[
            evidence("doc",0,10,[("a",0,6),("b",4,10)]),
            evidence("other",0,10,[("c",0,10)])])

    def test_perfect_all_five_metrics(self):
        self.assertEqual(query_metrics(["a","b","c"],self.label()),{name:1.0 for name in METRIC_NAMES})

    def test_zero_all_five_metrics(self):
        self.assertEqual(query_metrics([],self.label()),{name:0.0 for name in METRIC_NAMES})

    def test_partial_and_rank_discount(self):
        result=query_metrics(["x","a","y","z","w","b","c"],self.label())
        self.assertEqual(result["hit_at_5"],1)
        self.assertAlmostEqual(result["recall_at_5"],1/3)
        self.assertEqual(result["mrr_at_10"],0.5)
        self.assertAlmostEqual(result["ndcg_at_10"],(1/math.log2(3)+1/math.log2(7)+1/math.log2(8))/(1+1/math.log2(3)+0.5))
        self.assertEqual(result["evidence_coverage_at_5"],0.3)

    def test_hit_and_coverage_strict_top_five(self):
        r=query_metrics(["x1","x2","x3","x4","x5","a"],self.label())
        self.assertEqual(r["hit_at_5"],0)
        self.assertEqual(r["recall_at_5"],0)
        self.assertEqual(r["evidence_coverage_at_5"],0)
        self.assertEqual(r["mrr_at_10"],1/6)

    def test_mrr_and_ndcg_strict_top_ten(self):
        r=query_metrics([str(i) for i in range(10)]+["a"],self.label())
        self.assertEqual(r["mrr_at_10"],0)
        self.assertEqual(r["ndcg_at_10"],0)

    def test_recall_denominator_is_all_relevant_chunks(self):
        label=dict(relevant_chunk_ids=[str(i) for i in range(12)],evidence_mappings=[])
        r=query_metrics(label["relevant_chunk_ids"],label)
        self.assertEqual(r["recall_at_5"],5/12)
        self.assertAlmostEqual(r["ndcg_at_10"],1)

    def test_overlap_evidence_and_chunks_deduplicate(self):
        label=dict(evidence_mappings=[evidence("d",0,10,[("a",0,7),("b",5,10)]),
                                     evidence("d",5,15,[("a",5,7),("c",10,15)])])
        self.assertEqual(evidence_coverage(label,["a","b"]),10/15)
        self.assertEqual(evidence_coverage(label,["a","b","c"]),1)

    def test_same_offsets_on_distinct_documents_do_not_merge(self):
        self.assertEqual(evidence_coverage(self.label(),["a","b"]),0.5)

    def test_retrieval_order_does_not_change_coverage(self):
        self.assertEqual(evidence_coverage(self.label(),["c","a"]),evidence_coverage(self.label(),["a","c"]))

    def test_spans_clip_to_labeled_source(self):
        label=dict(evidence_mappings=[evidence("d",2,8,[("a",0,100)])])
        self.assertEqual(evidence_coverage(label,["a"]),1)

    def test_adjacent_union(self):
        self.assertEqual(union([dict(char_start=a,char_end=b) for a,b in [(5,10),(0,5),(2,3),(20,25)]]),[(0,10),(20,25)])

    def test_invalid_offsets(self):
        for a,b in [(-1,2),(3,2),(0,0),(0.0,2),(True,3)]:
            with self.subTest(a=a,b=b),self.assertRaises(ValueError):
                union([dict(char_start=a,char_end=b)])

    def test_duplicate_retrieved_ids_rejected(self):
        with self.assertRaises(ValueError):
            query_metrics(["a","a"],self.label())

    def test_empty_relevance_is_zero(self):
        self.assertEqual(query_metrics(["a"],dict(relevant_chunk_ids=[],evidence_mappings=[])),{n:0. for n in METRIC_NAMES})

    def test_macro_average_not_micro(self):
        self.assertEqual(macro_average([dict(metrics={n:0. for n in METRIC_NAMES}),dict(metrics={n:1. for n in METRIC_NAMES})]),
                         {n:0.5 for n in METRIC_NAMES})

    def test_empty_macro_rejected(self):
        with self.assertRaises(ValueError):
            macro_average([])


if __name__=="__main__":
    unittest.main()
