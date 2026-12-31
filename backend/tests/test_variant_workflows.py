"""Small, explicitly synthetic 2560 fixtures; no production artifacts or API calls."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import faiss
import httpx
import numpy as np

ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/"scripts"))
import embed_qwen3_4b as pipe
from backend.artifact_loader import load_bundle
from backend.ch05_runtime import validate_compatibility
from backend.embedding_provider import RetrievalError, format_query
from backend.openrouter_embedding import OpenRouterEmbeddingProvider
from backend.pilot_bundle import verify_bundle, file_info, sha256
from backend.tests.bundle_fixtures import fixture
from backend.tests import test_phase41 as phase41
from backend.tests.test_phase41 import response
from bundle_variant import repack
from check_pilot_credentials import check_openrouter
from compare_embedding_variants import pair_records
from check_qwen3_4b_compatibility import check_samples, sample_dev
from embedding_io import atomic_json, fingerprint, read, sha, validate_artifact
from evaluate_embedding_variant import evaluate_records
from vector_indexing import build_index, validate_index


def label(qid,cid,language="en"):
    return dict(question_id=qid,split="dev",language=language,category="fixture",relevant_chunk_ids=[cid],
        evidence_mappings=[dict(evidence_id="E"+qid,doc_id="DOC",source_spans=[dict(char_start=0,char_end=4)],
            matched_chunks=[dict(chunk_id=cid,covered_spans=[dict(char_start=0,char_end=4)])])])


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        phase41.PipelineTests.setUp(self)

    def tearDown(self):self.temp.cleanup()

    async def test_query_jobs_literal_prefix_and_ids_resume_contract(self):
        source=Path(self.cfg["source"]["chunks"]);mapping=Path(self.cfg["source"]["mapping"])
        source.write_text("".join(json.dumps(dict(question_id=f"Q{i}",text=f"question {i}"))+"\n" for i in range(5)))
        mapping.write_text("".join(json.dumps(dict(row_index=i,question_id=f"Q{i}"))+"\n" for i in range(5)))
        self.cfg["source"].update(sha256=sha(source),mapping_sha256=sha(mapping))
        self.cfg["job"]=dict(kind="query",name="dev",id_field="question_id")
        self.plan=pipe.preflight(self.cfg)
        self.approval["binding"]=pipe.approval_template(self.plan)["binding"]
        self.approval["scope"]="queries"
        def handler(request):
            texts=json.loads(request.content)["input"]
            self.assertTrue(all(t.startswith(self.cfg["embedding"]["query_prompt"]+"question") for t in texts))
            return httpx.Response(200,json=response(len(texts)))
        await phase41.PipelineTests.run_pipeline(self,handler,scope="queries")
        header=validate_artifact(self.output,config=self.cfg["embedding"])
        self.assertEqual(header["kind"],"query");self.assertEqual(header["name"],"dev")
        self.assertEqual(header["ids_file"],"question_ids.jsonl")
        self.assertEqual(header["api_provenance"]["execution_mode"],"mock")

    async def test_full_offline_embedding_index_validation(self):
        await phase41.PipelineTests.run_pipeline(self,lambda request:httpx.Response(200,json=response(len(json.loads(request.content)["input"]))))
        manifest=validate_artifact(self.output,config=self.cfg["embedding"])
        inputs=dict(dataset=dict(name=self.cfg["name"],experiment_id="CH05"),embedding_dir=self.output,
            source_path=Path(self.cfg["source"]["chunks"]),embedding_manifest=manifest,
            embedding_manifest_sha256=sha(self.output/"manifest.json"),config=self.cfg["embedding"])
        out=self.folder/"test-only-index"
        build_index(inputs,out)
        _,proof=validate_index(out,inputs)
        self.assertEqual(proof["dimension"],2560);self.assertEqual(proof["vector_count"],5)
        self.assertTrue(proof["all_vectors_reconstructed_exactly"])
        self.assertTrue(read(out/"index_manifest.json")["embedding_config"]["test_only_mock"])

    async def test_read_only_credential_schema_no_inference(self):
        seen=[]
        def handler(request):
            seen.append(request.method)
            return httpx.Response(200,json={"data":{"endpoints":[{"tag":"primeintellect/bf16"}]}} if str(request.url).endswith("endpoints") else {"data":{}})
        with patch("backend.config.OPENROUTER_API_KEY","test-only"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                result=await check_openrouter(client)
        self.assertEqual(result["status"],"pass");self.assertEqual(seen,["GET","GET"])


class BundleAndEvaluationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.baseline=self.root/"baseline";fixture(self.baseline)
        self.candidate=self.root/"index";self.candidate.mkdir()
        self.cfg=copy.deepcopy(read(ROOT/"configs/embedding_qwen3_4b.json")["embedding"])
        self.cfg["test_only_mock"]=True
        vectors=np.eye(32,2560,dtype=np.float32);index=faiss.IndexFlatIP(2560);index.add(vectors)
        with (self.candidate/"index.faiss").open("wb") as f:faiss.write_index(index,faiss.PyCallbackIOWriter(f.write))
        (self.candidate/"chunk_ids.jsonl").write_bytes((self.baseline/"text_mapping.jsonl").read_bytes())
        atomic_json(self.candidate/"index_manifest.json",dict(status="complete",validation_status="passed",embedding_config=self.cfg,
            input_binding=dict(fixture=True),files_sha256={n:sha(self.candidate/n) for n in ["index.faiss","chunk_ids.jsonl"]}))

    def tearDown(self):self.temp.cleanup()

    def bundle(self):
        out=self.root/"new-bundle"
        repack(self.baseline,self.candidate,out,"fixture-4b",self.cfg,fixture=True)
        return load_bundle("local","fixture-4b",local_dir=out)

    async def test_reuse_all_store_mapping_images_and_mock_publish_rejected(self):
        bundle=self.bundle()
        self.assertEqual(bundle.index.d,2560);self.assertTrue(bundle.manifest["fixture"])
        for name in ["chunk_store.sqlite3","image_manifest.jsonl"]:
            self.assertEqual(file_info(self.baseline/name),file_info(bundle.directory/name))
        verify_bundle(bundle.directory)
        with self.assertRaises(ValueError):repack(self.baseline,self.candidate,self.root/"live","live",self.cfg)
        long_vi='đ'*4000
        self.assertTrue(format_query(long_vi,bundle.manifest['retrieval']).endswith(long_vi))
        old=read(self.baseline/'manifest.json')['retrieval']
        with self.assertRaises(RetrievalError):format_query(long_vi,old)

    async def test_mismatch_row_rejected_before_store_reuse(self):
        path=self.candidate/"chunk_ids.jsonl"
        records=[json.loads(line) for line in path.read_text().splitlines()];records[0]["chunk_id"]="wrong"
        path.write_text("".join(json.dumps(r)+"\n" for r in records))
        header=read(self.candidate/"index_manifest.json");header["files_sha256"]["chunk_ids.jsonl"]=sha(path)
        atomic_json(self.candidate/"index_manifest.json",header)
        with self.assertRaises(ValueError):self.bundle()

    async def test_frozen_metric_engine_and_query_alignment(self):
        bundle=self.bundle();ids=[json.loads(line)["chunk_id"] for line in (bundle.directory/"text_mapping.jsonl").read_text().splitlines()]
        labels=[label("Q0",ids[0],"vi"),label("Q1",ids[1])]
        vectors=np.eye(2,2560,dtype=np.float32)
        result=evaluate_records(bundle.index,ids,vectors,[dict(question_id="Q0"),dict(question_id="Q1")],labels,
            "question_id","synthetic-fixture","dev","primary")
        self.assertTrue(all(v==1 for r in result for v in r["metrics"].values()))
        _,_,paired=pair_records(result,result)
        self.assertTrue(all(v==0 for r in paired for v in r["delta"].values()))
        with self.assertRaises(ValueError):pair_records(result,result[:1])
        with self.assertRaises(ValueError):pair_records(result,result+result)
        with self.assertRaises(ValueError):evaluate_records(bundle.index,ids,vectors,[dict(question_id="Q1"),dict(question_id="Q0")],labels,
            "question_id","synthetic-fixture","dev","primary")

    async def test_twenty_fixture_queries_repeatability_cannot_unlock_live(self):
        bundle=self.bundle();ids=[json.loads(line)["chunk_id"] for line in (bundle.directory/"text_mapping.jsonl").read_text().splitlines()]
        queries=[dict(question_id=f"Q{i:02}",text=f"question-{i}",language="vi" if i<10 else "en",category="fixture",
            vector=np.eye(1,2560,k=i,dtype=np.float32)[0],label=label(f"Q{i:02}",ids[i],"vi" if i<10 else "en")) for i in range(20)]
        selected=sample_dev(queries);self.assertEqual(len(selected),20)
        def handler(request):
            text=json.loads(request.content)["input"][0];number=int(text.rsplit("-",1)[1])
            return httpx.Response(200,json=dict(model="qwen/qwen3-embedding-4b",provider="PrimeIntellect",
                data=[dict(index=0,embedding=queries[number]["vector"].tolist())],usage=dict(prompt_tokens=5,total_tokens=5)))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider=OpenRouterEmbeddingProvider("fixture-key",paid_enabled=True,client=client)
            report=await check_samples(bundle,selected,provider,True)
        self.assertTrue(report["offline_checks_passed"])
        self.assertFalse(report["compatible"]);self.assertFalse(report["live_api_tested"])
        with self.assertRaises(RetrievalError):validate_compatibility(report,bundle,sha256(bundle.directory/"manifest.json"))


if __name__=="__main__":unittest.main()
