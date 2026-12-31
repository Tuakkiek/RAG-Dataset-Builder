"""Feedback, research, export and transactional quotas; all AI is mocked."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch

from sqlalchemy import delete, func, select
from starlette.requests import Request

from backend import config, database as db, research, chat_service
from backend.ch05_runtime import runtime
from backend.embedding_provider import RetrievalError
from backend.llm_provider import GeminiLLMProvider, LLMError
from backend.tests import test_phase1 as phase1

ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/"scripts"))
from export_pilot_research import export


class Phase5Tests(unittest.TestCase):
    setUp=phase1.SQLiteAPITests.setUp
    make_engine=phase1.SQLiteAPITests.make_engine
    cleanup=phase1.SQLiteAPITests.cleanup
    register=phase1.SQLiteAPITests.register
    login=phase1.SQLiteAPITests.login
    account=phase1.SQLiteAPITests.account
    conversation=phase1.SQLiteAPITests.conversation

    def turn(self,headers,cid,stream=False):
        r=self.client.post('/api/v1/chat/completions'+('/stream' if stream else ''),headers=headers,
            json=dict(message='test question',conversationId=cid))
        self.assertEqual(r.status_code,200,r.text)
        if stream:
            events=[json.loads(x.removeprefix('data: ')) for x in r.text.splitlines() if x.startswith('data: ')]
            return next(x for x in reversed(events) if 'assistantMessageId' in x)
        return r.json()

    def user(self,headers):return self.client.get('/api/v1/auth/me',headers=headers).json()['id']

    def count(self,table):
        with db.get_conn() as c:return c.execute(select(func.count()).select_from(table)).scalar_one()

    def test_feedback_crud_reload_owner_and_completed_assistant_only(self):
        a=self.account();cid=self.conversation(a);result=self.turn(a,cid)
        b=self.account('CNTT2311002');mid=result['assistantMessageId'];path=f'/api/v1/messages/{mid}/feedback'
        self.assertEqual(self.client.get(path).status_code,401)
        self.assertEqual(self.client.put(path,headers=b,json=dict(reaction='like')).status_code,404)
        self.assertEqual(self.client.put(f"/api/v1/messages/{result['userMessageId']}/feedback",headers=a,json=dict(reaction='like')).status_code,422)
        for reaction in ['like','dislike']:
            r=self.client.put(path,headers=a,json=dict(reaction=reaction,comment='Useful evidence'))
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['reaction'],reaction)
        self.assertEqual(self.count(db.feedback),1)
        rows=self.client.get(f'/api/v1/conversations/{cid}/messages',headers=a).json()['items']
        self.assertEqual(rows[-1]['feedback']['comment'],'Useful evidence')
        self.assertEqual(rows[-1]['feedback']['reaction'],'dislike')
        self.assertEqual(self.client.delete(path,headers=b).status_code,404)
        self.assertEqual(self.client.delete(path,headers=a).status_code,204)
        self.assertIsNone(self.client.get(path,headers=a).json())

    def test_research_json_sse_atomic_ids_metadata_usage_null_no_secrets(self):
        a=self.account();cid=self.conversation(a)
        self.turn(a,cid);self.turn(a,cid,True)
        with db.get_conn() as conn:logs=conn.execute(select(db.retrieval_logs)).mappings().all()
        self.assertEqual(len(logs),2)
        for row in logs:
            self.assertEqual(row['status'],'complete');self.assertTrue(row['is_mock'])
            self.assertIsNotNone(row['assistant_message_id']);self.assertIsNotNone(row['user_message_id'])
            meta=json.loads(row['metadata_json'])
            self.assertTrue(meta['retrieved_chunk_ids']);self.assertTrue(meta['retrieval_ranks_scores'])
            self.assertEqual(meta['usage'],{});self.assertIsNone(row['usage_cost_usd'])
            self.assertNotIn('test question',row['metadata_json']);self.assertNotIn(a['Authorization'],row['metadata_json'])
        self.assertEqual(self.count(db.chat_leases),0)

    def test_user_daily_and_rate_limits_precede_provider(self):
        a=self.account();cid=self.conversation(a)
        with patch.multiple(config,CHAT_USER_DAILY_LIMIT=1):
            self.turn(a,cid)
            with patch.object(runtime,'retrieve',AsyncMock()) as provider:
                r=self.client.post('/api/v1/chat/completions',headers=a,json=dict(message='blocked',conversationId=cid))
                self.assertEqual(r.status_code,429,r.text);self.assertEqual(r.json()['error']['code'],'USER_DAILY_LIMIT')
                provider.assert_not_awaited()
        used=self.client.get('/api/v1/usage',headers=a).json();self.assertEqual(used['used'],1)
        with patch.multiple(config,CHAT_RATE_LIMIT=1):
            r=self.client.post('/api/v1/chat/completions',headers=a,json=dict(message='blocked',conversationId=cid))
            self.assertEqual(r.status_code,429);self.assertEqual(r.json()['error']['code'],'CHAT_RATE_LIMIT')

    def test_parallel_same_user_one_lease_and_no_quota_overcount(self):
        a=self.account();uid=self.user(a);cids=[self.conversation(a) for _ in range(4)]
        serving=research.identity(runtime)
        def reserve(i):
            try:return research.reserve(uid,cids[i],f'parallel-{i}',serving)
            except RetrievalError as exc:return exc.code
        with ThreadPoolExecutor(max_workers=4) as pool:result=list(pool.map(reserve,range(4)))
        self.assertEqual(sum(x.startswith('parallel-') for x in result),1,result)
        self.assertEqual(self.count(db.chat_leases),1)
        request_id=next(x for x in result if x.startswith('parallel-'))
        research.finish(request_id,'failed',error_code='TEST_FAILURE')
        self.assertEqual(self.count(db.chat_leases),0);self.assertEqual(research.overview(uid)['used'],1)

    def test_parallel_global_concurrency_and_global_daily_cap(self):
        users=[]
        for i in range(3):
            headers=self.account(f'GLOBAL{i}');users.append((self.user(headers),self.conversation(headers)))
        def reserve(i):
            try:return research.reserve(*users[i],f'global-{i}',research.identity(runtime))
            except RetrievalError as exc:return exc.code
        with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(reserve,range(3)))
        self.assertEqual(sum(r.startswith('global-') for r in results),2,results)
        self.assertIn('GLOBAL_CONCURRENCY_LIMIT',results)
        for r in results:
            if r.startswith('global-'):research.finish(r,'cancelled')
        with patch.object(config,'CHAT_GLOBAL_DAILY_LIMIT',2),self.assertRaises(RetrievalError) as error:
            research.reserve(*users[2],'global-blocked',research.identity(runtime))
        self.assertEqual(error.exception.code,'GLOBAL_DAILY_LIMIT')

    def test_budget_mixed_mock_real_and_settlement_unknown_usage(self):
        a=self.account();uid=self.user(a);cid=self.conversation(a)
        serving=research.identity(runtime)|dict(llm_provider='gemini',llm_model='configured-gemini',is_mock=True)
        with patch.multiple(config,CHAT_DAILY_BUDGET_USD='0.03',CHAT_REQUEST_RESERVATION_USD='0.02'):
            research.reserve(uid,cid,'budget1',serving)
            research.finish('budget1','failed',error_code='LLM_UNAVAILABLE')
            with self.assertRaises(RetrievalError) as exc:research.reserve(uid,cid,'budget2',serving)
            self.assertEqual(exc.exception.code,'CHAT_BUDGET_EXHAUSTED')
        with db.get_conn() as c:row=c.execute(select(db.retrieval_logs).where(db.retrieval_logs.c.request_id=='budget1')).mappings().one()
        self.assertEqual(row['accounted_usd'],Decimal('.02'));self.assertIsNone(row['usage_cost_usd'])

    def test_reported_usage_cost_separate_and_retry_reservation_retained(self):
        a=self.account();uid=self.user(a);cid=self.conversation(a)
        serving=research.identity(runtime)|dict(llm_provider='gemini',is_mock=True)
        result=dict(retrievalMeta=dict(usage=dict(prompt_token_count=1000,candidates_token_count=1000),llmAttempts=1))
        with patch.multiple(config,GEMINI_INPUT_USD_PER_MILLION='0.1',GEMINI_OUTPUT_USD_PER_MILLION='0.2'):
            research.reserve(uid,cid,'cost1',serving);research.finish('cost1','complete',result)
            result['retrievalMeta']['llmAttempts']=2
            research.reserve(uid,cid,'cost2',serving);research.finish('cost2','complete',result)
        with db.get_conn() as c:rows=c.execute(select(db.retrieval_logs).order_by(db.retrieval_logs.c.request_id)).mappings().all()
        self.assertEqual(rows[0]['usage_cost_usd'],Decimal('.0003'));self.assertEqual(rows[0]['accounted_usd'],Decimal('.0003'))
        self.assertEqual(rows[1]['accounted_usd'],Decimal('.02'))

    def test_stream_close_releases_lease_logs_cancelled_and_saves_nothing(self):
        a=self.account();uid=self.user(a);cid=self.conversation(a)
        from backend.routers.rag_portal import PortalChatRequest
        request=Request({'type':'http','headers':[]});request.state.request_id='cancelled-stream'
        request.is_disconnected=AsyncMock(return_value=False)
        async def run():
            events=await chat_service.stream(PortalChatRequest(message='hello',conversationId=cid),dict(id=uid),request)
            await anext(events);await anext(events);await events.aclose()
        asyncio.run(run())
        self.assertEqual(self.count(db.chat_leases),0);self.assertEqual(self.count(db.messages),0)
        with db.get_conn() as c:status=c.execute(select(db.retrieval_logs.c.status)).scalar_one()
        self.assertEqual(status,'cancelled')

    def test_transaction_rolls_back_exchange_and_log_when_finalization_fails(self):
        a=self.account();cid=self.conversation(a)
        original=research.finish_on_connection;attempts=[]
        def fail_once(*args,**kwargs):
            attempts.append(True)
            if len(attempts)==1:raise RuntimeError('safe test failure')
            return original(*args,**kwargs)
        with patch('backend.chat_service.research.finish_on_connection',side_effect=fail_once):
            r=self.client.post('/api/v1/chat/completions',headers=a,json=dict(message='hello',conversationId=cid))
        self.assertEqual(r.status_code,503);self.assertEqual(self.count(db.messages),0)
        self.assertEqual(self.count(db.chat_leases),0)

    def test_export_filter_pseudonyms_no_auth_no_mock_by_default(self):
        a=self.account();cid=self.conversation(a);result=self.turn(a,cid)
        self.client.put(f"/api/v1/messages/{result['assistantMessageId']}/feedback",headers=a,json=dict(reaction='like',comment='=UNTRUSTED'))
        root=Path(self.temp);salt=b'synthetic-test-salt-32-bytes-long'
        self.assertEqual(export(root/'live.jsonl',salt)['rows'],0)
        self.assertEqual(export(root/'mock.jsonl',salt,include_mock=True,status='complete',model='mock')['rows'],1)
        data=(root/'mock.jsonl').read_text();row=json.loads(data)
        for secret in ['CNTT2311001','password_hash','token_hash','test question','=UNTRUSTED']:
            self.assertNotIn(secret,data)
        self.assertEqual(len(row['user_pseudonym']),64)
        export(root/'content.csv',salt,format='csv',include_mock=True,include_content=True)
        self.assertIn("'=UNTRUSTED",(root/'content.csv').read_text(encoding='utf-8'))
        self.assertEqual(export(root/'wrong.jsonl',salt,include_mock=True,dataset='other')['rows'],0)

    def test_expired_lease_reconciles_without_refunding_uncertain_usage(self):
        a=self.account();uid=self.user(a);cid=self.conversation(a);now=db.utc_now()
        serving=research.identity(runtime)|dict(llm_provider='gemini',is_mock=True)
        with patch('backend.database.utc_now',return_value=now):research.reserve(uid,cid,'stale',serving)
        with patch('backend.database.utc_now',return_value=now+timedelta(seconds=250)):
            research.reserve(uid,cid,'recovered',serving)
        with db.get_conn() as c:row=c.execute(select(db.retrieval_logs).where(db.retrieval_logs.c.request_id=='stale')).mappings().one()
        self.assertEqual(row['status'],'interrupted');self.assertEqual(row['accounted_usd'],Decimal('.02'))
        self.assertEqual(self.count(db.chat_leases),1)

    def test_custom_gemini_model_endpoint_explicit_and_no_default_switch(self):
        fake=object()
        provider=GeminiLLMProvider('test-key',model='gemini-reviewed-model',client=fake,free_tier_confirmed=True)
        self.assertEqual(provider.model,'gemini-reviewed-model')
        with self.assertRaises(LLMError):GeminiLLMProvider('test-key',client=fake,free_tier_confirmed=True,base_url='https://unverified.invalid')
        provider=GeminiLLMProvider('test-key',client=fake,paid_use_approved=True)
        self.assertEqual(provider.name,'gemini')


if __name__=='__main__':unittest.main()
