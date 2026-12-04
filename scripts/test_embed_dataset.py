import copy
from pathlib import Path
import tempfile
import unittest
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from embedding_io import fingerprint, read, require, rows, validate_artifact, vector_check
import embed_dataset as e
from test_embedding_support import MockEncoder, MockTokenizer, fixture_package


class EmbedDatasetTests(unittest.TestCase):
    def test_gpu_worker_binds_current_device_for_oom_cleanup(self):
        import torch
        model=MagicMock()
        model.to.return_value=model
        model.eval.return_value=model
        model.config=SimpleNamespace(hidden_size=8,max_position_embeddings=32768,_attn_implementation="sdpa",use_cache=True)
        config=dict(seed=42,model="mock",model_revision="a"*40,dimension=8,max_sequence_length=32768,attention_backend="sdpa")
        with patch.object(e,"tokenizer_for",return_value=MockTokenizer()),patch("transformers.AutoModel.from_pretrained",return_value=model),patch.object(torch,"manual_seed"),patch.object(torch.cuda,"set_device") as bind,patch.object(torch.cuda,"reset_peak_memory_stats"):
            encoder=e.QwenEncoder(config,"cuda:1")
            bind.assert_called_once_with(torch.device("cuda:1"))
            model.to.assert_called_once_with("cuda:1")
            self.assertEqual(encoder.device,"cuda:1")

    def setup_fixture(self, temporary, count=11):
        root=Path(temporary)
        package=root/"package"
        manifest=fixture_package(package,count)
        config=manifest["embedding_config"]
        job=dict(manifest["jobs"][0],input_path=str(package/manifest["jobs"][0]["input_path"]))
        return root,manifest,job,config

    def test_shards_have_no_gaps_or_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            plan=e.plan_shards(j,4,fingerprint(c))
            self.assertEqual([(s["start_row"],s["end_row"]) for s in plan],[(0,4),(4,8),(8,11)])
            reconstructed=[r for s in plan for r in e.shard_rows(j,s)]
            self.assertEqual(reconstructed,list(rows(j["input_path"])))

    def test_real_order_merge_after_reverse_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            plan=e.plan_shards(j,4,fingerprint(c));encoder=MockEncoder(c,"mock:0")
            for s in reversed(plan):
                e.process_shard(j,s,root/"out",c,m["execution"],encoder)
            artifact,status=e.merge(j,list(reversed(plan)),root/"out",c)
            actual=np.load(root/"out/documents"/j["name"]/"embeddings.npy")
            reference=MockEncoder(dict(c,test_oom_at=1000),"mock:reference")
            expected=reference.encode([r["text"] for r in rows(j["input_path"])])
            np.testing.assert_array_equal(actual,expected)
            ids=list(rows(root/"out/documents"/j["name"]/"chunk_ids.jsonl"))
            self.assertEqual([r["chunk_id"] for r in ids],[r["chunk_id"] for r in rows(j["input_path"])])
            self.assertEqual(e.merge(j,plan,root/"out",c)[1],"reused")

    def test_oom_halves_batch_without_losing_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            plan=e.plan_shards(j,11,fingerprint(c))
            state=e.process_shard(j,plan[0],root/"out",c,m["execution"],MockEncoder(c,"mock"))
            self.assertEqual(state["completed_rows"],11)
            self.assertEqual(state["current_batch_size"],4)
            self.assertEqual(len(state["oom_events"]),1)
            self.assertEqual(state["oom_events"][0]["from_batch"],8)
            e.merge(j,plan,root/"out",c)

    def test_oom_at_batch_one_is_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            c=dict(c,test_oom_at=0)
            s=e.plan_shards(j,4,fingerprint(c))[0]
            with self.assertRaises(Exception):
                e.process_shard(j,s,root/"out",c,m["execution"],MockEncoder(c,"mock"))
            self.assertEqual(read(e.shard_folder(root/"out",s)/"checkpoint.json")["status"],"failed")

    def test_checkpoint_resume_and_uncommitted_batch_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            s=e.plan_shards(j,11,fingerprint(c))[0]
            folder=e.shard_folder(root/"out",s)
            state=e.process_shard(j,s,root/"out",c,m["execution"],MockEncoder(c,"mock"),deadline=time.time()-1)
            self.assertEqual(state["status"],"partial")
            np.save(folder/"uncommitted.npy",np.zeros((50,8),dtype=np.float32))
            completed=e.process_shard(j,s,root/"out",c,m["execution"],MockEncoder(c,"mock"))
            self.assertEqual(completed["completed_rows"],11)
            self.assertEqual(len(e.inspect_checkpoint(folder,s,8)["batches"]),3)

    def test_checkpoint_tampering_and_configuration_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            s=e.plan_shards(j,4,fingerprint(c))[0];folder=e.shard_folder(root/"out",s)
            state=e.process_shard(j,s,root/"out",c,m["execution"],MockEncoder(c,"mock"))
            with self.assertRaises(ValueError):
                e.inspect_checkpoint(folder,dict(s,config_fingerprint="changed"),8)
            (folder/state["batches"][0]["file"]).write_bytes(b"broken")
            with self.assertRaises(ValueError):e.inspect_checkpoint(folder,s,8)

    def test_input_change_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            s=e.plan_shards(j,4,fingerprint(c))[0]
            Path(j["input_path"]).write_text('{"changed":true}\n')
            with self.assertRaises(ValueError):e.shard_rows(j,s)

    def test_missing_shard_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            with self.assertRaises(ValueError):e.merge(j,e.plan_shards(j,4,fingerprint(c)),root/"out",c)

    def test_invalid_vectors(self):
        valid=np.full((2,8),1/np.sqrt(8),dtype=np.float32)
        vector_check(valid,8)
        for bad in (np.zeros((2,8),np.float32),np.full((2,8),np.nan,np.float32),np.full((2,8),np.inf,np.float32),
                    valid.astype(np.float64),valid[:,:3],valid*2):
            with self.subTest(shape=bad.shape),self.assertRaises(ValueError):vector_check(bad,8)

    def test_preflight_actual_special_token_count_and_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            stats=e.preflight(j,MockTokenizer(),c)
            self.assertEqual(stats["max"],max(len(r["text"])+2 for r in rows(j["input_path"])))
            with self.assertRaisesRegex(ValueError,"Truncation"):
                e.preflight(j,MockTokenizer(),dict(c,max_sequence_length=2))

    def test_artifact_semantic_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,m,j,c=self.setup_fixture(tmp)
            plan=e.plan_shards(j,4,fingerprint(c))
            for s in plan:e.process_shard(j,s,root/"out",c,m["execution"],MockEncoder(c,"mock"))
            e.merge(j,plan,root/"out",c)
            folder=root/"out/documents"/j["name"]
            for key,value in (("model_revision","b"*40),("dimension",16),("document_prompt","header"),
                              ("normalize",False),("inference_dtype","float32")):
                with self.subTest(key=key),self.assertRaises(ValueError):
                    validate_artifact(folder,config=dict(c,**{key:value}))
            with self.assertRaises(ValueError):validate_artifact(folder,dict(j,input_sha256="changed"),c)


if __name__=="__main__":
    unittest.main()
