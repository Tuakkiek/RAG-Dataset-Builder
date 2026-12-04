from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import compare_experiments as comparison
import comparison_inputs
import comparison_report
from embedding_io import atomic_json,read,rows,sha
from evaluation_protocol import PROTOCOL
from evaluate_retrieval import run as evaluate
from evaluation_inputs import jsonl_bytes
from retrieval_metrics import query_metrics
from test_evaluation_support import fixture,fixture_approval


def reseal_results(folder,mutate_rows=None,mutate_summary=None,mutate_manifest=None):
    folder=Path(folder)
    if mutate_rows:
        records=list(rows(folder/"per_query.jsonl"));mutate_rows(records)
        (folder/"per_query.jsonl").write_bytes(jsonl_bytes(records))
    if mutate_summary:
        summary=read(folder/"summary.json");mutate_summary(summary);atomic_json(folder/"summary.json",summary)
    manifest=read(folder/"run_manifest.json")
    manifest["files_sha256"]={name:sha(folder/name) for name in manifest["files_sha256"]}
    if mutate_manifest:mutate_manifest(manifest)
    atomic_json(folder/"run_manifest.json",manifest)


class LocalComparisonIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="comparison-fixture-")
        self.addCleanup(self.temporary.cleanup)
        self.temp=Path(self.temporary.name);self.root=self.temp/"repository"
        with redirect_stdout(io.StringIO()):fixture(self.root)
        evaluate(self.root,"dev")
        self.freeze=fixture_approval(self.root)
        evaluate(self.root,"test")
        self.dev=self.root/"reports/retrieval_evaluation/dev"
        self.test=self.root/"reports/retrieval_evaluation/test"
        self.output=self.temp/"comparison"

    def test_full_local_pipeline_without_packages_or_member_submissions(self):
        before={p:sha(p) for directory in (self.root/"data",self.root/"configs",self.root/"reports/retrieval_evaluation")
                for p in directory.rglob("*") if p.is_file()}
        with patch("package_all_experiments.run",side_effect=AssertionError("Packaging was required")), \
             patch.object(comparison_inputs,"query_metrics",wraps=query_metrics) as shared:
            result=comparison.run(self.root,output_dir=self.output)
        self.assertEqual(result["primary_records"],dict(dev=10,test=10))
        self.assertEqual(result["variant_records"],dict(dev=10,test=10))
        self.assertEqual(shared.call_count,40)
        self.assertFalse(result["research_eligible"])
        self.assertFalse((self.root/"artifacts/experiments").exists())
        self.assertEqual(before,{p:sha(p) for p in before})
        for relative in ("comparison_manifest.json","validation_summary.json","executive_summary.md","final_report.md",
                         "dev/analysis.json","test/analysis.json","figures/test_overall.svg","figures/test_paired_ci.png",
                         "resources/resource_analysis.csv","publication/test_metrics.tex"):
            self.assertTrue((self.output/relative).is_file(),relative)
        summary=read(self.output/"validation_summary.json")
        self.assertFalse(summary["member_submission_required"])
        self.assertFalse(summary["experiment_package_required"])
        text=(self.output/"final_report.md").read_text(encoding="utf8")
        self.assertIn("KẾT QUẢ FIXTURE",text)
        self.assertIn("CH01",text)
        analysis=read(self.output/"test/analysis.json")
        self.assertEqual(len(analysis["overall"]),10)
        self.assertEqual(len(analysis["baseline_comparisons"]),40)
        self.assertTrue(all(p["baseline"]=="CH01" for p in analysis["baseline_comparisons"]))
        self.assertEqual(len(analysis["per_query_comparisons"]),16)

    def test_readiness_dry_run_writes_nothing(self):
        before={p:sha(p) for p in self.root.rglob("*") if p.is_file()}
        result=comparison.run(self.root,output_dir=self.output,dry=True)
        self.assertEqual(result["status"],"ready")
        self.assertEqual(before,{p:sha(p) for p in self.root.rglob("*") if p.is_file()})
        self.assertFalse(self.output.exists())

    def test_test_freeze_gate_before_opening_result_rows(self):
        self.freeze.unlink()
        with patch.object(comparison,"validate_results",side_effect=AssertionError) as reader:
            with self.assertRaises(FileNotFoundError):comparison.run(self.root,output_dir=self.output)
            reader.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_draft_freeze_rejected_for_comparison(self):
        with self.assertRaisesRegex(ValueError,"approved manually"):
            comparison.run(self.root,freeze_path=self.freeze.with_name("freeze_manifest.draft.json"),output_dir=self.output)

    def test_analysis_plan_change_invalidates_freeze_before_test(self):
        with patch.dict(PROTOCOL,analysis_plan=dict(PROTOCOL["analysis_plan"],tie_epsilon=.01)):
            with self.assertRaisesRegex(ValueError,"changed since freeze"):
                comparison.run(self.root,output_dir=self.output)

    def test_dev_preview_requires_no_approval_and_keeps_split_separate(self):
        self.freeze.unlink()
        result=comparison.run(self.root,split="dev",output_dir=self.output)
        self.assertEqual(result["primary_records"],dict(dev=10))
        self.assertTrue((self.output/"dev/analysis.json").is_file())
        self.assertFalse((self.output/"test").exists())

    def test_missing_embedding_returns_pending_without_fake_artifacts(self):
        (self.root/"data/embeddings/embeddings_manifest.json").unlink()
        result=comparison.run(self.root,output_dir=self.output,dry=True)
        self.assertEqual(result["status"],"full_comparison_pending")
        self.assertFalse(self.output.exists())

    def test_missing_experiment_rejected(self):
        reseal_results(self.test,mutate_manifest=lambda m:m["binding"]["experiment_ids"].pop())
        with self.assertRaisesRegex(ValueError,"Missing experiment"):
            comparison.run(self.root,output_dir=self.output)

    def test_missing_question_rejected(self):
        reseal_results(self.test,mutate_rows=lambda records:records.pop())
        with self.assertRaisesRegex(ValueError,"Missing experiment/query"):
            comparison.run(self.root,output_dir=self.output)

    def test_duplicate_question_rejected(self):
        reseal_results(self.test,mutate_rows=lambda records:records.append(records[0]))
        with self.assertRaisesRegex(ValueError,"duplicate Question"):
            comparison.run(self.root,output_dir=self.output)

    def test_unknown_question_rejected(self):
        reseal_results(self.test,mutate_rows=lambda records:records[0].update(query_id="unseen"))
        with self.assertRaisesRegex(ValueError,"Unexpected"):
            comparison.run(self.root,output_dir=self.output)

    def test_wrong_question_variant_relationship_rejected(self):
        def change(records):
            variant=next(r for r in records if r["query_family"]=="variants")
            variant["question_id"]="wrong"
        reseal_results(self.test,mutate_rows=change)
        with self.assertRaisesRegex(ValueError,"metadata differs"):
            comparison.run(self.root,output_dir=self.output)

    def test_cross_split_record_rejected(self):
        reseal_results(self.test,mutate_rows=lambda records:records[0].update(split="dev"))
        with self.assertRaisesRegex(ValueError,"Cross-split"):
            comparison.run(self.root,output_dir=self.output)

    def test_dev_test_directories_cannot_be_swapped(self):
        with self.assertRaisesRegex(ValueError,"Dev/Test split"):
            comparison.run(self.root,dev_results=self.test,test_results=self.dev,output_dir=self.output)

    def test_wrong_config_rejected_even_if_reported_means_look_valid(self):
        reseal_results(self.test,mutate_manifest=lambda m:m["binding"].update(bundle_sha256="0"*64))
        with self.assertRaisesRegex(ValueError,"configuration"):
            comparison.run(self.root,output_dir=self.output)

    def test_other_freeze_rejected(self):
        reseal_results(self.test,mutate_manifest=lambda m:m["binding"].update(freeze_sha256="0"*64))
        with self.assertRaisesRegex(ValueError,"freeze differs"):
            comparison.run(self.root,output_dir=self.output)

    def test_raw_metrics_recomputed_not_trusted(self):
        def change(records):
            records[0]["metrics"]["hit_at_5"]=1-records[0]["metrics"]["hit_at_5"]
        reseal_results(self.test,mutate_rows=change)
        with self.assertRaisesRegex(ValueError,"shared metric recomputation"):
            comparison.run(self.root,output_dir=self.output)

    def test_summary_means_recomputed_not_trusted(self):
        def change(summary):
            summary["results"][0]["metrics"]["hit_at_5"]+=.1
        reseal_results(self.test,mutate_summary=change)
        with self.assertRaisesRegex(ValueError,"summary differs"):
            comparison.run(self.root,output_dir=self.output)

    def test_unknown_chunk_row_mapping_rejected(self):
        def change(records):records[0]["ranking"][0]["chunk_id"]="unknown"
        reseal_results(self.test,mutate_rows=change)
        with self.assertRaisesRegex(ValueError,"Chunk ID/row"):
            comparison.run(self.root,output_dir=self.output)

    def test_incomplete_ranking_rejected(self):
        def change(records):records[0]["ranking"].pop()
        reseal_results(self.test,mutate_rows=change)
        with self.assertRaisesRegex(ValueError,"Incomplete top-10"):
            comparison.run(self.root,output_dir=self.output)

    def test_nonfinite_ranking_scores_rejected(self):
        def change(records):records[0]["ranking"][0]["score"]=float("nan")
        reseal_results(self.test,mutate_rows=change)
        with self.assertRaisesRegex(ValueError,"Non-finite"):
            comparison.run(self.root,output_dir=self.output)

    def test_rank_tie_policy_checked(self):
        def change(records):
            records[0]["ranking"][0]["score"]=-1.
        reseal_results(self.test,mutate_rows=change)
        with self.assertRaisesRegex(ValueError,"tie order"):
            comparison.run(self.root,output_dir=self.output)

    def test_checksum_corruption_rejected(self):
        with (self.test/"per_query.jsonl").open("ab") as f:f.write(b" \n")
        with self.assertRaisesRegex(ValueError,"Checksum"):
            comparison.run(self.root,output_dir=self.output)

    def test_cpu_thread_configuration_checked(self):
        reseal_results(self.test,mutate_manifest=lambda m:m["runtime"].update(threads=8))
        with self.assertRaisesRegex(ValueError,"CPU runtime"):
            comparison.run(self.root,output_dir=self.output)

    def test_cannot_overwrite_original_evaluation_or_inputs(self):
        for output in (self.test,self.root/"data",self.root/"reports/retrieval_evaluation"):
            with self.subTest(output=output),self.assertRaisesRegex(ValueError,"overlaps protected"):
                comparison.run(self.root,output_dir=output)

    def test_existing_report_reuse_and_corruption_detection(self):
        comparison.run(self.root,output_dir=self.output)
        self.assertEqual(comparison.run(self.root,output_dir=self.output)["status"],"reused")
        (self.output/"final_report.md").write_text("tampered")
        with self.assertRaisesRegex(ValueError,"Checksum"):
            comparison.run(self.root,output_dir=self.output)

    def test_source_changed_during_report_prevents_publication(self):
        original=comparison.build_report
        def change(*args):
            result=original(*args)
            with (self.dev/"per_query.jsonl").open("ab") as f:f.write(b"\n")
            return result
        with patch.object(comparison,"build_report",side_effect=change):
            with self.assertRaisesRegex(ValueError,"Results changed during"):
                comparison.run(self.root,output_dir=self.output)
        self.assertFalse(self.output.exists())

    def test_cli_reads_local_results_without_member_parameters(self):
        script=Path(__file__).resolve().parent/"compare_experiments.py"
        process=subprocess.run([sys.executable,str(script),"--root",str(self.root),"--dry-run"],
                               capture_output=True,text=True,encoding="utf8")
        self.assertEqual(process.returncode,0,process.stderr)
        self.assertIn('"status": "ready"',process.stdout)


if __name__=="__main__":
    unittest.main()
