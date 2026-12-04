from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import build_all_indexes as all_indexes
import vector_indexing
from embedding_io import atomic_json, fingerprint, read, sha
from test_indexing_support import fixture_root

SCRIPTS=Path(__file__).resolve().parent


class AllIndexesIntegrationTests(unittest.TestCase):
    def snapshot_inputs(self, root):
        return {p.relative_to(root).as_posix():sha(p) for p in root.rglob("*")
                if p.is_file() and not p.is_relative_to(root/"data/indexes")}

    def test_all_five_native_indexes_reuse_and_validate_offline(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);fixture_root(root)
            before=self.snapshot_inputs(root)
            result=all_indexes.run(root,batch_size=4)
            self.assertEqual(result["indexes_built"],5)
            catalog=read(root/"data/indexes/indexes_manifest.json")
            self.assertEqual(catalog["status"],"complete")
            self.assertEqual(len(catalog["indexes"]),5)
            for entry in catalog["indexes"]:
                self.assertEqual((entry["vector_count"],entry["dimension"]),(13,8))
                self.assertEqual(entry["validation_status"],"passed")
            indexes={p:(p.stat().st_mtime_ns,sha(p)) for p in (root/"data/indexes").glob("*/*")}
            with patch.object(vector_indexing,"write_index",side_effect=AssertionError):
                self.assertEqual(all_indexes.run(root)["indexes_built"],0)
            self.assertEqual(indexes,{p:(p.stat().st_mtime_ns,sha(p)) for p in (root/"data/indexes").glob("*/*")})
            all_files={p:(p.stat().st_mtime_ns,sha(p)) for p in root.rglob("*") if p.is_file()}
            checked=all_indexes.run(root,validate_only=True)
            self.assertEqual(checked["validated_indexes"],5)
            self.assertEqual(all_files,{p:(p.stat().st_mtime_ns,sha(p)) for p in root.rglob("*") if p.is_file()})
            self.assertEqual(before,self.snapshot_inputs(root))

    def test_missing_embeddings_never_falls_back_to_legacy_adaptive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture_root(root)
            (root/"data/embeddings/embeddings_manifest.json").unlink()
            legacy=root/"data/embeddings/qwen3_text";legacy.mkdir()
            (legacy/"legacy.json").write_text('{"context_enriched":true}')
            with self.assertRaisesRegex(FileNotFoundError,"full_indexing_pending"):
                all_indexes.run(root)
            dry=all_indexes.run(root,dry=True)
            self.assertEqual(dry["implementation_status"],"implementation_complete")
            self.assertEqual(dry["full_indexing_status"],"full_indexing_pending")
            self.assertEqual(dry["indexes_built"],0)
            self.assertFalse((root/"data/indexes").exists())

    def test_partial_import_prevents_any_index_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture_root(root)
            file=root/"data/embeddings/embeddings_manifest.json";manifest=read(file)
            manifest["artifacts"].pop();manifest["document_count"]=4;atomic_json(file,manifest)
            with self.assertRaisesRegex(ValueError,"incomplete"):all_indexes.run(root)
            self.assertFalse((root/"data/indexes").exists())

    def test_dry_run_validates_inputs_and_has_no_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture_root(root)
            before=self.snapshot_inputs(root)
            result=all_indexes.run(root,dry=True)
            self.assertEqual(result["input_validation"],"passed")
            self.assertEqual(len(result["plans"]),5)
            self.assertFalse((root/"data/indexes").exists())
            self.assertEqual(before,self.snapshot_inputs(root))

    def test_context_config_and_revision_mismatch_rejected(self):
        for field,value in (("context_enriched",True),("model_revision","b"*40),("dimension",9),
                            ("document_prompt","Title header"),("normalize",False),("test_only_mock",True)):
            with tempfile.TemporaryDirectory() as tmp,self.subTest(field=field):
                root=Path(tmp);fixture_root(root)
                file=root/"data/embeddings/embeddings_manifest.json";manifest=read(file)
                manifest["embedding_config"][field]=value
                manifest["config_fingerprint"]=fingerprint(manifest["embedding_config"])
                atomic_json(file,manifest)
                with self.assertRaises(ValueError):all_indexes.run(root)
                self.assertFalse((root/"data/indexes").exists())

    def test_corrupt_embedding_manifest_or_missing_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture_root(root)
            folder=root/"data/embeddings/fixed_512"
            manifest=read(folder/"manifest.json");manifest["row_count"]=99;atomic_json(folder/"manifest.json",manifest)
            with self.assertRaisesRegex(ValueError,"checksum"):all_indexes.run(root)
            self.assertFalse((root/"data/indexes").exists())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture_root(root)
            (root/"data/embeddings/fixed_256/embeddings.npy").unlink()
            with self.assertRaises(FileNotFoundError):all_indexes.run(root)
            self.assertFalse((root/"data/indexes").exists())

    def test_duplicate_or_foreign_aggregate_dataset_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture_root(root)
            file=root/"data/embeddings/embeddings_manifest.json";manifest=read(file)
            manifest["artifacts"][1]=dict(manifest["artifacts"][0])
            atomic_json(file,manifest)
            with self.assertRaises(ValueError):all_indexes.run(root)

    def test_failure_resume_keeps_completed_indexes_and_builds_remaining(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);fixture_root(root)
            real=all_indexes.build_index
            def interrupted(inputs, output, *args):
                if inputs["dataset"]["name"]=="fixed_256":
                    raise RuntimeError("Fixture failure")
                return real(inputs,output,*args)
            with patch.object(all_indexes,"build_index",side_effect=interrupted),self.assertRaises(ValueError):
                all_indexes.run(root)
            index=root/"data/indexes/fixed_512/index.faiss"
            before=(index.stat().st_mtime_ns,sha(index))
            self.assertEqual(read(root/"data/indexes/indexes_manifest.json")["status"],"failed")
            result=all_indexes.run(root)
            self.assertEqual(result["indexes_built"],1)
            self.assertEqual(before,(index.stat().st_mtime_ns,sha(index)))
            self.assertEqual(read(root/"data/indexes/indexes_manifest.json")["status"],"complete")

    def test_selection_retains_full_catalog_and_validate_only_missing_fails(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);fixture_root(root)
            result=all_indexes.run(root,methods=["CH02"])
            self.assertEqual(result["indexes_built"],1)
            catalog=read(root/"data/indexes/indexes_manifest.json")
            self.assertEqual(len(catalog["indexes"]),5)
            self.assertEqual(catalog["status"],"partial")
            with self.assertRaises(ValueError):all_indexes.run(root,validate_only=True)
            result=all_indexes.run(root)
            self.assertEqual(result["indexes_built"],4)

    def test_output_overlap_and_unrelated_directory_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture_root(root)
            with self.assertRaises(ValueError):all_indexes.run(root,output_dir=root/"data/embeddings/output")
            other=root/"other";other.mkdir();(other/"important.txt").write_text("keep")
            with self.assertRaises(ValueError):all_indexes.run(root,output_dir=other)
            self.assertEqual((other/"important.txt").read_text(),"keep")

    def test_catalog_tampering_detected_by_validate_only(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);fixture_root(root);all_indexes.run(root)
            file=root/"data/indexes/indexes_manifest.json";catalog=read(file)
            catalog["indexes"][0]["index_manifest_sha256"]="changed";atomic_json(file,catalog)
            with self.assertRaisesRegex(ValueError,"catalog checksum"):
                all_indexes.run(root,validate_only=True)
            all_indexes.run(root)
            catalog=read(file)
            catalog["indexes"][0]["index_path"]="other/index.faiss"
            atomic_json(file,catalog)
            with self.assertRaisesRegex(ValueError,"path contract"):
                all_indexes.run(root,validate_only=True)

    def test_queries_are_excluded_from_index_build(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);fixture_root(root)
            file=root/"data/embeddings/embeddings_manifest.json";catalog=read(file)
            catalog["artifacts"].append(dict(name="dev",kind="query",path="missing-query-folder"))
            atomic_json(file,catalog)
            self.assertEqual(all_indexes.run(root)["indexes_built"],5)
            self.assertFalse((root/"data/indexes/dev").exists())

    def test_all_and_single_cli_entry_points_with_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture_root(root)
            result=subprocess.run([sys.executable,str(SCRIPTS/"build_index.py"),"--root",str(root),"--method","CH01"],
                                  capture_output=True,text=True,encoding="utf8")
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run([sys.executable,str(SCRIPTS/"build_all_indexes.py"),"--root",str(root),"--resume"],
                                  capture_output=True,text=True,encoding="utf8")
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('"indexes_built": 4',result.stdout)
            result=subprocess.run([sys.executable,str(SCRIPTS/"build_all_indexes.py"),"--root",str(root),"--validate-only"],
                                  capture_output=True,text=True,encoding="utf8")
            self.assertEqual(result.returncode,0,result.stderr)


if __name__=="__main__":
    unittest.main()
