"""Synthetic CH05-shaped fixtures kept only inside TemporaryDirectory tests."""
import base64
import hashlib
import io
from pathlib import Path
import sqlite3

from botocore.exceptions import ClientError
import faiss
import numpy as np

from backend.pilot_bundle import FILES, SCHEMA, STORE_SQL, file_info, json_text, read_json, sha256

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ1cAAAAASUVORK5CYII=')


def seal(folder,manifest=None):
    manifest=manifest or read_json(folder/'manifest.json')
    manifest['files']={name:dict(file_info(folder/name),object_key=f"datasets/{manifest['dataset_version']}/{name}") for name in sorted(FILES)}
    (folder/'manifest.json').write_text(json_text(manifest)+'\n',encoding='utf-8')
    digest=sha256(folder/'manifest.json')
    (folder/'manifest.sha256').write_text(digest+'\n',encoding='ascii')
    return manifest


def fixture(folder,n=32,dimension=1024):
    folder.mkdir(parents=True)
    index=faiss.IndexFlatIP(dimension)
    vectors=np.eye(n,dimension,dtype=np.float32)
    index.add(vectors)
    with (folder/'text.index').open('wb') as stream:
        faiss.write_index(index,faiss.PyCallbackIOWriter(stream.write))
    conn=sqlite3.connect(folder/'chunk_store.sqlite3')
    conn.row_factory=sqlite3.Row; conn.executescript(STORE_SQL)
    conn.execute('INSERT INTO documents VALUES (?,?,?,?,?,?)',('DOC','Fixture','fixture/source.json','en','fixture',n))
    mapping=[]
    digest=hashlib.sha256(PNG).hexdigest()
    for i in range(n):
        cid=f'C{(i*7)%n:04}'
        mapping.append({'row_index':i,'chunk_id':cid})
        conn.execute('INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?)',(cid,i,'P0','DOC',f'Text for {cid}',4,i,i,'["Fixture"]','{}'))
        if i<12:
            iid=f'img_{i:032x}'
            conn.execute('''INSERT INTO image_occurrences
                (image_id,doc_id,page_number,source_index,caption,kind,source_rel_path,object_key,sha256,mime_type,size_bytes,available)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',(iid,'DOC',i+1,0,'Fixture','image',f'fixture/images/p{i}.png',
                f'corpus/DOC/{digest}.png',digest,'image/png',len(PNG),1))
            conn.execute('INSERT INTO chunk_images VALUES (?,?)',(cid,iid))
    conn.commit()
    with (folder/'image_manifest.jsonl').open('w',encoding='utf-8') as stream:
        for row in conn.execute('SELECT * FROM image_occurrences ORDER BY image_id'):
            stream.write(json_text(dict(row))+'\n')
    conn.close()
    (folder/'text_mapping.jsonl').write_text(''.join(json_text(row)+'\n' for row in mapping),encoding='utf-8')
    retrieval=dict(experiment_id='CH05',method='dense_cosine',index_type='IndexFlatIP',index_metric='inner_product',
        dimension=1024,dtype='float32',normalization='L2',top_k=10,hybrid_search=False,bm25=False,parent_expansion=False,
        reranking=False,query_instruction='fixture query instruction',query_instruction_verified=True)
    retrieval.update(embedding_model='Qwen/Qwen3-Embedding-0.6B',model_revision='0'*40,
                     document_prompt='',document_input_field='text')
    if dimension == 2560:
        from backend.embedding_contract import QUERY_INSTRUCTION
        retrieval.update(dimension=2560, embedding_model='Qwen/Qwen3-Embedding-4B', model_revision=None,
            hf_reference_revision='5cf2132abc99cad020ac570b19d031efec650f2b',
            embedding_variant='adaptive_child_qwen3_4b',embedding_provider='openrouter',
            api_model='qwen/qwen3-embedding-4b', upstream='primeintellect/bf16',
            query_instruction=QUERY_INSTRUCTION,allow_truncation=False)
    (folder/'retrieval_config.json').write_text(json_text(retrieval),encoding='utf-8')
    manifest=dict(schema_version=SCHEMA,dataset_version='fixture-v1',fixture=True,retrieval=retrieval,
        counts=dict(child_chunks=n,vectors=n,documents=1,image_occurrences=12,chunk_image_links=12),
        page_numbering={'source_index_base':0,'sqlite_chunk_pages_base':0,'image_page_number_base':1})
    return seal(folder,manifest)


class FakeS3:
    def __init__(self):
        self.objects={}; self.calls=[]; self.fail_put_key=None

    def head_object(self,**kw):
        self.calls.append(('head',kw))
        obj=self.objects.get((kw['Bucket'],kw['Key']))
        if obj is None: raise ClientError({'Error':{'Code':'404'}},'HeadObject')
        return {'ContentLength':len(obj['data']),'Metadata':obj.get('metadata',{}),'ETag':'not-a-sha256'}

    def get_object(self,**kw):
        self.calls.append(('get',kw))
        obj=self.objects.get((kw['Bucket'],kw['Key']))
        if obj is None: raise ClientError({'Error':{'Code':'NoSuchKey'}},'GetObject')
        return {'ContentLength':len(obj['data']),'Body':io.BytesIO(obj['data'])}

    def put_object(self,**kw):
        self.calls.append(('put',{k:v for k,v in kw.items() if k!='Body'}))
        if self.fail_put_key==kw['Key']: raise ClientError({'Error':{'Code':'503'}},'PutObject')
        key=(kw['Bucket'],kw['Key'])
        if key in self.objects and kw.get('IfNoneMatch')=='*':
            raise ClientError({'Error':{'Code':'PreconditionFailed'}},'PutObject')
        self.objects[key]={'data':kw['Body'].read(),'metadata':kw.get('Metadata',{})}
        return {}

    def generate_presigned_url(self,operation,**kw):
        self.calls.append(('presign',dict(operation=operation,**kw)))
        return 'https://private.invalid/fixture?signature=mock'

    def seed_bundle(self,folder,bucket='artifacts'):
        manifest=read_json(folder/'manifest.json')
        for name in FILES|{'manifest.json'}:
            self.objects[(bucket,f"datasets/{manifest['dataset_version']}/{name}")]={'data':(folder/name).read_bytes()}
