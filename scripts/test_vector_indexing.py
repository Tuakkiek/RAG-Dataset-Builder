import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import faiss
import numpy as np

import vector_indexing as engine
from embedding_io import atomic_json, fingerprint, id_digest, line_bytes, read, rows, sha
from test_indexing_support import fixture_root, rewrite_embedding_manifest


class VectorIndexTests(unittest.TestCase):
    def inputs(self, root):
        datasets,config=fixture_root(root)
        d=datasets[0]
        return engine.validate_input(Path(root)/"data/embeddings"/d["name"],d,Path(root)/d["chunks_path"],config)

    def test_build_serialize_validate_and_numpy_rankings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);out=root/"indexes/fixed_512"
            result=engine.build_index(inputs,out,batch_size=3)
            self.assertEqual(result["build_status"],"built")
            index=engine.read_index(out/"index.faiss")
            self.assertIsInstance(index,faiss.IndexFlatIP)
            self.assertEqual((index.d,index.ntotal),(8,13))
            vectors=np.load(inputs["embedding_dir"]/"embeddings.npy")
            q=np.ascontiguousarray(vectors[[2,7]])
            scores,labels=index.search(q,5)
            expected=np.argsort(-(q@vectors.T),axis=1)[:,:5]
            np.testing.assert_array_equal(labels,expected)
            np.testing.assert_allclose(scores,np.take_along_axis(q@vectors.T,expected,axis=1),atol=1e-6)
            self.assertEqual(list(rows(out/"chunk_ids.jsonl")),list(rows(inputs["embedding_dir"]/"chunk_ids.jsonl")))
            self.assertTrue(result["validation"]["all_vectors_reconstructed_exactly"])

    def test_unicode_serialization_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root)
            result=engine.build_index(inputs,root/"chỉ mục tiếng Việt"/"dữ liệu",4)
            self.assertEqual(result["validation"]["status"],"passed")

    def test_reuse_does_not_rewrite_valid_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);out=root/"index"
            engine.build_index(inputs,out)
            before={p:(p.stat().st_mtime_ns,sha(p)) for p in out.iterdir()}
            with patch.object(engine,"write_index",side_effect=AssertionError):
                self.assertEqual(engine.build_index(inputs,out)["build_status"],"reused")
            self.assertEqual(before,{p:(p.stat().st_mtime_ns,sha(p)) for p in out.iterdir()})

    def test_validate_only_and_missing_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);out=root/"index"
            with self.assertRaisesRegex(ValueError,"Index missing"):engine.build_index(inputs,out,validate_only=True)
            self.assertFalse(out.exists())
            engine.build_index(inputs,out)
            with patch.object(engine,"write_index",side_effect=AssertionError):
                self.assertEqual(engine.build_index(inputs,out,validate_only=True)["validation"]["status"],"passed")

    def test_corrupt_checksum_rejected_before_native_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);out=root/"index";engine.build_index(inputs,out)
            (out/"index.faiss").write_bytes(b"not a FAISS index")
            with patch.object(engine,"read_index",side_effect=AssertionError("Unsafe native read")),self.assertRaisesRegex(ValueError,"checksum"):
                engine.validate_index(out,inputs)

    def test_wrong_faiss_type_even_with_updated_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);out=root/"index";engine.build_index(inputs,out)
            replacement=root/"other.faiss"
            wrong=faiss.IndexFlatL2(8);wrong.add(np.load(inputs["embedding_dir"]/"embeddings.npy"))
            engine.write_index(wrong,replacement)
            (out/"index.faiss").write_bytes(replacement.read_bytes())
            manifest=read(out/"index_manifest.json");manifest["files_sha256"]["index.faiss"]=sha(out/"index.faiss")
            atomic_json(out/"index_manifest.json",manifest)
            with self.assertRaisesRegex(ValueError,"IndexFlatIP"):engine.validate_index(out,inputs)

    def test_vector_row_reordering_detected_after_rehash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);out=root/"index";engine.build_index(inputs,out)
            replacement=root/"other.faiss";wrong=faiss.IndexFlatIP(8)
            wrong.add(np.ascontiguousarray(np.load(inputs["embedding_dir"]/"embeddings.npy")[::-1]))
            engine.write_index(wrong,replacement)
            (out/"index.faiss").write_bytes(replacement.read_bytes())
            manifest=read(out/"index_manifest.json");manifest["files_sha256"]["index.faiss"]=sha(out/"index.faiss")
            atomic_json(out/"index_manifest.json",manifest)
            with self.assertRaisesRegex(ValueError,"row order"):engine.validate_index(out,inputs)

    def test_id_mapping_corruption_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);out=root/"index";engine.build_index(inputs,out)
            (out/"chunk_ids.jsonl").write_text("changed")
            with self.assertRaisesRegex(ValueError,"checksum"):engine.validate_index(out,inputs)

    def test_legacy_context_and_mock_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root)
            for change in (dict(context_enriched=True),dict(test_only_mock=True)):
                with self.subTest(change=change),self.assertRaises(ValueError):
                    engine.validate_input(inputs["embedding_dir"],inputs["dataset"],inputs["source_path"],dict(inputs["config"],**change))
            rewrite_embedding_manifest(inputs["embedding_dir"],lambda m:m.update(context_enriched=True))
            with self.assertRaises(ValueError):
                engine.validate_input(inputs["embedding_dir"],inputs["dataset"],inputs["source_path"],inputs["config"])

    def test_invalid_vectors_dtype_dimension_norm_nan_inf_zero(self):
        cases=[lambda a:a.astype(np.float64),lambda a:a[:,:-1],lambda a:a*2,
               lambda a:np.full_like(a,np.nan),lambda a:np.full_like(a,np.inf),lambda a:np.zeros_like(a)]
        for transform in cases:
            with tempfile.TemporaryDirectory() as tmp,self.subTest(transform=transform):
                root=Path(tmp);inputs=self.inputs(root);folder=inputs["embedding_dir"]
                np.save(folder/"embeddings.npy",transform(np.load(folder/"embeddings.npy")),allow_pickle=False)
                rewrite_embedding_manifest(folder)
                with self.assertRaises(ValueError):
                    engine.validate_input(folder,inputs["dataset"],inputs["source_path"],inputs["config"])

    def test_input_checksum_and_text_change_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);folder=inputs["embedding_dir"]
            rewrite_embedding_manifest(folder,lambda m:m.update(input_sha256="incorrect"))
            with self.assertRaisesRegex(ValueError,"input text"):
                engine.validate_input(folder,inputs["dataset"],inputs["source_path"],inputs["config"])
            inputs["source_path"].write_text("source changed")
            with self.assertRaisesRegex(ValueError,"dataset checksum"):
                engine.validate_input(folder,inputs["dataset"],inputs["source_path"],inputs["config"])

    def test_duplicate_ids_and_order_are_rejected(self):
        for duplicate in (True,False,"invalid_index_type"):
            with tempfile.TemporaryDirectory() as tmp,self.subTest(duplicate=duplicate):
                root=Path(tmp);inputs=self.inputs(root);folder=inputs["embedding_dir"]
                metadata=list(rows(folder/"chunk_ids.jsonl"))
                if duplicate=="invalid_index_type":
                    metadata[0]["row_index"]=False
                elif duplicate:metadata[1]["chunk_id"]=metadata[0]["chunk_id"]
                else:
                    metadata[0]["chunk_id"],metadata[1]["chunk_id"]=metadata[1]["chunk_id"],metadata[0]["chunk_id"]
                (folder/"chunk_ids.jsonl").write_bytes(b"".join(line_bytes(r) for r in metadata))
                rewrite_embedding_manifest(folder,lambda m:m.update(row_ids_sha256=id_digest(metadata,"chunk_id")))
                with self.assertRaises(ValueError):
                    engine.validate_input(folder,inputs["dataset"],inputs["source_path"],inputs["config"])

    def test_fingerprint_changes_with_revision_or_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            inputs=self.inputs(Path(tmp));before=engine.binding(inputs)
            changed=copy.deepcopy(inputs);changed["embedding_manifest"]["files_sha256"]["embeddings.npy"]="changed"
            self.assertNotEqual(fingerprint(before),fingerprint(engine.binding(changed)))

    def test_failure_keeps_unpublished_stage_and_retry_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);out=root/"indexes/method"
            with patch.object(engine,"write_index",side_effect=RuntimeError("Fixture interruption")),self.assertRaises(RuntimeError):
                engine.build_index(inputs,out)
            self.assertFalse(out.exists())
            failed,=out.parent.glob(".method-indexing-*")
            self.assertEqual(read(failed/"failure.json")["status"],"failed")
            self.assertEqual(engine.build_index(inputs,out)["validation"]["status"],"passed")
            self.assertTrue(failed.exists())

    def test_input_output_overlap_and_partial_output_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root)
            with self.assertRaises(ValueError):engine.build_index(inputs,inputs["embedding_dir"]/"index")
            partial=root/"partial";partial.mkdir();(partial/"some_file").write_text("keep")
            with self.assertRaisesRegex(ValueError,"Incomplete"):engine.build_index(inputs,partial)
            self.assertEqual((partial/"some_file").read_text(),"keep")

    def test_one_vector_and_tied_vectors_remain_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);datasets,config=fixture_root(root,count=1)
            d=datasets[0];inputs=engine.validate_input(root/"data/embeddings"/d["name"],d,root/d["chunks_path"],config)
            self.assertEqual(engine.build_index(inputs,root/"one")["validation"]["vector_count"],1)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=self.inputs(root);folder=inputs["embedding_dir"]
            vectors=np.load(folder/"embeddings.npy");vectors[:]=vectors[0]
            np.save(folder/"embeddings.npy",vectors,allow_pickle=False);rewrite_embedding_manifest(folder)
            inputs=engine.validate_input(folder,inputs["dataset"],inputs["source_path"],inputs["config"])
            self.assertEqual(engine.build_index(inputs,root/"ties")["validation"]["status"],"passed")


if __name__=="__main__":
    unittest.main()
