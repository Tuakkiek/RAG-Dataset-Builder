import hashlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import faiss
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.artifact_loader import load_bundle
from backend import artifact_loader
from backend.pilot_bundle import BundleError, file_info, read_json, sha256, validate_manifest, verify_bundle
from backend.r2_storage import R2Storage, StorageError, client_for
from backend import config
from backend.routers import images
from backend.routers.auth import require_current_user
from backend.tests.bundle_fixtures import FakeS3, PNG, fixture, seal
from scripts.build_pilot_bundle import image_refs, occurrence
from scripts.upload_pilot_bundle import main as upload_main, publish, upload_plan


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='phase2-tests-')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.folder=self.root/'bundle'
        self.manifest=fixture(self.folder)

    def test_local_mapping_lookup_readonly_and_associated_occurrences(self):
        bundle=load_bundle('local','fixture-v1',local_dir=self.folder)
        self.assertEqual(bundle.index.ntotal,32); self.assertEqual(bundle.index.d,1024)
        self.assertEqual(bundle.store.vector_chunk(1)['chunk_id'],'C0007')
        self.assertEqual(bundle.store.chunk('C0007')['text'],'Text for C0007')
        self.assertEqual(bundle.store.images_for_chunk('C0007')[0]['page_number'],2)
        with bundle.store.connect() as conn:
            with self.assertRaises(sqlite3.OperationalError): conn.execute("UPDATE chunks SET text='bad'")

    def test_first_configured_load_is_serialized_and_cached(self):
        entered=Event(); finish=Event(); value=object()
        def slow_load(*args,**kwargs):
            entered.set(); finish.wait(timeout=2); return value
        artifact_loader._configured_bundle.cache_clear()
        try:
            with patch('backend.artifact_loader.load_bundle',side_effect=slow_load) as load, ThreadPoolExecutor(max_workers=2) as pool:
                first=pool.submit(artifact_loader.configured_bundle)
                self.assertTrue(entered.wait(timeout=2))
                second=pool.submit(artifact_loader.configured_bundle)
                finish.set()
                self.assertIs(first.result(),value); self.assertIs(second.result(),value)
                self.assertEqual(load.call_count,1)
        finally:
            artifact_loader._configured_bundle.cache_clear()

    def test_native_occurrence_ids_keep_pages_and_full_paths(self):
        row=dict(doc_id='DOC',source_path='book/dir/source.json',source_blocks=[])
        ref=dict(path='images/a.png',page_idx=0,source_index=2,kind='image',caption='Caption')
        a=occurrence(row,ref); b=occurrence(row,dict(ref,page_idx=1))
        self.assertEqual(a['page_number'],1); self.assertNotEqual(a['image_id'],b['image_id'])
        self.assertEqual(a,occurrence(row,ref))
        other=occurrence(dict(row,source_path='book/other/source.json'),ref)
        self.assertNotEqual(a['image_id'],other['image_id'])
        with self.assertRaises(BundleError): occurrence(row,dict(ref,path='../escape.png'))
        refs=list(image_refs({'tables':[dict(page_idx=0,source_index=1,image_path='table.png')],
                             'equations':[dict(page_idx=0,source_index=2,image_path='eq.png')]}))
        self.assertEqual([r['kind'] for r in refs],['table','equation'])

    def test_corruption_rejected_before_native_reader(self):
        (self.folder/'text.index').write_bytes(b'corrupt')
        with patch('faiss.read_index',side_effect=AssertionError('must not load')):
            with self.assertRaisesRegex(BundleError,'size mismatch'): verify_bundle(self.folder)

    def test_wrong_faiss_dimension_rejected(self):
        index=faiss.IndexFlatIP(8)
        with (self.folder/'text.index').open('wb') as stream: faiss.write_index(index,faiss.PyCallbackIOWriter(stream.write))
        seal(self.folder)
        with self.assertRaisesRegex(BundleError,'FAISS type/metric/count/dimension'): verify_bundle(self.folder)
        with self.assertRaisesRegex(BundleError,'FAISS type/metric/count/dimension'): upload_plan(self.folder)

    def test_mapping_duplicate_rejected_after_checksum(self):
        p=self.folder/'text_mapping.jsonl'; lines=p.read_text().splitlines(); lines[1]=lines[0]
        p.write_text('\n'.join(lines)+'\n'); seal(self.folder)
        with self.assertRaisesRegex(BundleError,'mapping mismatch'): verify_bundle(self.folder)

    def test_schema_count_and_image_manifest_mismatch(self):
        with sqlite3.connect(self.folder/'chunk_store.sqlite3') as conn: conn.execute('PRAGMA user_version=2')
        conn.close()
        seal(self.folder)
        with self.assertRaisesRegex(BundleError,'version'): verify_bundle(self.folder)

    def test_duplicate_image_manifest_ids_rejected(self):
        p=self.folder/'image_manifest.jsonl'; lines=p.read_text().splitlines(); lines[1]=lines[0]
        p.write_text('\n'.join(lines)+'\n'); seal(self.folder)
        with self.assertRaisesRegex(BundleError,'Duplicate/unsorted'): verify_bundle(self.folder)

    def test_manifest_pin_version_strategy_and_paths(self):
        with self.assertRaisesRegex(BundleError,'checksum'): verify_bundle(self.folder,expected_manifest_sha256='0'*64)
        with self.assertRaisesRegex(BundleError,'version mismatch'): verify_bundle(self.folder,expected_version='wrong')
        manifest=read_json(self.folder/'manifest.json'); manifest['retrieval']['bm25']=True
        with self.assertRaisesRegex(BundleError,'dense-only'): validate_manifest(manifest)
        manifest=read_json(self.folder/'manifest.json'); manifest['files']['text.index']['object_key']='../text.index'
        with self.assertRaisesRegex(BundleError,'key'): validate_manifest(manifest)
        with self.assertRaises(BundleError): load_bundle('chroma','fixture-v1')
        with self.assertRaises(BundleError): load_bundle('r2','../escape',cache_dir=self.root)

    def test_malformed_manifest_types_and_missing_model_rejected(self):
        for key,value in [('files',[]),('retrieval',[]),('counts',[])]:
            manifest=read_json(self.folder/'manifest.json'); manifest[key]=value
            with self.assertRaises(BundleError): validate_manifest(manifest)
        manifest=read_json(self.folder/'manifest.json'); manifest['retrieval'].pop('embedding_model')
        with self.assertRaisesRegex(BundleError,'provenance'): validate_manifest(manifest)
        manifest=read_json(self.folder/'manifest.json'); manifest['counts'].pop('image_occurrences')
        with self.assertRaisesRegex(BundleError,'image/link'): validate_manifest(manifest)

    def test_partial_only_is_not_a_bundle(self):
        (self.folder/'text.index').rename(self.folder/'text.index.part')
        with self.assertRaisesRegex(BundleError,'missing'): verify_bundle(self.folder)

    def test_r2_cache_reuse_missing_file_and_clean_reload(self):
        client=FakeS3(); client.seed_bundle(self.folder); storage=R2Storage(client)
        args=dict(source='r2',version='fixture-v1',cache_dir=self.root/'cache',
                  manifest_sha256=sha256(self.folder/'manifest.json'),storage=storage,artifact_bucket='artifacts')
        first=load_bundle(**args)
        self.assertEqual(first.index.ntotal,32)
        gets=len([c for c in client.calls if c[0]=='get'])
        load_bundle(**args)
        self.assertEqual(len([c for c in client.calls if c[0]=='get']),gets)
        del first
        (self.root/'cache/fixture-v1/text_mapping.jsonl').unlink()
        (self.root/'cache/fixture-v1/text_mapping.jsonl.part').write_bytes(b'incomplete')
        load_bundle(**args)
        self.assertEqual(len([c for c in client.calls if c[0]=='get']),gets+1)
        shutil.rmtree(self.root/'cache')
        self.assertEqual(load_bundle(**args).index.ntotal,32)

    def test_corrupt_cache_is_rejected_without_fallback(self):
        client=FakeS3(); client.seed_bundle(self.folder); storage=R2Storage(client)
        args=dict(source='r2',version='fixture-v1',cache_dir=self.root/'cache',
                  manifest_sha256=sha256(self.folder/'manifest.json'),storage=storage,artifact_bucket='artifacts')
        load_bundle(**args)
        (self.root/'cache/fixture-v1/text.index').write_bytes(b'bad cache')
        with self.assertRaises(BundleError): load_bundle(**args)

    def test_bad_remote_hash_rejects_partial_and_can_retry(self):
        client=FakeS3(); storage=R2Storage(client)
        key=('artifacts','test'); client.objects[key]={'data':b'bad'}
        target=self.root/'download'; expected={'sha256':hashlib.sha256(b'good').hexdigest(),'size_bytes':4}
        with self.assertRaises(BundleError): storage.download(*key,target,expected)
        self.assertFalse(target.exists()); self.assertTrue(target.with_name('download.part').exists())
        client.objects[key]={'data':b'good'}
        storage.download(*key,target,expected); self.assertEqual(target.read_bytes(),b'good')

    def test_dry_plan_has_no_network_and_manifest_last(self):
        with patch('backend.r2_storage.client_for',side_effect=AssertionError('no network')):
            _,entries=upload_plan(self.folder)
        self.assertEqual(len(entries),6); self.assertTrue(entries[-1]['key'].endswith('/manifest.json'))

    def test_immutable_upload_reuse_and_conflict_ignores_etag(self):
        client=FakeS3(); storage=R2Storage(client); path=self.folder/'retrieval_config.json'; info=file_info(path)
        self.assertEqual(storage.put_immutable('artifacts','key',path,info),'uploaded')
        self.assertEqual(storage.put_immutable('artifacts','key',path,info),'reused')
        self.assertEqual([c[1]['IfNoneMatch'] for c in client.calls if c[0]=='put'],['*'])
        client.objects[('artifacts','key')]['data']=b'X'*info['size_bytes']
        with self.assertRaisesRegex(BundleError,'checksum'): storage.put_immutable('artifacts','key',path,info)
        self.assertEqual(len([c for c in client.calls if c[0]=='put']),1)

    def test_conditional_upload_race_reuses_verified_object(self):
        client=FakeS3(); original=client.put_object
        def racing_put(**kw):
            client.objects[(kw['Bucket'],kw['Key'])]={'data':kw['Body'].read(),'metadata':kw['Metadata']}
            kw['Body'].seek(0)
            return original(**kw)
        client.put_object=racing_put
        path=self.folder/'retrieval_config.json'
        self.assertEqual(R2Storage(client).put_immutable('artifacts','key',path,file_info(path)),'reused')

    def test_apply_requires_rights_before_constructing_r2_client(self):
        with patch('sys.argv',['upload','--bundle-dir',str(self.folder),'--apply']), \
             patch('backend.r2_storage.client_for',side_effect=AssertionError('must not connect')), \
             redirect_stderr(io.StringIO()) as output:
            with self.assertRaises(SystemExit): upload_main()
        self.assertIn('Confirm corpus distribution rights',output.getvalue())

    def test_read_write_credentials_separate_and_https_required(self):
        with patch.multiple(config,R2_ENDPOINT_URL='https://example.r2.cloudflarestorage.com',
            R2_ACCESS_KEY_ID='fixture-read',R2_SECRET_ACCESS_KEY='fixture-read-secret',
            R2_UPLOAD_ACCESS_KEY_ID='fixture-write',R2_UPLOAD_SECRET_ACCESS_KEY='fixture-write-secret'), \
             patch('boto3.client',return_value=object()) as factory:
            client_for('read'); self.assertEqual(factory.call_args.kwargs['aws_access_key_id'],'fixture-read')
            client_for('write'); self.assertEqual(factory.call_args.kwargs['aws_access_key_id'],'fixture-write')
            self.assertEqual(factory.call_args.kwargs['region_name'],'auto')
            with patch.object(config,'R2_ENDPOINT_URL','http://insecure.invalid'):
                with self.assertRaises(StorageError): client_for()
            with patch.object(config,'R2_UPLOAD_ACCESS_KEY_ID',''):
                with self.assertRaises(StorageError): client_for('write')

    def test_publication_marker_absent_on_failure_and_rerun_safe(self):
        client=FakeS3(); storage=R2Storage(client); _,entries=upload_plan(self.folder)
        client.fail_put_key=entries[1]['key']
        with self.assertRaises(StorageError): publish(entries,storage,'artifacts','images','bundle')
        self.assertNotIn(('artifacts',entries[-1]['key']),client.objects)
        client.fail_put_key=None
        publish(entries,storage,'artifacts','images','bundle')
        puts=[c[1]['Key'] for c in client.calls if c[0]=='put']
        self.assertEqual(puts[-1],entries[-1]['key'])
        self.assertEqual(publish(entries,storage,'artifacts','images','bundle')['published_version'],'reused')
        client.objects[('artifacts',entries[-1]['key'])]['data']=b'conflicting manifest'
        count=len([c for c in client.calls if c[0]=='put'])
        with self.assertRaises(BundleError): publish(entries,storage,'artifacts','images','bundle')
        self.assertEqual(len([c for c in client.calls if c[0]=='put']),count)

    def test_interrupted_download_masks_sdk_error(self):
        class BrokenBody(io.BytesIO):
            def read(self,*args): raise OSError('SECRET_SHOULD_NOT_LEAK')
        client=FakeS3(); client.get_object=lambda **kw:{'Body':BrokenBody(b'')}
        with self.assertRaises(StorageError) as error:
            R2Storage(client).download('artifacts','key',self.root/'dl',{'sha256':'0'*64,'size_bytes':4})
        self.assertNotIn('SECRET_SHOULD_NOT_LEAK',str(error.exception))
        self.assertFalse((self.root/'dl').exists())

    def test_image_route_auth_and_signs_only_stored_object_key(self):
        app=FastAPI(); app.include_router(images.router,prefix='/api/v1')
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/v1/images/anything/url').status_code,401)
        bundle=load_bundle('local','fixture-v1',local_dir=self.folder)
        storage_client=FakeS3(); storage=R2Storage(storage_client)
        image_id='img_'+format(0,'032x'); row=bundle.store.image(image_id)
        storage_client.objects[('rag-images',row['object_key'])]={'data':PNG,'metadata':{'sha256':row['sha256']}}
        app.dependency_overrides[require_current_user]=lambda:{'id':1,'role':'USER'}
        app.dependency_overrides[images.image_bundle]=lambda:bundle
        app.dependency_overrides[images.image_storage]=lambda:storage
        with TestClient(app) as client:
            r=client.get(f'/api/v1/images/{image_id}/url?object_key=arbitrary-user-key')
            self.assertEqual(r.status_code,200,r.text); self.assertEqual(r.json()['expiresIn'],900)
            signed=[c[1] for c in storage_client.calls if c[0]=='presign'][-1]
            self.assertEqual(signed['Params']['Key'],row['object_key'])
            self.assertEqual(signed['HttpMethod'],'GET')
            self.assertEqual(client.get('/api/v1/images/unknown/url').status_code,404)
            storage_client.objects.clear()
            self.assertEqual(client.get(f'/api/v1/images/{image_id}/url').status_code,404)


if __name__=='__main__': unittest.main()
