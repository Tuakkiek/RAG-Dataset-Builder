"""Production rejection, fixed pilot accounting and deployment input safety; no cloud traffic."""
import asyncio
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import zipfile

from sqlalchemy import select
from backend import config, database as db, pilot_window, production, research
from backend.ch05_runtime import runtime
from backend.embedding_provider import RetrievalError
from backend.tests import test_phase5 as phase5
from deploy.vps import ops


class PilotPeriodTests(unittest.TestCase):
    setUp=phase5.Phase5Tests.setUp;cleanup=phase5.Phase5Tests.cleanup
    make_engine=phase5.Phase5Tests.make_engine;register=phase5.Phase5Tests.register
    login=phase5.Phase5Tests.login;account=phase5.Phase5Tests.account
    conversation=phase5.Phase5Tests.conversation;turn=phase5.Phase5Tests.turn
    user=phase5.Phase5Tests.user

    def test_cross_midnight_keeps_quota_and_budget_across_restart(self):
        a=self.account();uid=self.user(a);cid=self.conversation(a)
        with patch.multiple(config,PILOT_START_AT='2026-12-04T23:00:00Z',PILOT_END_AT='2026-12-05T23:00:00Z',
            CHAT_USER_DAILY_LIMIT=1,PILOT_CHAT_ENABLED=True):
            with patch.object(db,'utc_now',return_value=datetime(2026,12,4,23,50)):
                self.turn(a,cid)
            with patch.object(db,'utc_now',return_value=datetime(2026,12,5,0,10)),patch.object(runtime,'retrieve',AsyncMock()) as retrieve:
                r=self.client.post('/api/v1/chat/completions',headers=a,json=dict(message='denied',conversationId=cid))
                self.assertEqual(r.status_code,429,r.text);retrieve.assert_not_awaited()
                self.assertEqual(research.overview(uid)['used'],1)
                self.assertEqual(research.overview(uid)['usageDay'],'2026-12-04')
            with db.get_conn() as c:
                rows=c.execute(select(db.usage_daily)).mappings().all()
                self.assertEqual(len(rows),2);self.assertTrue(all(str(x['usage_day'])=='2026-12-04' for x in rows))

    def test_closed_end_and_operator_marker_precede_provider(self):
        a=self.account();cid=self.conversation(a)
        marker=Path(self.temp)/'CLOSED'
        with patch.multiple(config,PILOT_START_AT='2026-12-04T23:00:00Z',PILOT_END_AT='2026-12-05T23:00:00Z',
                            PILOT_CHAT_ENABLED=True,PILOT_CLOSED_FILE=str(marker)),patch.object(runtime,'retrieve',AsyncMock()) as retrieve:
            for now in [datetime(2026,12,4,22),datetime(2026,12,5,23)]:
                with patch.object(db,'utc_now',return_value=now):
                    r=self.client.post('/api/v1/chat/completions',headers=a,json=dict(message='closed',conversationId=cid))
                    self.assertEqual(r.status_code,503,r.text);self.assertEqual(r.json()['error']['code'],'PILOT_CLOSED')
            marker.touch()
            with patch.object(db,'utc_now',return_value=datetime(2026,12,5,10)):
                r=self.client.post('/api/v1/chat/completions',headers=a,json=dict(message='closed',conversationId=cid))
                self.assertEqual(r.status_code,503)
            retrieve.assert_not_awaited()

    def test_failed_live_reservation_not_refunded_or_reset_at_midnight(self):
        a=self.account();uid=self.user(a);cid=self.conversation(a)
        serving=dict(research.identity(runtime),llm_provider='gemini')
        with patch.multiple(config,PILOT_START_AT='2026-12-04T23:00:00Z',PILOT_END_AT='2026-12-05T23:00:00Z',
            CHAT_DAILY_BUDGET_USD='0.02',CHAT_REQUEST_RESERVATION_USD='0.02',PILOT_CHAT_ENABLED=True):
            with patch.object(db,'utc_now',return_value=datetime(2026,12,4,23,50)):
                research.reserve(uid,cid,'period-failed-live',serving)
                research.finish('period-failed-live','failed',error_code='TEST_UNKNOWN_USAGE')
            with patch.object(db,'utc_now',return_value=datetime(2026,12,5,0,10)),self.assertRaises(RetrievalError) as caught:
                research.reserve(uid,cid,'period-over-budget',serving)
            self.assertEqual(caught.exception.code,'CHAT_BUDGET_EXHAUSTED')

    def test_production_mock_rejected_before_provider_and_health_is_minimal(self):
        a=self.account();cid=self.conversation(a)
        with patch.object(config,'APP_ENV','production'),patch.object(runtime,'retrieve',AsyncMock()) as retrieve:
            r=self.client.post('/api/v1/chat/completions',headers=a,json=dict(message='denied',conversationId=cid))
            self.assertEqual(r.status_code,503);retrieve.assert_not_awaited()
            r=self.client.get('/api/v1/health/ready')
            self.assertEqual(r.status_code,503);self.assertEqual(r.json(),{'status':'unavailable'})
            self.assertEqual(self.client.get('/api/v1/health/live').status_code,200)
            self.assertEqual(set(self.client.get('/').json()),{'service','health'})


class ProductionTests(unittest.TestCase):
    def valid(self,folder):
        ca=folder/'ca.pem';ca.touch()
        return dict(APP_ENV='production',DATABASE_BACKEND='mysql',MYSQL_TLS=True,MYSQL_HOST='mysql.example.com',
            MYSQL_USER='fixture',MYSQL_PASSWORD='test',MYSQL_DATABASE='fixture',MYSQL_CA_PATH=str(ca),
            EMBEDDING_PROVIDER='openrouter',EMBEDDING_MODEL='qwen/qwen3-embedding-4b',EMBEDDING_DIMENSION=2560,
            OPENROUTER_API_KEY='fixture',OPENROUTER_PAID_ENABLED=True,LLM_PROVIDER='gemini',GEMINI_API_KEY='fixture',
            GEMINI_ENDPOINT_VERIFIED=True,GEMINI_PAID_USE_APPROVED=True,RAG_DATA_SOURCE='local',RAG_IMAGE_SOURCE='r2',
            RAG_MANIFEST_SHA256='a'*64,RAG_LOCAL_BUNDLE_DIR=str(folder),R2_ACCOUNT_ID='fixture',
            R2_ACCESS_KEY_ID='fixture',R2_SECRET_ACCESS_KEY='fixture',R2_UPLOAD_ACCESS_KEY_ID='',R2_UPLOAD_SECRET_ACCESS_KEY='',
            CORS_ORIGINS=['https://pilot.example.com'],PILOT_START_AT='2026-12-05T00:00:00Z',PILOT_END_AT='2026-12-06T00:00:00Z')

    def test_production_config_each_critical_gate_rejects(self):
        with tempfile.TemporaryDirectory() as name:
            values=self.valid(Path(name))
            with patch.dict(os.environ,{key:'configured' for key in production.LIMITS}),patch.multiple(config,**values):
                production.configuration()
                cases=dict(OPENROUTER_API_KEY='',GEMINI_API_KEY='',MYSQL_TLS=False,MYSQL_CA_PATH='',
                    EMBEDDING_DIMENSION=1024,EMBEDDING_MODEL='other',LLM_PROVIDER='mock',EMBEDDING_PROVIDER='mock',
                    GEMINI_ENDPOINT_VERIFIED=False,RAG_IMAGE_SOURCE='local',RAG_DATA_SOURCE='r2',
                    R2_SECRET_ACCESS_KEY='',R2_UPLOAD_SECRET_ACCESS_KEY='writer',CHAT_GLOBAL_MAX_CONCURRENT=100,
                    CHAT_GLOBAL_DAILY_LIMIT=501,CHAT_DAILY_BUDGET_USD='NaN',CORS_ORIGINS=['*'],PILOT_END_AT='2026-12-07T00:00:00Z')
                for key,value in cases.items():
                    with self.subTest(key=key),patch.object(config,key,value),self.assertRaises((RetrievalError,ValueError)):
                        production.configuration()
                with patch.dict(os.environ,{},clear=True),self.assertRaises(RetrievalError):production.configuration()

    def test_invalid_window_and_timezone_rejected(self):
        for start,end in [('2026-12-05','2026-12-06'),('bad','bad'),('2026-12-06T00:00:00Z','2026-12-05T00:00:00Z')]:
            with patch.multiple(config,PILOT_START_AT=start,PILOT_END_AT=end),self.assertRaises(ValueError):pilot_window.bounds()

    def test_fixture_bundle_never_unlocks_production(self):
        with self.assertRaises(RetrievalError):production.evidence(SimpleNamespace(manifest={'fixture':True}))

    def test_gemini_evidence_binds_model_endpoint_manifest_and_live_vision(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);gate=folder/'gate.json';report=folder/'gemini.json'
            gate.write_text('{}');manifest=folder/'manifest.json';manifest.write_text('{}')
            binding=dict(model=config.LLM_MODEL,base_url=config.GEMINI_API_BASE_URL,api_version=config.GEMINI_API_VERSION,
                manifest_sha256=config.RAG_MANIFEST_SHA256,compatibility_sha256=ops.digest(gate))
            doc=dict(schema='phase5_smoke_v1',status='pass',end_to_end_live_validated=True,live_ai_tested=True,
                     vision_requests=1,production_binding=binding)
            bundle=SimpleNamespace(directory=folder,manifest={'embedding_provenance':{'execution_mode':'live'}})
            with patch.multiple(config,EMBEDDING_COMPATIBILITY_REPORT=str(gate),EMBEDDING_COMPATIBILITY_SHA256=ops.digest(gate),
                GEMINI_LIVE_VALIDATION_REPORT=str(report)),patch('backend.ch05_runtime.validate_compatibility'):
                for field,value in [('status','pass'),('live_ai_tested',False),('vision_requests',0),('production_binding',{})]:
                    current=dict(doc);current[field]=value;report.write_text(json.dumps(current))
                    with patch.object(config,'GEMINI_LIVE_VALIDATION_SHA256',ops.digest(report)):
                        if field=='status':production.evidence(bundle)
                        else:
                            with self.assertRaises(RetrievalError):production.evidence(bundle)
                with patch.object(config,'GEMINI_LIVE_VALIDATION_SHA256','0'*64),self.assertRaises(RetrievalError):production.evidence(bundle)


class DeploymentInputTests(unittest.TestCase):
    def test_env_no_execution_interpolation_or_unreviewed_keys(self):
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)/'env'
            path.write_text('MYSQL_PASSWORD="literal$(`echo no`)#value"\n')
            self.assertEqual(ops.read_env(path)['MYSQL_PASSWORD'],'literal$(`echo no`)#value')
            for value in ['export MYSQL_PASSWORD=x','PYTHONPATH=/evil','MYSQL_PASSWORD=a\\b','MYSQL_PASSWORD=a\nMYSQL_PASSWORD=b']:
                path.write_text(value)
                with self.assertRaises(ValueError):ops.read_env(path)

    def test_archive_traversal_duplicate_and_sha_fail_without_extracting(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);archive=folder/'bad.zip'
            with zipfile.ZipFile(archive,'w') as z:z.writestr('../outside','bad')
            with self.assertRaises(ValueError):ops.unpack(archive,ops.digest(archive),folder/'app')
            self.assertFalse((folder/'app').exists());self.assertFalse((folder.parent/'outside').exists())
            with self.assertRaises(ValueError):ops.unpack(archive,'0'*64,folder/'app')

    def test_package_allowlist_excludes_private_env_research_and_tests(self):
        paths=[p.relative_to(ops.ROOT).as_posix() for p in ops.source_files(ops.ROOT)]
        self.assertTrue(paths)
        for p in paths:
            self.assertFalse(p.startswith(('data/','artifacts/','reports/','configs/','backend/tests/')))
            self.assertNotIn(p,['backend/.env','.env'])

    def test_deploy_and_rollback_cannot_reset_pilot_period_or_raise_budget(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);old=folder/'old';new=folder/'new'
            values=ops.read_env(ops.ROOT/'deploy/vps/backend.env.example')
            values.update(PILOT_START_AT='2026-12-05T00:00:00Z',PILOT_END_AT='2026-12-06T00:00:00Z')
            def write(path,items):path.write_text(''.join(f'{k}={v}\n' for k,v in items.items()))
            write(old,values);write(new,values);ops.policy(old,new)
            for key,value in [('CHAT_USAGE_NAMESPACE','new'),('PILOT_START_AT','new'),('CHAT_DAILY_BUDGET_USD','11')]:
                write(new,dict(values,**{key:value}))
                with self.assertRaises(ValueError):ops.policy(old,new)
