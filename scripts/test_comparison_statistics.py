import math
import unittest

import numpy as np

from comparison_statistics import ANALYSIS_PLAN,improvement,paired_bootstrap,stable_seed,win_tie_loss
from comparison_report import evidence_features


class ComparisonStatisticsTests(unittest.TestCase):
    def test_zero_differences_have_zero_ci(self):
        result=paired_bootstrap([0,0,0],["q1","q2","q3"],"unit-zero",replicates=1000)
        self.assertEqual(result["mean_difference"],0)
        self.assertEqual(result["ci"],[0,0])
        self.assertEqual(result["multiplicity_adjusted_ci"],[0,0])

    def test_constant_paired_gain(self):
        result=paired_bootstrap([.25,.25,.25],["q1","q2","q3"],"unit-gain",replicates=1000)
        self.assertEqual(result["ci"],[.25,.25])
        self.assertEqual(result["mean_difference"],.25)

    def test_reference_numpy_percentile_reproduction(self):
        values=np.array([-.5,0,.25,1.])
        result=paired_bootstrap(values,["q0","q1","q2","q3"],"oracle",replicates=400)
        draw=np.random.default_rng(stable_seed("oracle")).integers(0,4,size=(400,4))
        expected=np.quantile(values[draw].mean(axis=1),[.025,.975],method="linear")
        np.testing.assert_allclose(result["ci"],expected,atol=1e-15)
        self.assertEqual(result["replicates"],400)

    def test_deterministic_seed_and_repeat(self):
        args=([0,1,-1],["q1","q2","q3"],"repeat")
        self.assertEqual(paired_bootstrap(*args,replicates=1000),paired_bootstrap(*args,replicates=1000))

    def test_variant_cluster_not_treated_as_independent_questions(self):
        result=paired_bootstrap([1.,1.,0.],["q1","q1","q2"],"variants",replicates=2000)
        self.assertEqual(result["question_clusters"],2)
        self.assertEqual(result["query_count"],3)
        self.assertAlmostEqual(result["mean_difference"],2/3)
        self.assertEqual(result["ci"],[0.,1.])

    def test_single_question_degeneracy_reported(self):
        result=paired_bootstrap([.5,.5],["q1","q1"],"one",replicates=200)
        self.assertTrue(result["degenerate"])
        self.assertEqual(result["ci"],[.5,.5])

    def test_empty_nan_or_unpaired_bootstrap_rejected(self):
        for values,clusters in [([],[]),([math.nan],["q"]),([math.inf],["q"]),([1,0],["q"])]:
            with self.subTest(values=values),self.assertRaises(ValueError):
                paired_bootstrap(values,clusters,"bad",replicates=100)

    def test_invalid_replicate_count_rejected(self):
        for n in (0,-1,1.5,True):
            with self.subTest(n=n),self.assertRaises(ValueError):
                paired_bootstrap([1],["q"],"bad",replicates=n)

    def test_bonferroni_interval_is_not_narrower(self):
        result=paired_bootstrap([0,.5,1,0,.5,1],list("abcdef"),"bonferroni",replicates=1000)
        self.assertLessEqual(result["multiplicity_adjusted_ci"][0],result["ci"][0])
        self.assertGreaterEqual(result["multiplicity_adjusted_ci"][1],result["ci"][1])
        self.assertAlmostEqual(result["adjusted_confidence"],.9975)

    def test_win_tie_loss_with_frozen_tolerance(self):
        self.assertEqual(win_tie_loss([1,-1,0,1e-14,-1e-14]),dict(win=1,tie=3,loss=1))

    def test_relative_improvement_baseline_zero_not_infinite(self):
        self.assertIsNone(improvement(.5,0)["relative_improvement_percent"])
        self.assertEqual(improvement(.5,0)["relative_status"],"undefined_baseline_zero")
        self.assertEqual(improvement(.75,.5)["relative_improvement_percent"],50)

    def test_recall_ceiling_uses_all_relevant_chunks(self):
        label=dict(relevant_chunk_ids=list(range(12)),evidence_mappings=[
            dict(doc_id="d",evidence_role="unclassified"),dict(doc_id="d2",evidence_role="direct")])
        result=evidence_features(label)
        self.assertEqual(result["recall_ceiling_at_5"],5/12)
        self.assertEqual(result["document_structure"],"multiple_documents")
        self.assertEqual(result["relevant_chunk_structure"],"more_than_5")

    def test_plan_does_not_add_overall_score_or_change_five_metrics(self):
        from retrieval_metrics import METRIC_NAMES
        self.assertIsNone(ANALYSIS_PLAN["overall_score"])
        self.assertEqual(ANALYSIS_PLAN["official_metrics"],list(METRIC_NAMES))
        self.assertEqual(ANALYSIS_PLAN["baseline"],"CH01")
        self.assertEqual(ANALYSIS_PLAN["bootstrap"]["replicates"],10000)


if __name__=="__main__":
    unittest.main()
