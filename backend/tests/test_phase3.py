"""Phase 3 contract tests: no cloud calls, local models or research mutation."""
import asyncio
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
import numpy as np
from fastapi.testclient import TestClient

from backend import config, database as db
from backend.artifact_loader import load_bundle
from backend.ch05_runtime import CH05Runtime, MockLLMProvider, runtime, contract_sha256, validate_compatibility
from backend.embedding_provider import CloudflareEmbeddingProvider, MockEmbeddingProvider, MODEL, RetrievalError, format_query, normalized_vector
from backend.main import app
from backend.pilot_bundle import sha256
from backend.retrieval_service import CH05RetrievalService
from backend.security import auth_limiter
from backend.tests.bundle_fixtures import fixture, seal, PNG


def vector(position=0):
    result = np.zeros(1024, dtype=np.float32)
    result[position] = 1
    return result


def response(data=None):
    return {"success":True,"errors":[],"messages":[],"result":{"shape":[1,1024],"data":[vector().tolist() if data is None else data]}}


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def provider(self, handler, retries=2):
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(self.client.aclose)
        self.sleep = AsyncMock()
        return CloudflareEmbeddingProvider("a"*32,"secret-token",client=self.client,max_retries=retries,sleep=self.sleep)

    async def test_success_schema_exact_input_connection_reuse(self):
        calls=[]
        def handler(request):
            calls.append(request)
            self.assertEqual(json.loads(request.content),{"text":["PREFIX:query"]})
            return httpx.Response(200,json=response())
        provider=self.provider(handler)
        a=await provider.embed("PREFIX:query"); await provider.embed("PREFIX:query")
        self.assertEqual(len(calls),2); self.assertEqual(a.dtype,np.float32)
        self.assertAlmostEqual(float(np.linalg.norm(a)),1.)
        self.assertEqual(calls[0].url.host,"api.cloudflare.com")

    async def test_dimension_nan_inf_zero_and_non_numeric(self):
        values=[[1.]*1023,[float('nan')]*1024,[float('inf')]*1024,[0.]*1024,["1"]*1024,[True]*1024]
        for value in values:
            with self.subTest(kind=str(value[:1])):
                # Non-finite vectors are rejected locally without JSON's NaN extension.
                with self.assertRaises(RetrievalError): normalized_vector(value)

    async def test_shape_and_envelope_rejected(self):
        for body in [dict(data=[vector().tolist()],shape=[1,1024]),response() | {"success":False},response() | {"result":{"shape":[2,1024],"data":[vector().tolist()]}},[],None]:
            provider=self.provider(lambda request: httpx.Response(200,json=body))
            with self.assertRaises(RetrievalError): await provider.embed("query")
            self.sleep.assert_not_awaited()

    async def test_invalid_json_no_retry(self):
        provider=self.provider(lambda request:httpx.Response(200,text='not JSON'))
        with self.assertRaises(RetrievalError): await provider.embed("query")
        self.sleep.assert_not_awaited()

    async def test_timeout_bounded_and_redacted(self):
        count=0
        def handler(request):
            nonlocal count
            count+=1
            raise httpx.ReadTimeout('secret-token',request=request)
        provider=self.provider(handler)
        with self.assertRaises(RetrievalError) as error: await provider.embed("query")
        self.assertEqual(count,3); self.assertEqual(self.sleep.await_count,2)
        self.assertNotIn('secret-token',str(error.exception))

    async def test_network_retry_then_success(self):
        count=0
        def handler(request):
            nonlocal count
            count+=1
            if count==1: raise httpx.ConnectError('secret-token',request=request)
            return httpx.Response(200,json=response())
        await self.provider(handler).embed("query")
        self.assertEqual(count,2)

    async def test_429_retry_after(self):
        count=0
        def handler(request):
            nonlocal count
            count+=1
            return httpx.Response(429,headers={'Retry-After':'2'},json={'errors':[]}) if count==1 else httpx.Response(200,json=response())
        await self.provider(handler).embed('query')
        self.sleep.assert_awaited_once_with(2.)

    async def test_long_retry_after_does_not_retry_early(self):
        provider=self.provider(lambda request:httpx.Response(429,headers={'Retry-After':'120'}))
        with self.assertRaises(RetrievalError): await provider.embed('query')
        self.sleep.assert_not_awaited()

    async def test_retry_after_http_date(self):
        value=format_datetime(datetime.now(timezone.utc)+timedelta(seconds=10),usegmt=True)
        self.assertTrue(8 < CloudflareEmbeddingProvider.retry_after(value) <= 10)
        self.assertIsNone(CloudflareEmbeddingProvider.retry_after('invalid'))

    async def test_5xx_bounded(self):
        provider=self.provider(lambda request:httpx.Response(503,text='secret-token'))
        with self.assertRaises(RetrievalError) as error: await provider.embed('query')
        self.assertEqual(self.sleep.await_count,2)
        self.assertNotIn('secret-token',str(error.exception))

    async def test_auth_quota_client_error_never_retried(self):
        for status,body in [(401,{}),(403,{}),(400,{}),(429,{'errors':[{'code':3036}]})]:
            provider=self.provider(lambda request:httpx.Response(status,json=body))
            with self.assertRaises(RetrievalError): await provider.embed('query')
            self.sleep.assert_not_awaited()

    async def test_redirect_never_accepted(self):
        provider=self.provider(lambda request:httpx.Response(302,headers={'Location':'https://evil.invalid'}))
        with self.assertRaises(RetrievalError): await provider.embed('query')
        self.sleep.assert_not_awaited()

    async def test_mock_exact_fixture_only(self):
        provider=MockEmbeddingProvider({'known':vector()})
        self.assertEqual((await provider.embed('known'))[0],1)
        with self.assertRaises(RetrievalError): await provider.embed('other')

    async def test_no_credentials_and_config_rejected(self):
        for account,token in [('', ''),('x','token'),('a'*32,'')]:
            with self.assertRaises(RetrievalError): CloudflareEmbeddingProvider(account,token)

    async def test_pool_owned_client_closed(self):
        provider=CloudflareEmbeddingProvider('a'*32,'token')
        self.assertFalse(provider.client.is_closed)
        await provider.close()
        self.assertTrue(provider.client.is_closed)

    async def test_literal_research_query_format(self):
        cfg={'query_instruction':'Instruct: instruction\nQuery:'}
        self.assertEqual(format_query('hello',cfg),'Instruct: instruction\nQuery:hello')
        self.assertEqual(format_query(' hello ',cfg),'Instruct: instruction\nQuery: hello ')
        for bad in ['', '   ', 'ắ'*4000]:
            with self.assertRaises(RetrievalError): format_query(bad,cfg)

    async def test_large_finite_vector_normalizes_and_raw_norm_is_reported(self):
        huge = np.full(1024,np.finfo(np.float32).max,dtype=np.float32)
        self.assertAlmostEqual(float(np.linalg.norm(normalized_vector(huge))),1.)
        provider=self.provider(lambda request:httpx.Response(200,json=response((vector()*3).tolist())))
        result=await provider.embed_with_details('query')
        self.assertEqual(result.raw_norm,3.)
        self.assertAlmostEqual(float(np.linalg.norm(result.vector)),1.)


class RetrievalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='phase3-retrieval-')
        self.addCleanup(self.temp.cleanup)
        self.folder=Path(self.temp.name)/'bundle'
        fixture(self.folder)
        self.bundle=load_bundle('local','fixture-v1',local_dir=self.folder)
        self.provider=MockEmbeddingProvider({'fixture query instructionquery':vector(5)})
        self.service=CH05RetrievalService(self.bundle,self.provider)

    async def test_mapping_rank_text_pages_and_images(self):
        result=await self.service.retrieve('query')
        self.assertEqual(len(result.results),10)
        self.assertEqual([r.vector_id for r in result.results],[5,0,1,2,3,4,6,7,8,9])
        hit=result.results[0]
        self.assertEqual(hit.chunk_id,'C0003')  # Permuted mapping, not JSONL row.
        self.assertEqual(hit.text,'Text for C0003')
        self.assertEqual(hit.page_start,5); self.assertEqual(hit.images[0]['page_number'],6)
        self.assertEqual(len({i['image_id'] for i in result.images}),10)
        public=json.dumps([h.public() for h in result.results])
        for secret in ['source_rel_path','object_key','source_ref','fixture/source.json']:
            self.assertNotIn(secret,public)

    async def test_invalid_query_top_k_scope_before_provider(self):
        for query,k,scope in [('',10,'ALL'),('q',0,'ALL'),('q',100,'ALL'),('q',True,'ALL'),('q',10,'BAD')]:
            with self.assertRaises(RetrievalError): await self.service.retrieve(query,k,scope)
        self.assertEqual(self.provider.calls,0)

    async def test_invalid_vector_ids(self):
        bad=type('BadIndex',(),{'ntotal':32,'search':lambda s,q,k:(np.zeros((1,32),np.float32),np.full((1,32),-1,np.int64))})()
        with patch.object(self.bundle,'index',bad),self.assertRaises(RetrievalError):
            self.service.search_vector(vector())

    async def test_missing_or_wrong_chunk_mapping(self):
        original=self.service.mapping
        self.service.mapping=('wrong',)+original[1:]
        with self.assertRaises(RetrievalError): self.service.search_vector(vector())

    async def test_missing_sqlite_chunk(self):
        with self.bundle.store.connect() as conn: self.assertIsNotNone(conn.execute('SELECT 1 FROM chunks').fetchone())
        with patch.object(self.bundle.store,'connect',side_effect=RuntimeError('secret-path')):
            with self.assertRaises(RetrievalError) as error: self.service.search_vector(vector())
        self.assertNotIn('secret-path',str(error.exception))

    async def test_scope_filter_no_out_of_scope_fill(self):
        result=await self.service.retrieve('query',10,'VI_TEXTBOOKS')
        self.assertEqual(result.results,[])

    async def test_small_concurrency_event_loop_and_index_reuse(self):
        native=id(self.bundle.index)
        results=await asyncio.gather(*(self.service.retrieve('query') for _ in range(4)))
        self.assertEqual(len(results),4); self.assertEqual(native,id(self.bundle.index))
        self.assertTrue(all(r.results[0].vector_id==5 for r in results))

    async def test_mock_llm_receives_exact_evidence(self):
        result=await self.service.retrieve('query')
        llm=MockLLMProvider()
        context=llm.prepare('query',result.results,[], 'academic')
        self.assertEqual(context.evidence[0]['text'],'Text for C0003')
        self.assertIn('[MOCK',(await llm.answer(context)).text)

    async def test_compatibility_gate_rejects_mock_or_other_bundle(self):
        report=dict(schema='ch05_embedding_compatibility_v1',live_api_tested=True,preliminary_compatible=True,
            provider='cloudflare',model=MODEL,manifest_sha256=sha256(self.folder/'manifest.json'),
            contract_sha256=contract_sha256(self.bundle.manifest['retrieval']),sample_count=20,cosine_median=.995,top10_overlap_mean=.95)
        validate_compatibility(report,self.bundle,sha256(self.folder/'manifest.json'))
        for change in [dict(live_api_tested=False),dict(cosine_median=.8),dict(top10_overlap_mean=.8),dict(sample_count=1),dict(manifest_sha256='0'*64)]:
            with self.assertRaises(RetrievalError): validate_compatibility(report|change,self.bundle,sha256(self.folder/'manifest.json'))

    async def test_runtime_missing_credentials_and_unverified_gate(self):
        with patch('backend.ch05_runtime.configured_bundle',return_value=self.bundle),patch.multiple(config,
            EMBEDDING_PROVIDER='cloudflare',CF_ACCOUNT_ID='',CF_AI_API_TOKEN='',EMBEDDING_COMPATIBILITY_REPORT='',
            EMBEDDING_COMPATIBILITY_SHA256='',EMBEDDING_DIMENSION=1024,EMBEDDING_MODEL=MODEL,
            RAG_RETRIEVAL_METHOD='CH05',RERANKER_ENABLED=False,LLM_PROVIDER='mock'):
            instance=CH05Runtime()
            await instance.initialize()
            self.assertFalse(instance.ready)
            self.assertEqual(instance.error_code,'EMBEDDING_NOT_CONFIGURED')
            with patch.multiple(config,CF_ACCOUNT_ID='a'*32,CF_AI_API_TOKEN='token'):
                await instance.initialize()
                self.assertFalse(instance.ready)
                self.assertEqual(instance.error_code,'EMBEDDING_COMPATIBILITY_REQUIRED')
                self.assertIsNone(instance.provider)

    async def test_mock_runtime_pinned_fixture_and_production_rejected(self):
        path=Path(self.temp.name)/'fixture.json'
        path.write_text(json.dumps({'manifest_sha256':sha256(self.folder/'manifest.json'),
            'contract_sha256':contract_sha256(self.bundle.manifest['retrieval']),
            'queries':[{'formatted_query':'fixture query instructionquery','vector':vector(5).tolist()}]}))
        with patch('backend.ch05_runtime.configured_bundle',return_value=self.bundle),patch.multiple(config,
            APP_ENV='test',EMBEDDING_PROVIDER='mock',EMBEDDING_MOCK_FIXTURE=str(path),EMBEDDING_DIMENSION=1024,
            EMBEDDING_MODEL=MODEL,RAG_RETRIEVAL_METHOD='CH05',RERANKER_ENABLED=False,LLM_PROVIDER='mock'):
            instance=CH05Runtime(); await instance.initialize()
            self.assertTrue(instance.ready)
            self.assertEqual((await instance.retrieve('query')).results[0].vector_id,5)
            await instance.close(); self.assertFalse(instance.ready)
            with patch.object(config,'APP_ENV','production'):
                await instance.initialize(); self.assertFalse(instance.ready)

    async def test_search_work_does_not_block_event_loop(self):
        import time
        original=self.service.search_vector
        def slow(*args):
            time.sleep(.08)
            return original(*args)
        ticks=0
        async def heartbeat():
            nonlocal ticks
            for _ in range(8):
                await asyncio.sleep(.01); ticks+=1
        with patch.object(self.service,'search_vector',slow):
            await asyncio.gather(self.service.retrieve('query'),heartbeat())
        self.assertEqual(ticks,8)

    async def test_positive_language_and_category_scope(self):
        import sqlite3
        conn=sqlite3.connect(self.folder/'chunk_store.sqlite3')
        conn.execute("UPDATE documents SET category='01_sach',language='vi'")
        conn.commit(); conn.close(); seal(self.folder)
        bundle=load_bundle('local','fixture-v1',local_dir=self.folder)
        service=CH05RetrievalService(bundle,self.provider)
        result=await service.retrieve('query',10,'VI_TEXTBOOKS')
        self.assertEqual(len(result.results),10)


class RuntimeIsolationTests(unittest.TestCase):
    def test_import_app_without_legacy_or_local_model(self):
        code="import sys; import backend.main; assert not any(m in sys.modules for m in ('chromadb','backend.rag_engine','torch','transformers','sentence_transformers'))"
        result=subprocess.run([sys.executable,'-c',code],cwd=config.ROOT_DIR,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)


class ChatCH05Tests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack(); self.addCleanup(self.stack.close)
        self.temp=Path(self.stack.enter_context(tempfile.TemporaryDirectory(prefix='phase3-chat-')))
        folder=self.temp/'bundle'; fixture(folder)
        bundle=load_bundle('local','fixture-v1',local_dir=folder)
        self.bundle=bundle
        self.provider=MockEmbeddingProvider({'fixture query instructionquery':vector(5)})
        self.service=CH05RetrievalService(bundle,self.provider)
        engine=db.make_sqlite_engine('sqlite+pysqlite:///'+str(self.temp/'app.db'))
        self.stack.callback(engine.dispose)
        self.stack.enter_context(patch.object(db,'engine',engine))
        self.stack.enter_context(patch.multiple(runtime,service=self.service,provider=self.provider,ready=True,compatibility='mock_only',error_code=None))
        self.stack.enter_context(patch.object(runtime,'initialize',AsyncMock()))
        self.stack.enter_context(patch.object(runtime,'close',AsyncMock()))
        self.stack.enter_context(patch.multiple(config,REGISTRATION_OPEN=True,REGISTRATION_ALLOWLIST_PATH='',MAX_USERS=100))
        auth_limiter.clear()
        self.client=self.stack.enter_context(TestClient(app))
        self.headers=self.account('TESTPHASE301')

    def account(self,name):
        r=self.client.post('/api/v1/auth/register',json={'user_name':name,'password':'TemporaryTest123!'})
        self.assertEqual(r.status_code,201,r.text)
        r=self.client.post('/api/v1/auth/login',json={'user_name':name,'password':'TemporaryTest123!'})
        return {'Authorization':'Bearer '+r.json()['access_token']}

    def test_json_sse_context_persisted_citations_and_image_contract(self):
        with patch.object(runtime.llm,'prepare',wraps=runtime.llm.prepare) as prepare:
            r=self.client.post('/api/v1/chat/completions',headers=self.headers,json={'message':'query'})
        self.assertEqual(r.status_code,200,r.text)
        result=r.json(); self.assertIn('[MOCK',result['answer'])
        self.assertEqual(result['retrievalMeta']['topK'],10)
        self.assertEqual(result['citations'][0]['chunkId'],'C0003')
        self.assertEqual(prepare.call_args.args[1][0].text,'Text for C0003')
        self.assertTrue(result['relatedImages'][0]['url'].startswith('/api/v1/images/'))
        cid=result['conversationId']
        r=self.client.post('/api/v1/chat/completions/stream',headers=self.headers,json={'message':'query','conversationId':cid})
        self.assertEqual(r.status_code,200,r.text)
        for event in ('status','meta','delta','done'): self.assertIn('event: '+event,r.text)
        saved=self.client.get(f'/api/v1/conversations/{cid}/messages',headers=self.headers).json()['items']
        self.assertEqual(len(saved),4); self.assertEqual(saved[-1]['sources'][0]['chunkId'],'C0003')
        self.assertNotIn('source_rel_path',r.text)

    def test_ownership_auth_and_no_provider_call(self):
        cid=self.client.post('/api/v1/conversations',headers=self.headers,json={}).json()['id']
        other=self.account('TESTPHASE302')
        r=self.client.post('/api/v1/chat/completions/stream',headers=other,json={'message':'query','conversationId':cid})
        self.assertEqual(r.status_code,404,r.text); self.assertEqual(self.provider.calls,0)
        self.assertEqual(self.client.post('/api/v1/chat/completions',json={'message':'query'}).status_code,401)
        self.assertEqual(self.client.get('/api/v1/images/arbitrary/content').status_code,401)
        self.assertEqual(self.client.post('/api/v1/retrieval/search',headers=self.headers,json={'query':'q'}).status_code,403)

    def test_provider_error_no_fallback_and_degraded_readiness(self):
        r=self.client.post('/api/v1/chat/completions',headers=self.headers,json={'message':'unknown'})
        self.assertEqual(r.status_code,422,r.text)
        with patch.multiple(runtime,ready=False,error_code='EMBEDDING_COMPATIBILITY_REQUIRED'):
            self.assertEqual(self.client.get('/api/v1/health/ready').status_code,503)
            r=self.client.post('/api/v1/chat/completions',headers=self.headers,json={'message':'query'})
            self.assertEqual(r.status_code,503,r.text)
            self.assertEqual(r.json()['error']['code'],'EMBEDDING_COMPATIBILITY_REQUIRED')

    def test_authenticated_local_image_id_content_and_integrity(self):
        from backend.routers.images import image_bundle
        root=self.temp/'mineru'
        path=root/'fixture/images/p5.png'
        path.parent.mkdir(parents=True); path.write_bytes(PNG)
        app.dependency_overrides[image_bundle]=lambda:self.bundle
        try:
            with patch.multiple(config,MINERU_DIR=root,APP_ENV='test',RAG_DATA_SOURCE='local'):
                route='/api/v1/images/img_'+f'{5:032x}'+'/content'
                r=self.client.get(route,headers=self.headers)
                self.assertEqual(r.status_code,200,r.text); self.assertEqual(r.content,PNG)
                path.write_bytes(b'corrupt')
                self.assertEqual(self.client.get(route,headers=self.headers).status_code,404)
                self.assertEqual(self.client.get('/api/v1/images/arbitrary/content',headers=self.headers).status_code,404)
        finally:
            app.dependency_overrides.pop(image_bundle,None)


if __name__=='__main__':
    unittest.main()
