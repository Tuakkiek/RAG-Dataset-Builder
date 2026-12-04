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

import numpy as np

import evaluate_retrieval
import evaluation_inputs
import evaluation_protocol
import package_all_experiments
import prepare_evaluation_freeze
import retrieval_evaluation
from embedding_io import atomic_json,fingerprint,read,rows,sha
from evaluation_inputs import discover_local,load_labels,minimal_label
from retrieval_evaluation import load_cpu_index,rank_query
from test_evaluation_support import fixture,fixture_approval,reseal_mapping,reseal_query

SCRIPTS=Path(__file__).resolve().parent


class RankingTests(unittest.TestCase):
    def test_global_tie_break_including_rank_ten(self):
        import faiss
        index=faiss.IndexFlatIP(2)
        index.add(np.asarray([[1.,0.]]*20,dtype=np.float32))
        ranking=rank_query(index,np.array([1.,0.],dtype=np.float32),[f"C{i}" for i in range(20)])
        self.assertEqual([r["row_index"] for r in ranking],list(range(10)))
        self.assertEqual([r["score"] for r in ranking],[1.]*10)

    def test_native_scores_and_order_match_numpy(self):
        import faiss
        vectors=np.random.default_rng(101).normal(size=(31,8)).astype(np.float32)
        vectors/=np.linalg.norm(vectors,axis=1,keepdims=True)
        query=vectors[11]
        index=faiss.IndexFlatIP(8);index.add(vectors)
        ranking=rank_query(index,query,[str(i) for i in range(len(vectors))])
        scores=vectors@query
        expected=np.lexsort((np.arange(len(vectors)),-scores))[:10]
        self.assertEqual([r["row_index"] for r in ranking],expected.tolist())
        np.testing.assert_allclose([r["score"] for r in ranking],scores[expected],atol=1e-6)

    def test_index_smaller_than_ten_has_no_negative_padding(self):
        import faiss
        index=faiss.IndexFlatIP(2);index.add(np.array([[1.,0.],[0.,1.]],dtype=np.float32))
        self.assertEqual([r["chunk_id"] for r in rank_query(index,np.array([1.,0.]),["a","b"])],["a","b"])

    def test_query_must_be_normalized(self):
        import faiss
        index=faiss.IndexFlatIP(2);index.add(np.array([[1.,0.]],dtype=np.float32))
        with self.assertRaisesRegex(ValueError,"norm"):
            rank_query(index,np.array([2.,0.]),["a"])


class RetrievalIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="task05-fixture-")
        self.addCleanup(self.temporary.cleanup)
        self.temp=Path(self.temporary.name)
        with redirect_stdout(io.StringIO()):
            self.root=fixture(self.temp/"repository")
        self.output=self.temp/"results"

    def test_dev_full_native_pipeline_without_freeze(self):
        before={p:sha(p) for p in (self.root/"data").rglob("*") if p.is_file()}
        result=evaluate_retrieval.run(self.root,"dev",output_dir=self.output)
        self.assertEqual(result["query_count"],20)
        summary=read(self.output/"summary.json")
        self.assertFalse(summary["research_eligible"])
        self.assertEqual(len(summary["results"]),10)
        self.assertEqual({r["query_family"] for r in summary["results"]},{"primary","variants"})
        self.assertEqual(before,{p:sha(p) for p in before})
        self.assertEqual(read(self.output/"run_manifest.json")["runtime"]["device"],"cpu")

    def test_test_gate_before_search(self):
        with patch.object(retrieval_evaluation,"rank_query",side_effect=AssertionError("Test search executed")) as search:
            with self.assertRaises(FileNotFoundError):
                evaluate_retrieval.run(self.root,"test",output_dir=self.output)
            search.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_engine_api_also_requires_test_freeze(self):
        bundle=discover_local(self.root)
        with self.assertRaises(FileNotFoundError):
            retrieval_evaluation.evaluate_bundle(self.root,bundle,bundle["methods"],"test")

    def test_draft_cannot_run_test_or_package(self):
        prepare_evaluation_freeze.run(self.root)
        draft=self.root/"artifacts/evaluation_freeze/freeze_manifest.draft.json"
        for operation in (lambda:evaluate_retrieval.run(self.root,"test",freeze_path=draft,output_dir=self.output),
                          lambda:package_all_experiments.run(self.root,freeze_path=draft)):
            with self.assertRaisesRegex(ValueError,"approved manually"):
                operation()
        self.assertFalse((self.root/"artifacts/experiments").exists())

    def test_approved_test_and_all_and_resume(self):
        fixture_approval(self.root)
        result=evaluate_retrieval.run(self.root,"all",output_dir=self.output)
        self.assertEqual(result["query_count"],40)
        first=(self.output/"per_query.jsonl").read_bytes()
        self.assertEqual(evaluate_retrieval.run(self.root,"all",output_dir=self.output)["status"],"reused")
        self.assertEqual(first,(self.output/"per_query.jsonl").read_bytes())

    def test_methods_accept_id_or_name(self):
        result=evaluate_retrieval.run(self.root,"dev",methods=["CH01","fixed_256"],output_dir=self.output)
        self.assertEqual(result["query_count"],8)
        with self.assertRaisesRegex(ValueError,"Unknown"):
            evaluate_retrieval.run(self.root,"dev",methods=["CH06"],output_dir=self.temp/"bad")

    def test_freeze_draft_never_approves_and_is_stable(self):
        result=prepare_evaluation_freeze.run(self.root)
        draft=read(result["output"])
        self.assertEqual(draft["status"],"awaiting_human_approval")
        self.assertIsNone(draft["approval"])
        self.assertFalse((Path(result["output"]).parent/"freeze_manifest.approved.json").exists())
        self.assertEqual(result,prepare_evaluation_freeze.run(self.root))
        with self.assertRaisesRegex(ValueError,"Draft filename"):
            prepare_evaluation_freeze.run(self.root,self.temp/"approved.json")

    def test_do_not_replace_existing_approved_freeze(self):
        fixture_approval(self.root)
        with self.assertRaisesRegex(ValueError,"approved freeze exists"):
            prepare_evaluation_freeze.run(self.root)

    def test_missing_query_artifact_blocks_everything_before_output(self):
        (self.root/"data/embeddings/queries/test/embeddings.npy").unlink()
        for op in (lambda:evaluate_retrieval.run(self.root,"dev",output_dir=self.output),
                   lambda:prepare_evaluation_freeze.run(self.root),
                   lambda:package_all_experiments.run(self.root)):
            with self.assertRaises(FileNotFoundError): op()
        self.assertFalse(self.output.exists())
        self.assertFalse((self.root/"artifacts/evaluation_freeze").exists())
        self.assertFalse((self.root/"artifacts/experiments").exists())

    def test_query_checksum_corruption_rejected(self):
        path=self.root/"data/embeddings/queries/dev/embeddings.npy"
        with path.open("ab") as f:f.write(b"corrupt")
        with self.assertRaisesRegex(ValueError,"Checksum"):
            discover_local(self.root)

    def test_query_non_normalized_despite_valid_checksum_rejected(self):
        def change(folder,manifest):
            vectors=np.load(folder/"embeddings.npy");vectors[0]*=2
            np.save(folder/"embeddings.npy",vectors,allow_pickle=False)
        reseal_query(self.root,"dev",change)
        with self.assertRaisesRegex(ValueError,"norm"):
            discover_local(self.root)

    def test_query_nan_despite_valid_checksum_rejected(self):
        def change(folder,manifest):
            vectors=np.load(folder/"embeddings.npy");vectors[0,0]=np.nan
            np.save(folder/"embeddings.npy",vectors,allow_pickle=False)
        reseal_query(self.root,"test",change)
        with self.assertRaisesRegex(ValueError,"NaN"):
            discover_local(self.root)

    def test_query_projection_must_be_exact_gold_text(self):
        reseal_query(self.root,"test",lambda folder,manifest:manifest.update(input_sha256="0"*64))
        with self.assertRaisesRegex(ValueError,"input_sha256"):
            discover_local(self.root)

    def test_query_encoder_revision_must_match_documents(self):
        def change(folder,manifest):
            manifest["embedding_config"]=dict(manifest["embedding_config"],model_revision="b"*40)
            manifest["config_fingerprint"]=fingerprint(manifest["embedding_config"])
        reseal_query(self.root,"dev",change)
        with self.assertRaisesRegex(ValueError,"configuration"):
            discover_local(self.root)

    def test_query_id_order_despite_valid_digest_rejected(self):
        from embedding_io import id_digest
        from evaluation_inputs import jsonl_bytes
        def change(folder,manifest):
            records=list(rows(folder/"question_ids.jsonl"))[::-1]
            for i,row in enumerate(records):row["row_index"]=i
            (folder/"question_ids.jsonl").write_bytes(jsonl_bytes(records))
            manifest["row_ids_sha256"]=id_digest(records,"question_id")
        reseal_query(self.root,"dev",change)
        with self.assertRaisesRegex(ValueError,"ID order/metadata"):
            discover_local(self.root)

    def test_unknown_relevant_chunk_with_valid_hashes_rejected(self):
        reseal_mapping(self.root,lambda records:records[0]["relevant_chunk_ids"].append("unknown"))
        with self.assertRaisesRegex(ValueError,"unknown relevant"):
            discover_local(self.root)

    def test_evidence_cannot_escape_source_coordinates(self):
        def change(records):
            records[0]["evidence_mappings"][0]["matched_chunks"][0]["covered_spans"][0]["char_end"]=99
        reseal_mapping(self.root,change)
        with self.assertRaisesRegex(ValueError,"escape"):
            discover_local(self.root)

    def test_method_cannot_shift_shared_source_coordinates(self):
        def change(records):
            records[0]["evidence_mappings"][0]["source_spans"][0]["char_end"]=9
            records[0]["evidence_mappings"][0]["matched_chunks"][1]["covered_spans"][0]["char_end"]=9
        reseal_mapping(self.root,change)
        with self.assertRaisesRegex(ValueError,"shared evidence coordinates"):
            discover_local(self.root)

    def test_index_checksum_checked_before_native_reader(self):
        bundle=discover_local(self.root);method=bundle["methods"][0]
        with (self.root/method["index_path"]/"index.faiss").open("ab") as f:f.write(b"corrupt")
        with patch.object(retrieval_evaluation,"read_index",side_effect=AssertionError) as reader:
            with self.assertRaisesRegex(ValueError,"Checksum"):
                load_cpu_index(self.root,method,bundle["embedding_config"])
            reader.assert_not_called()

    def test_mapping_checksum_corruption_rejected(self):
        catalog=read(self.root/"data/evaluation/mappings/mappings_manifest.json")
        path=self.root/catalog["mappings"][0]["paths"]["dev_mapping"]
        with path.open("ab") as f:f.write(b" \n")
        with self.assertRaisesRegex(ValueError,"Checksum"):
            discover_local(self.root)

    def test_adapter_path_comes_from_manifest(self):
        bundle=discover_local(self.root)
        self.assertIn("fixed_512_adapter",bundle["methods"][0]["labels"]["dev"]["source_path"])

    def test_variant_inherits_primary_labels(self):
        bundle=discover_local(self.root)
        for method in bundle["methods"]:
            primaries={r["question_id"]:r for r in load_labels(self.root,method["labels"]["test"])}
            for variant in load_labels(self.root,method["labels"]["test_variants"]):
                original=primaries[variant["question_id"]]
                self.assertEqual(variant["evidence_mappings"],original["evidence_mappings"])
                self.assertEqual(variant["relevant_chunk_ids"],original["relevant_chunk_ids"])

    def test_no_package_before_freeze(self):
        with self.assertRaises(FileNotFoundError):
            package_all_experiments.run(self.root)
        self.assertFalse((self.root/"artifacts/experiments").exists())

    def test_five_self_contained_packages_with_standalone_cpu_cli(self):
        freeze=fixture_approval(self.root)
        output=self.temp/"packages"
        result=package_all_experiments.run(self.root,output,freeze)
        self.assertEqual(result["packages_created"],5)
        catalog=read(output/"experiments_manifest.json")
        self.assertEqual([p["member"] for p in catalog["packages"]],[f"member_{i:02d}" for i in range(1,6)])
        local=self.temp/"central"
        evaluate_retrieval.run(self.root,"all",output_dir=local)
        local_rows=list(rows(local/"per_query.jsonl"))
        # Original data becomes unavailable. Packages must carry all evaluation dependencies.
        self.root.rename(self.temp/"source_unavailable")
        for entry in catalog["packages"]:
            folder=output/entry["directory"]
            self.assertFalse((folder/"data/evaluation").exists())
            self.assertFalse((folder/"data/embeddings"/entry["name"]).exists())
            package_labels="\n".join(p.read_text(encoding="utf8") for p in (folder/"labels").rglob("*.jsonl"))
            self.assertNotIn("Fixture-only answer",package_labels)
            self.assertNotIn('"answer"',package_labels)
            self.assertEqual(len(list((folder/"data/indexes").glob("*/index.faiss"))),1)
            member_results=self.temp/entry["member"]
            command=[sys.executable,str(folder/"scripts/evaluate_retrieval.py"),"--package",str(folder),
                     "--split","all","--output-dir",str(member_results)]
            process=subprocess.run(command,capture_output=True,text=True,encoding="utf8",cwd=self.temp)
            self.assertEqual(process.returncode,0,process.stderr)
            actual=list(rows(member_results/"per_query.jsonl"))
            expected=[r for r in local_rows if r["experiment_id"]==entry["experiment_id"]]
            self.assertEqual(actual,expected)

    def test_package_reuse_checks_zip_and_directory(self):
        fixture_approval(self.root)
        output=self.temp/"packages"
        package_all_experiments.run(self.root,output)
        self.assertEqual(package_all_experiments.run(self.root,output)["status"],"reused")
        catalog=read(output/"experiments_manifest.json")
        with (output/catalog["packages"][0]["zip_path"]).open("ab") as f:f.write(b"tamper")
        with self.assertRaisesRegex(ValueError,"Checksum"):
            package_all_experiments.run(self.root,output)

    def test_zip_member_package_cli(self):
        fixture_approval(self.root)
        output=self.temp/"packages";package_all_experiments.run(self.root,output)
        entry=read(output/"experiments_manifest.json")["packages"][4]
        folder=output/entry["directory"]
        result=subprocess.run([sys.executable,str(folder/"scripts/evaluate_retrieval.py"),
                  "--package",str(output/entry["zip_path"]),"--split","test","--output-dir",str(self.output)],
                  capture_output=True,text=True,encoding="utf8",cwd=self.temp)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual({r["experiment_id"] for r in read(self.output/"summary.json")["results"]},{"CH05"})

    def test_packaged_scope_and_checksums(self):
        fixture_approval(self.root)
        output=self.temp/"packages";package_all_experiments.run(self.root,output)
        entry=read(output/"experiments_manifest.json")["packages"][0]
        folder=output/entry["directory"]
        with self.assertRaisesRegex(ValueError,"outside"):
            evaluate_retrieval.run(folder,"dev",methods=["CH02"],packaged=True,output_dir=self.output)
        with (folder/"scripts/retrieval_metrics.py").open("a") as f:f.write("\n# tampered")
        with self.assertRaisesRegex(ValueError,"Checksum"):
            evaluate_retrieval.run(folder,"all",packaged=True,output_dir=self.output)

    def test_freeze_binds_all_inputs(self):
        fixture_approval(self.root)
        path=self.root/"data/evaluation/releases/gold_eval_v1.0/release_manifest.json"
        release=read(path);release["additional_review"]="fixture change";atomic_json(path,release)
        with self.assertRaisesRegex(ValueError,"inputs changed since freeze"):
            evaluate_retrieval.run(self.root,"test",output_dir=self.output)

    def test_refuse_results_inside_protected_data(self):
        with self.assertRaisesRegex(ValueError,"protected"):
            evaluate_retrieval.run(self.root,"dev",output_dir=self.root/"data/results")

    def test_result_corruption_cannot_be_reused(self):
        evaluate_retrieval.run(self.root,"dev",output_dir=self.output)
        (self.output/"summary.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"Checksum"):
            evaluate_retrieval.run(self.root,"dev",output_dir=self.output)

    def test_dry_runs_are_read_only(self):
        before={p:sha(p) for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(evaluate_retrieval.run(self.root,dry=True)["status"],"ready")
        self.assertEqual(prepare_evaluation_freeze.run(self.root,dry=True)["status"],"ready_for_manual_review")
        self.assertEqual(package_all_experiments.run(self.root,dry=True)["status"],"experiment_packaging_pending")
        self.assertEqual(before,{p:sha(p) for p in self.root.rglob("*") if p.is_file()})

    def test_missing_full_embedding_dry_runs_never_use_legacy(self):
        (self.root/"data/embeddings/embeddings_manifest.json").unlink()
        before={p:sha(p) for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(evaluate_retrieval.run(self.root,dry=True)["status"],"full_evaluation_pending")
        self.assertEqual(prepare_evaluation_freeze.run(self.root,dry=True)["status"],"full_evaluation_pending")
        self.assertEqual(package_all_experiments.run(self.root,dry=True)["status"],"experiment_packaging_pending")
        self.assertEqual(before,{p:sha(p) for p in self.root.rglob("*") if p.is_file()})

    def test_cpu_notebook_cells_run_top_to_bottom_on_approved_package(self):
        import os
        fixture_approval(self.root)
        output=self.temp/"packages";package_all_experiments.run(self.root,output)
        entry=read(output/"experiments_manifest.json")["packages"][0]
        folder=output/entry["directory"]
        notebook=read(folder/"notebooks/evaluate_retrieval.ipynb")
        cells=["".join(c["source"]) for c in notebook["cells"] if c["cell_type"]=="code"]
        scope={}
        with patch.dict(os.environ,{},clear=False),redirect_stdout(io.StringIO()):
            # Preserve Path types while redirecting Kaggle's two mount points to a fixture.
            config=cells[0].replace('"/kaggle/input"',repr(str(folder))).replace('"/kaggle/working"',repr(str(self.temp/"working")))
            exec(config,scope)
            exec(cells[1],scope)
            with patch("subprocess.run") as installation:
                exec(cells[2],scope)
                self.assertEqual(installation.call_count,2)
                install_command=installation.call_args.args[0]
                self.assertIn("requirements-evaluation.txt"," ".join(install_command))
            scope["EVAL_PYTHON"]=sys.executable
            exec(cells[3],scope)
            exec(cells[4],scope)
        self.assertTrue(Path(scope["RESULT_ARCHIVE"]).is_file())
        self.assertEqual(len(read(scope["RESULTS"]/"summary.json")["results"]),4)


if __name__=="__main__":
    unittest.main()
