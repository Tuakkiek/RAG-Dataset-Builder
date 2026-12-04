from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from embedding_io import atomic_json,read,rows,sha
from evaluation_inputs import jsonl_bytes
import gold_v2_audit
from gold_v2_audit import load_gold,page_indices,normalize_ids
from gold_v2_common import VERSION,approved_release,checked_output,paths
import gold_v2_inputs
from test_gold_v2_support import fixture,approve_gold,ready,approve_freeze,query_run


class GoldV2SchemaTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="gold-v2-fixture-")
        self.addCleanup(self.temporary.cleanup)
        with redirect_stdout(io.StringIO()):self.root=fixture(Path(self.temporary.name))
        self.release=paths(self.root)["release"]

    def change(self,name,mutate):
        path=self.release/(name+".jsonl");records=list(rows(path));mutate(records);path.write_bytes(jsonl_bytes(records))

    def test_full_schema_and_unapproved_review_packet(self):
        result=gold_v2_audit.run(self.root)
        self.assertEqual(result["technical_error_count"],0)
        self.assertEqual(result["verified_evidence"],4)
        self.assertEqual(result["questions_requiring_human_review"],4)
        self.assertEqual(result["priority_questions"],3)
        self.assertFalse(result["gold_approved"])
        self.assertFalse((self.release/"release_manifest.json").exists())
        reviews=list(rows(paths(self.root)["audit"]/"review_150_questions.jsonl"))
        self.assertEqual(len(reviews),4)
        self.assertTrue(all(r["annotation_status"]=="needs_independent_review" for r in reviews))
        self.assertEqual(result["candidates_added_to_gold"],0)

    def test_primary_and_variant_id_normalization_is_lossless(self):
        data=load_gold(self.root);q=data["original"][0]
        primary,variant=data["queries"][:2]
        self.assertEqual(normalize_ids(q,primary),dict(question_id=q["id"]))
        self.assertEqual(normalize_ids(q,variant),dict(variant_id=q["id"]+"-V1",original_question_id=q["id"]))

    def test_one_based_pages_and_broad_child_range(self):
        self.assertEqual(page_indices(dict(pages=[2],page_start=1,page_end=3)),[1])
        for pages in ([0],[True],[2,1],[1,1]):
            with self.subTest(pages=pages),self.assertRaises(ValueError):
                page_indices(dict(pages=pages,page_start=1,page_end=3))

    def test_duplicate_query_id_rejected(self):
        self.change("queries",lambda records:records[1].update(query_id=records[0]["query_id"]))
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            load_gold(self.root)

    def test_quote_spanning_an_undeclared_page_is_blocked(self):
        document=dict(doc_id="D",text="left\n\nright",blocks=[
            dict(page_idx=0,source_index=0,type="text",char_start=0,char_end=4),
            dict(page_idx=1,source_index=0,type="text",char_start=6,char_end=11)])
        child=dict(doc_id="D",text=document["text"],page_start=0,page_end=1,source_blocks=[
            dict(page_idx=0,source_index=0),dict(page_idx=1,source_index=0)])
        evidence=dict(doc_id="D",quote=document["text"],pages=[1],page_start=1,page_end=2)
        result=gold_v2_audit.localize(document,child,evidence)
        self.assertEqual(result["status"],"needs_manual_review")
        self.assertEqual(result["page_conflicts"][0]["observed_pdf_pages"],[1,2])
        self.assertEqual(result["source_spans"],[])

    def test_multiple_evidence_records_are_not_flattened_to_one_quote(self):
        path=self.release/"gold_evaluation_v2.jsonl";records=list(rows(path))
        second=records[3]["evidence"][0]
        records[2]["evidence"].append(second)
        records[2]["relevant_chunk_ids"].append(second["chunk_id"])
        path.write_bytes(jsonl_bytes(records))
        label_path=self.release/"gold_mapping.jsonl";labels=list(rows(label_path))
        labels[2]["relevant_chunk_ids"]=records[2]["relevant_chunk_ids"];label_path.write_bytes(jsonl_bytes(labels))
        data=gold_v2_audit.audit(self.root)
        self.assertEqual(len(data["locations"]),5)
        self.assertEqual(sum(r["question_id"]==records[2]["id"] for r in data["locations"]),2)

    def test_query_text_mismatch_reported_for_all_questions(self):
        self.change("queries",lambda records:records[0].update(query="wrong query"))
        result=gold_v2_audit.run(self.root)
        self.assertEqual(result["questions_requiring_human_review"],4)
        self.assertGreater(result["technical_error_count"],0)

    def test_variant_cross_split_is_detected(self):
        self.change("queries",lambda records:records[1].update(split="test"))
        data=load_gold(self.root)
        self.assertTrue(any("split" in r["detail"] for r in data["issues"]))

    def test_evidence_is_a_list_and_has_canonical_source_spans(self):
        data=gold_v2_audit.audit(self.root)
        self.assertEqual(len(data["locations"]),4)
        for location in data["locations"]:
            self.assertEqual(location["page_indices"],[0])
            self.assertEqual(location["declared_pdf_pages"],[1])
            self.assertEqual(location["status"],"verified")
            self.assertTrue(location["source_spans"])

    def test_parent_source_identity_mismatch_blocks_publication(self):
        def change(records):records[0]["evidence"][0]["parent_id"]="wrong"
        self.change("gold_evaluation_v2",change)
        # Keep the review subset consistent so the audit reaches source validation.
        self.change("review_queue",change)
        result=gold_v2_audit.run(self.root)
        self.assertTrue(any(p["code"]=="source_evidence_alignment" for p in result["technical_errors"]))

    def test_gold_cannot_be_released_from_unapproved_templates(self):
        from release_gold_v2 import run
        gold_v2_audit.run(self.root)
        folder=paths(self.root)["audit"]
        with self.assertRaises(ValueError):
            run(self.root,folder/"human_approval.template.json",folder/"human_reviews.template.jsonl")
        self.assertFalse((self.release/"release_manifest.json").exists())

    def test_release_requires_every_question_reviewed(self):
        from release_gold_v2 import review_decisions
        data=gold_v2_audit.audit(self.root)
        with self.assertRaises(ValueError):
            review_decisions(data,[],dict(schema_version="gold_v2_approval_v1",status="approved",
                approved_by="fixture reviewer",approved_at_utc="2026-01-01T00:00:00Z",
                source_fingerprint=data["source_fingerprint"]))

    def test_candidate_is_not_automatically_added(self):
        approve_gold(self.root)
        from map_gold_v2 import run
        result=run(self.root)
        rows_out=list(rows(paths(self.root)["mappings"]/"adaptive_child/dev_mapping.jsonl"))
        raw=list(rows(self.release/"gold_evaluation_v2.jsonl"))[0]
        self.assertFalse(set(raw["candidate_equivalent_chunk_ids"])&set(rows_out[0]["relevant_chunk_ids"]))
        self.assertEqual(result["candidates_added_to_gold"],0)

    def test_alternative_evidence_cannot_be_silently_accepted(self):
        from release_gold_v2 import review_decisions
        approval_path,reviews_path=approve_gold(self.root)
        data=gold_v2_audit.audit(self.root);approval=read(approval_path);reviews=list(rows(reviews_path))
        reviews[0]["evidence_policy"]="any_alternative_is_sufficient"
        with self.assertRaisesRegex(ValueError,"Alternative evidence groups"):
            review_decisions(data,reviews,approval)

    def test_required_supplementary_chunk_needs_explicit_quote(self):
        from release_gold_v2 import review_decisions
        approval_path,reviews_path=approve_gold(self.root)
        reviews=list(rows(reviews_path));row=next(r for r in reviews if r["additional_source_label_decisions"])
        row["additional_source_label_decisions"]={k:"required" for k in row["additional_source_label_decisions"]}
        with self.assertRaisesRegex(ValueError,"supplementary chunks"):
            review_decisions(gold_v2_audit.audit(self.root),reviews,read(approval_path))

    def test_approved_release_cannot_outlive_changed_raw_gold(self):
        approve_gold(self.root)
        self.change("queries",lambda records:records[0].update(query="changed"))
        with self.assertRaisesRegex(ValueError,"Raw Gold V2 changed"):
            approved_release(self.root)

    def test_equivalent_candidate_requires_a_new_contract(self):
        from release_gold_v2 import review_decisions
        approval_path,reviews_path=approve_gold(self.root)
        reviews=list(rows(reviews_path));row=next(r for r in reviews if r["candidate_decisions"])
        row["candidate_decisions"]={k:"equivalent" for k in row["candidate_decisions"]}
        with self.assertRaisesRegex(ValueError,"Equivalent alternatives"):
            review_decisions(gold_v2_audit.audit(self.root),reviews,read(approval_path))

    def test_version_namespace_rejects_v1_outputs(self):
        for kind,output in (("dev",self.root/"reports/retrieval_evaluation/dev"),
                            ("queries",self.root/"data/embeddings/queries"),("mappings",self.root/"data/evaluation/mappings"),
                            ("freeze",self.root/"artifacts/evaluation_freeze")):
            with self.subTest(kind=kind),self.assertRaisesRegex(ValueError,"V2 namespace"):
                checked_output(self.root,output,kind)


class GoldV2PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="v2-native-pipeline-")
        self.addCleanup(self.temporary.cleanup)
        with redirect_stdout(io.StringIO()):self.root=fixture(Path(self.temporary.name))

    def test_all_five_mappings_use_their_own_ids_and_full_source_coverage(self):
        approve_gold(self.root)
        from map_gold_v2 import run
        catalog=run(self.root)
        self.assertEqual(len(catalog["mappings"]),5)
        ids=[]
        for method in catalog["mappings"]:
            record=next(rows(paths(self.root)["mappings"]/method["paths"]["dev"]))
            ids.append(record["relevant_chunk_ids"][0])
            self.assertEqual(method["source_coverage"],1)
            self.assertEqual(record["gold_version"],VERSION)
        self.assertEqual(len(set(ids)),5)

    def test_primary_variant_mapping_inheritance(self):
        ready(self.root)
        bundle=gold_v2_inputs.discover(self.root)
        from evaluation_inputs import load_labels
        for method in bundle["methods"]:
            primary={r["question_id"]:r for r in load_labels(self.root,method["labels"]["test"])}
            for variant in load_labels(self.root,method["labels"]["test_variants"]):
                self.assertEqual(variant["evidence_mappings"],primary[variant["question_id"]]["evidence_mappings"])
                self.assertEqual(variant["relevant_chunk_ids"],primary[variant["question_id"]]["relevant_chunk_ids"])

    def test_gold_gate_blocks_evaluation_before_release(self):
        from evaluate_retrieval_v2 import run
        with patch("retrieval_evaluation.rank_query",side_effect=AssertionError) as search:
            with self.assertRaises(FileNotFoundError):run(self.root,"dev")
            search.assert_not_called()

    def test_test_gate_blocks_without_v2_freeze(self):
        ready(self.root)
        from evaluate_retrieval_v2 import run
        with patch("retrieval_evaluation.rank_query",side_effect=AssertionError) as search:
            with self.assertRaises(FileNotFoundError):run(self.root,"test")
            search.assert_not_called()

    def test_v1_freeze_cannot_authorize_v2(self):
        ready(self.root)
        bundle=gold_v2_inputs.discover(self.root)
        with self.assertRaises(ValueError):
            gold_v2_inputs.verify_freeze(self.root/"artifacts/evaluation_freeze/freeze_manifest.approved.json",bundle)

    def test_v2_freeze_is_a_draft_only(self):
        ready(self.root)
        from prepare_evaluation_freeze_v2 import run
        result=run(self.root)
        value=read(result["output"])
        self.assertEqual(value["gold_version"],VERSION)
        self.assertEqual(value["status"],"awaiting_human_approval")
        self.assertIsNone(value["approval"])
        self.assertFalse((paths(self.root)["freeze"]/"freeze_manifest.approved.json").exists())
        self.assertEqual(value["payload"]["protocol"]["analysis_plan"]["bootstrap"]["replicates"],10000)
        self.assertEqual(value["payload"]["bundle"]["v2_analysis_plan"]["subgroup_inference"],
                         "descriptive only; no additional significance claims")

    def test_end_to_end_v2_reuses_all_v1_artifacts_and_shared_metrics(self):
        from evaluate_retrieval import run as evaluate_v1
        from compare_experiments import run as compare_v1
        evaluate_v1(self.root,"dev")
        evaluate_v1(self.root,"test")
        compare_v1(self.root)
        before={p:sha(p) for p in self.root.rglob("*") if p.is_file()}
        ready(self.root)
        from evaluate_retrieval_v2 import run
        from compare_experiments_v2 import run as compare
        from retrieval_metrics import query_metrics
        with patch("retrieval_evaluation.query_metrics",wraps=query_metrics) as metrics:
            result=run(self.root,"dev")
        self.assertEqual(metrics.call_count,20)
        self.assertEqual(result["primary_records"],10)
        self.assertEqual(result["variant_records"],10)
        approve_freeze(self.root)
        self.assertEqual(run(self.root,"test")["primary_records"],10)
        report=compare(self.root)
        self.assertEqual(report["cohorts"]["test"],dict(primary_questions=2,new_questions=1,V1_origin_questions=1))
        self.assertEqual(before,{p:sha(p) for p in before})
        from evaluation_protocol import approved_manifest
        approved_manifest(self.root/"artifacts/evaluation_freeze/freeze_manifest.approved.json")
        manifest=read(paths(self.root)["comparison"]/"comparison_manifest.json")
        self.assertFalse(manifest["research_eligible"])
        self.assertTrue((paths(self.root)["comparison"]/"test/primary_variant_pairs.csv").is_file())
        self.assertIn("not an independent", (paths(self.root)["comparison"]/"final_report.md").read_text(encoding="utf8"))

    def test_document_embedding_or_index_build_is_never_called(self):
        with patch("vector_indexing.build_index",side_effect=AssertionError), \
             patch("embed_all_datasets.run",side_effect=AssertionError):
            ready(self.root)
            gold_v2_inputs.discover(self.root)

    def test_v2_metric_regression_uses_the_same_five_formulas(self):
        from retrieval_metrics import query_metrics
        mapping=dict(relevant_chunk_ids=["a","b"],evidence_mappings=[
            dict(doc_id="D",source_spans=[dict(char_start=0,char_end=10)],matched_chunks=[
                dict(chunk_id="a",covered_spans=[dict(char_start=0,char_end=5)]),
                dict(chunk_id="b",covered_spans=[dict(char_start=5,char_end=10)])])])
        self.assertEqual(query_metrics(["a","b"],mapping),dict(hit_at_5=1.,recall_at_5=1.,mrr_at_10=1.,
                         ndcg_at_10=1.,evidence_coverage_at_5=1.))

    def test_v1_query_catalog_cannot_be_substituted(self):
        ready(self.root)
        path=paths(self.root)["queries"]/"queries_manifest.json";value=read(path);value["version"]="gold_eval_v1.0"
        atomic_json(path,value)
        with self.assertRaisesRegex(ValueError,"V2 Query Embedding catalog"):
            gold_v2_inputs.discover(self.root)

    def test_mapping_canonical_span_corruption_is_rejected(self):
        ready(self.root)
        path=paths(self.root)["mappings"]/"mappings_manifest.json";manifest=read(path)
        relative=manifest["mappings"][0]["paths"]["dev"];target=paths(self.root)["mappings"]/relative
        records=list(rows(target));records[0]["evidence_mappings"][0]["source_spans"][0]["char_end"]-=1
        target.write_bytes(jsonl_bytes(records));manifest["files_sha256"][relative]=sha(target);atomic_json(path,manifest)
        with self.assertRaises(ValueError):gold_v2_inputs.discover(self.root)

    def test_v2_dry_runs_create_no_results_or_freeze(self):
        from evaluate_retrieval_v2 import run
        from prepare_evaluation_freeze_v2 import run as freeze
        from compare_experiments_v2 import run as compare
        self.assertEqual(run(self.root,dry=True)["status"],"gold_v2_evaluation_pending")
        self.assertEqual(freeze(self.root,dry=True)["status"],"gold_v2_evaluation_pending")
        self.assertEqual(compare(self.root,dry=True)["status"],"gold_v2_comparison_pending")
        self.assertFalse(paths(self.root)["dev"].exists())
        self.assertFalse(paths(self.root)["freeze"].exists())
        self.assertFalse(paths(self.root)["comparison"].exists())


if __name__=="__main__":
    unittest.main()
