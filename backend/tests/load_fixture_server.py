"""Loopback-only benchmark worker. Never packaged or enabled in production."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))


def resource_snapshot():
    from inspect_pilot_bundle import peak_rss_bytes
    if sys.platform=='win32':
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD)]+[(k,ctypes.c_size_t) for k in
                ['peak','rss','a','b','c','d','e','f']]
        c=Counters();c.cb=ctypes.sizeof(c)
        handle=ctypes.windll.kernel32.GetCurrentProcess;handle.restype=wintypes.HANDLE
        fn=ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
        if not fn(handle(),ctypes.byref(c),c.cb):raise RuntimeError('RESOURCE_MEASURE_FAILED')
        rss=c.rss
    else:
        rss=int(Path('/proc/self/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')
    return dict(rss_bytes=rss,peak_rss_bytes=peak_rss_bytes(),process_cpu_seconds=time.process_time())


def main():
    p=argparse.ArgumentParser();p.add_argument('--folder',required=True);p.add_argument('--port',type=int,required=True)
    p.add_argument('--users',type=int,required=True);p.add_argument('--latency',type=float,default=1)
    p.add_argument('--bundle-mode',choices=['fixture','baseline'],default='fixture');a=p.parse_args()
    folder=Path(a.folder).resolve()
    if not folder.is_relative_to(ROOT/'tmp/pilot-phase6a') or not 1<=a.users<=100 or not 0<=a.latency<=30:raise ValueError('FIXTURE_ONLY')
    os.environ.update(APP_ENV='test',DATABASE_BACKEND='sqlite',APP_DB_PATH=str(folder/'fixture.db'),
        RAG_ENV_FILE=str(folder/'no-private-env'),LLM_PROVIDER='mock',EMBEDDING_PROVIDER='mock',
        RAG_DATA_SOURCE='local',RAG_IMAGE_SOURCE='local',CHAT_USAGE_NAMESPACE=folder.name,
        PILOT_START_AT='',PILOT_END_AT='',PILOT_CLOSED_FILE='',PILOT_CHAT_ENABLED='true',
        CHAT_USER_DAILY_LIMIT='5',CHAT_GLOBAL_DAILY_LIMIT='500',CHAT_USER_MAX_CONCURRENT='1',
        CHAT_GLOBAL_MAX_CONCURRENT='2',CHAT_RATE_LIMIT='5',CHAT_RATE_WINDOW_SECONDS='60',
        CHAT_DAILY_BUDGET_USD='10',CHAT_REQUEST_RESERVATION_USD='0.02',MAX_USERS='100')
    from backend.tests.test_phase4 import vision_bundle
    from backend.ch05_runtime import contract_sha256
    from backend.pilot_bundle import sha256
    from backend.embedding_provider import format_query
    if a.bundle_mode=='fixture':
        bundle=folder/'toy-bundle';mineru=folder/'mineru';vision_bundle(bundle,mineru,2560)
        manifest=json.loads((bundle/'manifest.json').read_text())
        queries=['Explain the evidence','Describe this image diagram']
        records=[dict(query=q,formatted_query=format_query(q,manifest['retrieval']),vector=[1.]+[0.]*2559) for q in queries]
        f=folder/'mock.json';f.write_text(json.dumps(dict(manifest_sha256=sha256(bundle/'manifest.json'),
            contract_sha256=contract_sha256(manifest['retrieval']),queries=records)))
        os.environ.update(RAG_LOCAL_BUNDLE_DIR=str(bundle),RAG_DATASET_VERSION=manifest['dataset_version'],
            RAG_MANIFEST_SHA256=sha256(bundle/'manifest.json'),EMBEDDING_DIMENSION='2560',
            EMBEDDING_MODEL='qwen/qwen3-embedding-4b',EMBEDDING_MOCK_FIXTURE=str(f))
    else:
        bundle=ROOT/'artifacts/pilot/ch05-pilot-20261204-v1';mineru=ROOT/'data/mineru'
        f=ROOT/'tmp/pilot-phase3/offline-stratified/mock_fixture.json'
        manifest=json.loads((bundle/'manifest.json').read_text())
        from backend.context_builder import needs_vision
        records=json.loads(f.read_text(encoding='utf-8'))['queries']
        queries=[next(r['query'] for r in records if not needs_vision(r['query'])),next(r['query'] for r in records if needs_vision(r['query']))]
        os.environ.update(RAG_LOCAL_BUNDLE_DIR=str(bundle),RAG_DATASET_VERSION=manifest['dataset_version'],
            RAG_MANIFEST_SHA256=sha256(bundle/'manifest.json'),EMBEDDING_DIMENSION='1024',
            EMBEDDING_MODEL='@cf/qwen/qwen3-embedding-0.6b',EMBEDDING_MOCK_FIXTURE=str(f))
    # config may have been imported by fixture construction; apply only known test settings explicitly.
    from backend import config,database as db
    for key,value in os.environ.items():
        if hasattr(config,key):
            old=getattr(config,key)
            if isinstance(old,bool):value=value.lower()=='true'
            elif isinstance(old,int):value=int(value)
            elif isinstance(old,float):value=float(value)
            elif isinstance(old,Path):value=Path(value)
            elif not isinstance(old,str):continue
            setattr(config,key,value)
    config.MINERU_DIR=mineru
    from backend.main import app
    from backend.ch05_runtime import runtime
    from backend.llm_provider import MockLLMProvider
    from backend.security import hash_password,create_session
    from sqlalchemy import insert
    state=dict(active_generations=0,max_active_generations=0,vision_generations=0,startup_ms=None)
    class DelayedMock(MockLLMProvider):
        async def answer(self,context):
            state['active_generations']+=1
            state['max_active_generations']=max(state['max_active_generations'],state['active_generations'])
            state['vision_generations']+=int(bool(context.vision))
            try:
                await asyncio.sleep(a.latency)
                return await super().answer(context)
            finally:state['active_generations']-=1
    initialize=runtime.initialize
    async def start():
        t=time.perf_counter();await initialize()
        if not runtime.ready:raise RuntimeError('FIXTURE_RUNTIME_NOT_READY')
        runtime.llm=DelayedMock(runtime.llm.builder)
        hashed=hash_password('FixtureOnly123!');tokens=[]
        with db.get_conn() as c:
            for i in range(a.users):
                uid=c.execute(insert(db.users).values(user_name=f'LOAD{i:04}',password_hash=hashed,role='USER',
                    is_active=True,created_at=db.utc_now())).inserted_primary_key[0]
                tokens.append(create_session(c,uid))
        state['startup_ms']=(time.perf_counter()-t)*1000
        handshake=folder/'handshake.json'
        handshake.write_text(json.dumps(dict(tokens=tokens,queries=queries,bundle_mode=a.bundle_mode,
            vector_count=runtime.service.bundle.index.ntotal,dimension=runtime.service.bundle.index.d)),encoding='utf-8')
        handshake.chmod(0o600)
    runtime.initialize=start
    @app.get('/_fixture/metrics')
    def metrics():return dict(state,**resource_snapshot(),bundle_disk_bytes=sum(p.stat().st_size for p in bundle.iterdir() if p.is_file()))
    import uvicorn
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=a.port,workers=1,log_level='critical',access_log=False))
    @app.post('/_fixture/shutdown')
    def shutdown():
        server.should_exit=True
        return {'status':'stopping'}
    server.run()
    db.get_engine().dispose()


if __name__=='__main__':main()
