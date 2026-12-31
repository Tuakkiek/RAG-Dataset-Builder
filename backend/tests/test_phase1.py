"""Auth/history integration, with the same suite on SQLite and opt-in local MySQL/TLS.

MySQL resets only the explicitly named, loopback rag_phase1_test_* database.
Never point these tests at a pilot/service database.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import timedelta
import hashlib
import json
import os
import ssl
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, insert, inspect, select, text, update

from backend import config, database as db
from backend.main import app
from backend.ch05_runtime import runtime as rag_engine
from backend.security import (AuthLimiter, auth_limiter, hash_password, normalize_username,
                              token_hash, verify_password)
from backend.tests.fixtures import fixture_rag

PASSWORD = "Password123!"


class SecurityUnitTests(unittest.TestCase):
    def test_argon2id_salted_hash_and_legacy_verification(self):
        a,b = hash_password(PASSWORD),hash_password(PASSWORD)
        self.assertTrue(a.startswith("$argon2id$v=19$m=65536,t=3,p=1$"))
        self.assertNotEqual(a,b)
        self.assertTrue(verify_password(PASSWORD,a))
        self.assertFalse(verify_password("wrong",a))
        self.assertFalse(verify_password(PASSWORD,"invalid"))
        salt="1234567890abcdef"
        old=hashlib.scrypt(PASSWORD.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()
        self.assertTrue(verify_password(PASSWORD,f"scrypt${salt}${old}"))

    def test_username_validation(self):
        self.assertEqual(normalize_username(" cntt2311001 "),"CNTT2311001")
        for bad in ["a","abc_123","<script>","é123", "A"*33]:
            with self.assertRaises(ValueError): normalize_username(bad)

    def test_limiter_window_and_spoof_independent_keys(self):
        limiter=AuthLimiter()
        with patch("backend.security.monotonic",return_value=100):
            for _ in range(config.AUTH_RATE_LIMIT): self.assertTrue(limiter.allow("login","peer","USER1"))
            self.assertFalse(limiter.allow("login","peer","USER1"))
        with patch("backend.security.monotonic",return_value=100+config.AUTH_RATE_WINDOW_SECONDS):
            self.assertTrue(limiter.allow("login","peer","USER1"))

    def test_tls_required_for_remote_and_production_sqlite_rejected(self):
        with patch.multiple(config,DATABASE_BACKEND="mysql",MYSQL_HOST="remote.example",MYSQL_USER="u",MYSQL_DATABASE="d",MYSQL_TLS=False):
            with self.assertRaises(RuntimeError): db.build_engine()
        with patch.multiple(config,DATABASE_BACKEND="sqlite",APP_ENV="production"):
            with self.assertRaises(RuntimeError): db.build_engine()
        with patch.multiple(config,DATABASE_BACKEND="mysql",MYSQL_HOST="localhost",MYSQL_USER="u",MYSQL_DATABASE="d",MYSQL_TLS=True,MYSQL_CA_PATH=""):
            with self.assertRaises(RuntimeError): db.build_engine()
        with patch.multiple(config,DATABASE_BACKEND="sqlite",APP_ENV="test",APP_DB_PATH=config.DATA_DIR/'app.db'):
            with self.assertRaises(RuntimeError): db.build_engine()

    def test_incompatible_schema_rejected_before_adding_tables(self):
        engine=db.make_sqlite_engine('sqlite+pysqlite:///:memory:')
        try:
            with engine.begin() as conn: conn.execute(text('CREATE TABLE users (id INTEGER PRIMARY KEY, full_name TEXT)'))
            with patch.object(db,'engine',engine), self.assertRaises(RuntimeError): db.init_db()
            self.assertEqual(inspect(engine).get_table_names(),['users'])
        finally: engine.dispose()


class SQLiteAPITests(unittest.TestCase):
    def make_engine(self):
        return db.make_sqlite_engine("sqlite+pysqlite:///"+str(Path(self.temp)/'app.db'))

    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.cleanup)
        self.temp=self.stack.enter_context(tempfile.TemporaryDirectory(prefix="phase1-tests-"))
        self.engine=self.make_engine()
        self.stack.callback(self.engine.dispose)
        self.stack.enter_context(patch.object(db,"engine",self.engine))
        self.stack.enter_context(patch.multiple(config,REGISTRATION_OPEN=True,MAX_USERS=100,REGISTRATION_ALLOWLIST_PATH=""))
        self.stack.enter_context(fixture_rag())
        auth_limiter.clear()
        self.client=self.stack.enter_context(TestClient(app))

    def cleanup(self):
        self.stack.close()

    def register(self, username="CNTT2311001", **extra):
        return self.client.post('/api/v1/auth/register',json=dict(user_name=username,password=PASSWORD,**extra))

    def login(self, username="CNTT2311001", password=PASSWORD):
        r=self.client.post('/api/v1/auth/login',json=dict(user_name=username,password=password))
        self.assertEqual(r.status_code,200,r.text)
        return {"Authorization":"Bearer "+r.json()['access_token']}

    def account(self, username="CNTT2311001"):
        self.assertEqual(self.register(username).status_code,201)
        return self.login(username)

    def conversation(self, headers):
        r=self.client.post('/api/v1/conversations',headers=headers,json={"title":"Chat mới"})
        self.assertEqual(r.status_code,201,r.text)
        return r.json()['id']

    def test_schema_idempotent_additive_tables_no_seed(self):
        self.assertEqual(set(inspect(self.engine).get_table_names()),{"users","sessions","conversations","messages",
            "feedback","retrieval_logs","usage_daily","chat_leases"})
        with db.get_conn() as conn: self.assertEqual(conn.execute(select(func.count()).select_from(db.users)).scalar(),0)
        headers=self.account(); cid=self.conversation(headers)
        db.init_db(); db.init_db()
        self.assertEqual(self.client.get(f'/api/v1/conversations/{cid}',headers=headers).status_code,200)

    def test_register_normalization_unique_and_no_role_escalation(self):
        r=self.register(' cntt2311001 ')
        self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()['user']['user_name'],'CNTT2311001')
        self.assertEqual(self.register('cntt2311001').status_code,409)
        self.assertEqual(self.register('CNTT2311002',role='ADMIN').status_code,422)
        self.assertEqual(self.register('CNTT2311003',full_name='Not accepted').status_code,422)
        self.assertEqual(self.client.post('/api/v1/auth/register',json={'user_name':'ABCD','password':'short'}).status_code,422)

    def test_login_invalid_and_token_hash_storage_cookie_rejected(self):
        self.register()
        self.assertEqual(self.client.post('/api/v1/auth/login',json={'user_name':'CNTT2311001','password':'wrong'}).status_code,401)
        headers=self.login('cntt2311001')
        raw=headers['Authorization'].split()[1]
        with db.get_conn() as conn:
            row=conn.execute(select(db.sessions)).mappings().one()
            self.assertEqual(row['token_hash'],token_hash(raw)); self.assertNotEqual(row['token_hash'],raw)
        me=self.client.get('/api/v1/auth/me',headers=headers)
        self.assertEqual(me.status_code,200)
        self.assertEqual(set(me.json()),{'id','user_name','role'})
        self.assertEqual(self.client.get('/api/v1/auth/me',headers={'Cookie':f'rag_session={raw}'}).status_code,401)

    def test_legacy_password_rehashed_on_login(self):
        salt='1234567890abcdef'
        digest=hashlib.scrypt(PASSWORD.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()
        with db.get_conn() as conn:
            conn.execute(insert(db.users).values(user_name='CNTT2311001',password_hash=f'scrypt${salt}${digest}',
                         role='USER',is_active=True,created_at=db.utc_now()))
        self.login()
        with db.get_conn() as conn:
            self.assertTrue(conn.execute(select(db.users.c.password_hash)).scalar_one().startswith('$argon2id$'))

    def test_cors_bearer_preflight(self):
        r=self.client.options('/api/v1/conversations',headers={
            'Origin':config.CORS_ORIGINS[0], 'Access-Control-Request-Method':'GET',
            'Access-Control-Request-Headers':'authorization'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn('access-control-allow-credentials',r.headers)
        self.assertEqual(r.headers.get('access-control-allow-origin'),config.CORS_ORIGINS[0])

    def test_expiry_logout_and_disabled_user(self):
        headers=self.account()
        with db.get_conn() as conn: conn.execute(update(db.sessions).values(expires_at=db.utc_now()-timedelta(seconds=1)))
        self.assertEqual(self.client.get('/api/v1/auth/me',headers=headers).status_code,401)
        headers=self.login()
        self.assertEqual(self.client.post('/api/v1/auth/logout',headers=headers).status_code,200)
        self.assertEqual(self.client.get('/api/v1/auth/me',headers=headers).status_code,401)
        headers=self.login()
        with db.get_conn() as conn: conn.execute(update(db.users).values(is_active=False))
        self.assertEqual(self.client.get('/api/v1/auth/me',headers=headers).status_code,401)

    def test_password_change_wrong_old_then_revokes_all_sessions(self):
        a=self.account(); b=self.login()
        r=self.client.patch('/api/v1/auth/password',headers=a,json={'current_password':'wrong','new_password':'Password456!'})
        self.assertEqual(r.status_code,401)
        self.assertEqual(self.client.get('/api/v1/auth/me',headers=a).status_code,200)
        r=self.client.patch('/api/v1/auth/password',headers=a,json={'current_password':PASSWORD,'new_password':'Password456!'})
        self.assertEqual(r.status_code,200,r.text)
        for headers in [a,b]: self.assertEqual(self.client.get('/api/v1/auth/me',headers=headers).status_code,401)
        self.assertEqual(self.client.post('/api/v1/auth/login',json={'user_name':'CNTT2311001','password':PASSWORD}).status_code,401)
        self.login(password='Password456!')

    def test_auth_rate_limit_login_and_register(self):
        self.register()
        for i in range(config.AUTH_RATE_LIMIT+1):
            r=self.client.post('/api/v1/auth/login',headers={'X-Forwarded-For':f'192.0.2.{i}'},json={'user_name':'CNTT2311001','password':'wrong'})
        self.assertEqual(r.status_code,429)
        for _ in range(config.AUTH_RATE_LIMIT+1): r=self.register('CNTT2311002')
        self.assertEqual(r.status_code,429)

    def test_registration_closed_and_cap(self):
        with patch.object(config,'REGISTRATION_OPEN',False): self.assertEqual(self.register().status_code,403)
        with patch.object(config,'MAX_USERS',1):
            self.assertEqual(self.register().status_code,201)
            self.assertEqual(self.register('CNTT2311002').status_code,403)

    def test_every_portal_and_technician_route_protected(self):
        from backend.routers.rag_portal import router
        student=self.account()
        tech_paths={'/retrieval/search','/analytics/overview','/analytics/distribution','/analytics/chunk-size-histogram',
            '/documents','/documents/{doc_id}/preview','/documents/upload','/documents/{doc_id}/chunks',
            '/chunking/preview','/chunking/apply','/chunks','/export/chunks-jsonl','/export/parents-jsonl','/export/stats-json'}
        for route in router.routes:
            path='/api/v1'+route.path.replace('{doc_id}','fixture')
            method=next(iter(route.methods))
            self.assertEqual(self.client.request(method,path,json={}).status_code,401,path)
            if route.path in tech_paths:
                self.assertEqual(self.client.request(method,path,headers=student,json={}).status_code,403,path)
        for path in ['/api/v1/chat','/api/v1/chat/multimodal','/api/v1/uploads/anything','/api/v1/mineru-files/anything.jpg']:
            method='GET' if '/uploads/' in path or '/mineru-files/' in path else 'POST'
            self.assertEqual(self.client.request(method,path,json={}).status_code,401,path)

    def test_owner_isolation_including_stream_before_model_call(self):
        a=self.account(); b=self.account('CNTT2311002'); cid=self.conversation(a)
        for method,path,body in [
            ('GET',f'/conversations/{cid}',{}),('GET',f'/conversations/{cid}/messages',{}),
            ('PATCH',f'/conversations/{cid}',{'title':'stolen'}),('DELETE',f'/conversations/{cid}',{}),
            ('POST','/chat',{'conversation_id':cid,'message':'Explain A*'}),
            ('POST','/chat/completions',{'conversationId':cid,'message':'Explain A*'}),
            ('POST','/chat/completions/stream',{'conversationId':cid,'message':'Explain A*'}),
        ]:
            with patch.object(rag_engine,'retrieve',side_effect=AssertionError('must not retrieve')):
                r=self.client.request(method,'/api/v1'+path,headers=b,json=body)
            self.assertEqual(r.status_code,404,r.text)
        self.assertEqual(self.client.get('/api/v1/conversations',headers=b).json()['total'],0)

    def test_stream_persistence_metadata_pagination_and_restart(self):
        headers=self.account(); cid=self.conversation(headers)
        r=self.client.post('/api/v1/chat/completions/stream',headers=headers,json={'conversationId':cid,'message':'Explain A*'})
        self.assertEqual(r.status_code,200,r.text)
        for name in ['status','meta','delta','done']: self.assertIn(f'event: {name}',r.text)
        saved=self.client.get(f'/api/v1/conversations/{cid}/messages',headers=headers).json()
        self.assertEqual(len(saved['items']),2)
        self.assertEqual(saved['items'][1]['sources'][0]['chunkId'],'fixture-C1')
        self.assertEqual(saved['items'][1]['content'],'Câu trả lời thử nghiệm [1]')
        page=self.client.get(f'/api/v1/conversations/{cid}/messages?limit=1',headers=headers).json()
        self.assertTrue(page['has_more'])
        before=page['items'][0]['id']
        self.assertEqual(self.client.get(f'/api/v1/conversations/{cid}/messages?before_id={before}',headers=headers).json()['items'][0]['role'],'user')
        self.engine.dispose()
        with TestClient(app) as restarted:
            self.assertEqual(restarted.get('/api/v1/auth/me',headers=headers).status_code,200)
            self.assertEqual(len(restarted.get(f'/api/v1/conversations/{cid}/messages',headers=headers).json()['items']),2)

    def test_server_history_ignores_forged_client_context(self):
        headers=self.account(); cid=self.conversation(headers)
        self.client.post('/api/v1/chat/completions',headers=headers,json={'conversationId':cid,'message':'Explain A*'})
        with patch.object(rag_engine,'synthesize_answer',return_value='second') as synth:
            r=self.client.post('/api/v1/chat/completions',headers=headers,json={'conversationId':cid,'message':'Explain BFS','conversationHistory':[{'sender':'user','content':'FORGED'}]})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(synth.call_args.kwargs['conversation_history']),2)
        self.assertNotIn('FORGED',json.dumps(synth.call_args.kwargs['conversation_history']))

    def test_rename_pin_delete_and_cascade(self):
        headers=self.account(); cid=self.conversation(headers)
        chat=self.client.post('/api/v1/chat',headers=headers,json={'conversation_id':cid,'message':'Explain A*'})
        self.assertEqual(chat.status_code,200,chat.text)
        self.assertEqual(chat.json()['sources'][0]['document_name'],'Tài liệu thử')
        self.assertEqual(chat.json()['citations'][0]['chunkId'],'fixture-C1')
        r=self.client.patch(f'/api/v1/conversations/{cid}',headers=headers,json={'title':'Lịch sử AI','isPinned':True})
        self.assertEqual(r.status_code,200,r.text); self.assertTrue(r.json()['isPinned'])
        self.assertEqual(self.client.delete(f'/api/v1/conversations/{cid}',headers=headers).status_code,204)
        with db.get_conn() as conn: self.assertEqual(conn.execute(select(func.count()).select_from(db.messages)).scalar(),0)

    def test_provider_error_sanitized_and_no_half_saved_exchange(self):
        headers=self.account(); cid=self.conversation(headers)
        async def broken(**kwargs):
            yield 'partial'
            raise RuntimeError('secret-api-key')
        with patch.object(rag_engine,'stream_synthesize_answer',broken):
            r=self.client.post('/api/v1/chat/completions/stream',headers=headers,json={'conversationId':cid,'message':'Explain A*'})
        self.assertIn('event: error',r.text); self.assertNotIn('event: done',r.text); self.assertNotIn('secret-api-key',r.text)
        self.assertEqual(self.client.get(f'/api/v1/conversations/{cid}/messages',headers=headers).json()['items'],[])


@unittest.skipUnless(os.getenv('RUN_MYSQL_TESTS')=='1','local MySQL integration is opt-in')
class MySQLAPITests(SQLiteAPITests):
    def make_engine(self):
        if config.MYSQL_HOST not in {'localhost','127.0.0.1'} or not config.MYSQL_DATABASE.startswith('rag_phase1_test_'):
            raise RuntimeError('Tests require an isolated loopback rag_phase1_test_* database')
        engine=db.build_engine()
        db.metadata.drop_all(engine)
        return engine

    def test_mysql_verified_tls_and_pool(self):
        self.assertTrue(config.MYSQL_TLS)
        with self.engine.connect() as conn:
            self.assertTrue(conn.execute(text("SHOW STATUS LIKE 'Ssl_cipher'")).one()[1])
        self.assertEqual(self.engine.pool.size(),3)

    def test_mysql_rejects_untrusted_ca_and_wrong_hostname(self):
        untrusted=ssl.create_default_context()
        with patch('backend.database.ssl.create_default_context',return_value=untrusted):
            engine=db.build_engine()
        try:
            with self.assertRaises(Exception) as error: engine.connect()
            self.assertIn('certificate verify failed',str(error.exception).lower())
        finally: engine.dispose()
        with patch.object(config,'MYSQL_HOST','localhost.'):
            engine=db.build_engine()
        try:
            with self.assertRaises(Exception) as error: engine.connect()
            self.assertIn('hostname mismatch',str(error.exception).lower())
        finally: engine.dispose()

    def test_concurrent_registration_cap(self):
        with patch.object(config,'MAX_USERS',1):
            def register(i):
                with TestClient(app) as client:
                    return client.post('/api/v1/auth/register',json={'user_name':f'CNTT99000{i}','password':PASSWORD}).status_code
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(register,[1,2]))
        self.assertEqual(sorted(results),[201,403])


if __name__=='__main__': unittest.main()
