from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from embedding_io import atomic_json,read,sha
from gold_v2_common import paths
from prepare_query_embeddings_v2 import prepare,import_run
from test_gold_v2_support import fixture,approve_gold,query_run
import embed_queries_v2


class QueryOnlyV2Tests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="query-v2-fixture-")
        self.addCleanup(self.temporary.cleanup)
        with redirect_stdout(io.StringIO()):self.root=fixture(Path(self.temporary.name))
        approve_gold(self.root)

    def test_package_contains_no_corpus_documents_gold_answers_or_indexes(self):
        manifest=prepare(self.root)
        self.assertEqual(len(manifest["jobs"]),4)
        self.assertTrue(all(j["kind"]=="query" for j in manifest["jobs"]))
        self.assertEqual(manifest["document_jobs"],0)
        self.assertEqual([j["row_count"] for j in manifest["jobs"]],[2,2,2,2])
        for path in (paths(self.root)["package"]/"queries").glob("*.jsonl"):
            text=path.read_text(encoding="utf8")
            self.assertNotIn('"answer"',text)
            self.assertNotIn('"evidence"',text)
            self.assertNotIn('"chunk_id"',text)
        files=manifest["files_sha256"]
        self.assertFalse(any(name.endswith(".npy") or name.endswith(".faiss") or name.startswith("datasets/") for name in files))

    def test_gpu_wrapper_passes_query_only_and_disables_pilot(self):
        prepare(self.root)
        with patch.object(embed_queries_v2,"embed_run",return_value=dict(status="complete")) as backend:
            embed_queries_v2.run(paths(self.root)["package"],self.root/"fixture_gpu_output",dry=True)
        self.assertTrue(backend.call_args.kwargs["query_only"])
        self.assertFalse(backend.call_args.kwargs["pilot"])
        self.assertEqual(backend.call_args.kwargs["device"],"cuda")
        self.assertTrue(backend.call_args.kwargs["include_variants"])

    def test_cpu_dtype_conversion_is_explicitly_rejected(self):
        prepare(self.root)
        with self.assertRaisesRegex(ValueError,"silently switch"):
            embed_queries_v2.run(paths(self.root)["package"],self.root/"fixture_gpu_output",device="cpu")

    def test_document_job_injection_is_rejected(self):
        prepare(self.root)
        path=paths(self.root)["package"]/"package_manifest.json";value=read(path);value["jobs"][0]["kind"]="document"
        atomic_json(path,value)
        with patch.object(embed_queries_v2,"embed_run",side_effect=AssertionError) as backend:
            with self.assertRaisesRegex(ValueError,"Document Embedding jobs"):
                embed_queries_v2.run(paths(self.root)["package"],self.root/"fixture_gpu_output")
            backend.assert_not_called()

    def test_import_only_writes_v2_queries_and_is_idempotent(self):
        before={p:sha(p) for p in (self.root/"data/embeddings").rglob("*") if p.is_file()}
        source=query_run(self.root)
        self.assertEqual(import_run(self.root,source,validate_only=True)["status"],"passed")
        self.assertFalse(paths(self.root)["queries"].exists())
        self.assertEqual(import_run(self.root,source)["query_count"],8)
        self.assertEqual(import_run(self.root,source)["status"],"reused")
        self.assertEqual(before,{p:sha(p) for p in before})

    def test_import_rejects_dtype_or_revision_drift(self):
        source=query_run(self.root)
        path=source/"run_manifest.json";value=read(path);value["embedding_config"]["inference_dtype"]="float32"
        atomic_json(path,value)
        with self.assertRaisesRegex(ValueError,"model/config differs"):
            import_run(self.root,source)

    def test_import_rejects_query_id_order_even_with_fresh_file_hash(self):
        source=query_run(self.root);folder=source/"queries/dev"
        from embedding_io import rows,id_digest
        from evaluation_inputs import jsonl_bytes
        ids=list(rows(folder/"question_ids.jsonl"))[::-1]
        for n,row in enumerate(ids):row["row_index"]=n
        (folder/"question_ids.jsonl").write_bytes(jsonl_bytes(ids))
        manifest=read(folder/"manifest.json")
        manifest["row_ids_sha256"]=id_digest(ids,"question_id")
        manifest["files_sha256"]["question_ids.jsonl"]=sha(folder/"question_ids.jsonl")
        atomic_json(folder/"manifest.json",manifest)
        state=read(source/"run_manifest.json")
        next(a for a in state["artifacts"] if a["name"]=="dev")["manifest"]=manifest
        atomic_json(source/"run_manifest.json",state)
        with self.assertRaises(ValueError):import_run(self.root,source)

    def test_notebook_uses_only_query_wrapper_without_cpu_or_pilot(self):
        notebook=read(Path(__file__).resolve().parents[1]/"notebooks/embed_queries_v2.ipynb")
        cells=["".join(c["source"]) for c in notebook["cells"] if c["cell_type"]=="code"]
        source="\n".join(cells)
        self.assertIn("scripts/embed_queries_v2.py",source)
        self.assertIn("== 300",source)
        self.assertNotIn("build_all_indexes",source)
        self.assertNotIn("--pilot",source)
        self.assertNotIn('"--device", "cpu"',source)
        for cell in cells:compile(cell,"query_v2_notebook","exec")

    def test_identical_legacy_text_does_not_allow_v1_id_reuse(self):
        from prepare_query_embeddings_v2 import inputs,config_for,verify_query
        _,jobs,contents=inputs(self.root)
        job=next(j for j in jobs if j["name"]=="dev")
        projected=[json.loads(line) for line in contents["dev"].decode().splitlines()]
        with self.assertRaises(ValueError):
            verify_query(self.root/"data/embeddings/queries/dev",job,projected,config_for(self.root))

    def test_matrix_dimension_must_match_config_even_with_consistent_header_and_hashes(self):
        import numpy as np
        source=query_run(self.root);folder=source/"queries/dev"
        matrix=np.load(folder/"embeddings.npy")[:,:-1]
        matrix/=np.linalg.norm(matrix,axis=1,keepdims=True)
        np.save(folder/"embeddings.npy",matrix,allow_pickle=False)
        manifest=read(folder/"manifest.json");manifest["dimension"]=matrix.shape[1]
        manifest["files_sha256"]["embeddings.npy"]=sha(folder/"embeddings.npy")
        atomic_json(folder/"manifest.json",manifest)
        state=read(source/"run_manifest.json");next(a for a in state["artifacts"] if a["name"]=="dev")["manifest"]=manifest
        atomic_json(source/"run_manifest.json",state)
        with self.assertRaisesRegex(ValueError,"dimension/storage/normalization"):
            import_run(self.root,source)

    def test_declared_storage_dtype_cannot_disagree_with_frozen_contract(self):
        source=query_run(self.root);folder=source/"queries/dev"
        manifest=read(folder/"manifest.json");manifest["storage_dtype"]="float16"
        atomic_json(folder/"manifest.json",manifest)
        state=read(source/"run_manifest.json");next(a for a in state["artifacts"] if a["name"]=="dev")["manifest"]=manifest
        atomic_json(source/"run_manifest.json",state)
        with self.assertRaisesRegex(ValueError,"dimension/storage/normalization"):
            import_run(self.root,source)


if __name__=="__main__":
    unittest.main()
