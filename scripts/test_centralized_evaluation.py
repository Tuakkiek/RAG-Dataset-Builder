from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import weakref

import retrieval_evaluation
from embedding_io import read,rows
from evaluate_retrieval import run
from test_evaluation_support import fixture,fixture_approval


class CentralizedEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="centralized-native-")
        self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name)
        with redirect_stdout(io.StringIO()):fixture(self.root)

    def test_default_local_cli_api_runs_all_five_without_packaging(self):
        with patch("package_all_experiments.run",side_effect=AssertionError):
            run(self.root,"dev")
        records=list(rows(self.root/"reports/retrieval_evaluation/dev/per_query.jsonl"))
        primary=[r for r in records if r["query_family"]=="primary"]
        variants=[r for r in records if r["query_family"]=="variants"]
        self.assertEqual(len(primary),10)
        self.assertEqual(len(variants),10)
        self.assertEqual({r["experiment_id"] for r in primary},{f"CH0{i}" for i in range(1,6)})
        self.assertFalse((self.root/"artifacts/experiments").exists())

    def test_one_native_index_alive_at_a_time(self):
        original=retrieval_evaluation.load_cpu_index
        previous=[]
        def tracked(*args):
            if previous:self.assertIsNone(previous[-1](),"Previous method's FAISS Index is still alive")
            index,ids=original(*args)
            previous.append(weakref.ref(index))
            return index,ids
        with patch.object(retrieval_evaluation,"load_cpu_index",side_effect=tracked):
            run(self.root,"dev")
        self.assertEqual(len(previous),5)
        self.assertTrue(all(reference() is None for reference in previous))

    def test_statistics_plan_is_frozen_before_test(self):
        path=fixture_approval(self.root)
        freeze=read(path)
        plan=freeze["payload"]["protocol"]["analysis_plan"]
        self.assertEqual(plan["baseline"],"CH01")
        self.assertEqual(plan["bootstrap"]["replicates"],10000)
        self.assertIsNone(plan["overall_score"])
        run(self.root,"test")
        manifest=read(self.root/"reports/retrieval_evaluation/test/run_manifest.json")
        self.assertEqual(manifest["binding"]["freeze_sha256"],freeze["payload_sha256"])


if __name__=="__main__":
    unittest.main()
