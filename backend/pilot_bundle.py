"""Portable, immutable CH05 bundle contract. No app DB, Chroma or AI imports."""
from contextlib import contextmanager
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import re
import sqlite3

from .embedding_contract import validate_model

SCHEMA = "pilot_retrieval_bundle_v1"
STORE_VERSION = 1
FILES = {"text.index", "text_mapping.jsonl", "chunk_store.sqlite3", "retrieval_config.json", "image_manifest.jsonl"}
TABLES = {"chunks", "documents", "image_occurrences", "chunk_images"}
STORE_SQL = """
PRAGMA foreign_keys=ON;
PRAGMA user_version=1;
CREATE TABLE documents (
 doc_id TEXT PRIMARY KEY, title TEXT NOT NULL, source_ref TEXT NOT NULL,
 language TEXT NOT NULL, category TEXT NOT NULL, page_count INTEGER NOT NULL);
CREATE TABLE chunks (
 chunk_id TEXT PRIMARY KEY, vector_id INTEGER NOT NULL UNIQUE,
 parent_id TEXT, doc_id TEXT NOT NULL REFERENCES documents(doc_id), text TEXT NOT NULL,
 token_count INTEGER NOT NULL, page_start INTEGER NOT NULL, page_end INTEGER NOT NULL,
 section_path_json TEXT NOT NULL, metadata_json TEXT NOT NULL,
 CHECK(page_start>=0 AND page_end>=page_start));
CREATE INDEX chunks_doc ON chunks(doc_id);
CREATE INDEX chunks_parent ON chunks(parent_id);
CREATE TABLE image_occurrences (
 image_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents(doc_id),
 page_number INTEGER NOT NULL CHECK(page_number>=1), source_index INTEGER NOT NULL,
 caption TEXT NOT NULL, kind TEXT NOT NULL, source_rel_path TEXT NOT NULL,
 object_key TEXT, sha256 TEXT, mime_type TEXT, size_bytes INTEGER,
 width INTEGER, height INTEGER, available INTEGER NOT NULL DEFAULT 0,
 bbox_json TEXT, semantic_ids_json TEXT NOT NULL DEFAULT '[]',
 UNIQUE(doc_id,page_number,source_index,source_rel_path,kind));
CREATE INDEX image_doc_page ON image_occurrences(doc_id,page_number);
CREATE INDEX image_path ON image_occurrences(source_rel_path);
CREATE TABLE chunk_images (
 chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id),
 image_id TEXT NOT NULL REFERENCES image_occurrences(image_id),
 PRIMARY KEY(chunk_id,image_id));
CREATE INDEX image_chunks ON chunk_images(image_id);
"""


class BundleError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise BundleError(message)


def version_name(value):
    require(isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}",value)
            and ".." not in value, "Invalid dataset version")
    return value


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def json_text(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rows(path):
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def file_info(path):
    path=Path(path)
    return {"size_bytes":path.stat().st_size,"sha256":sha256(path)}


def check_file(path, expected):
    path=Path(path)
    require(path.is_file() and not path.is_symlink(),f"Artifact missing or symlink: {path.name}")
    require(path.stat().st_size==expected["size_bytes"],f"Artifact size mismatch: {path.name}")
    require(sha256(path)==expected["sha256"],f"Artifact checksum mismatch: {path.name}")


def validate_manifest(manifest, version=None):
    require(isinstance(manifest,dict) and manifest.get("schema_version")==SCHEMA,"Unsupported manifest schema")
    version_name(manifest.get("dataset_version"))
    require(version is None or manifest["dataset_version"]==version,"Dataset version mismatch")
    require(isinstance(manifest.get("files"),dict) and set(manifest["files"])==FILES,"Bundle must contain exactly the five CH05 runtime artifacts")
    for name,info in manifest["files"].items():
        require(isinstance(info,dict),"Invalid artifact metadata")
        require(type(info.get("size_bytes")) is int and info["size_bytes"]>=0 and
                (name=="image_manifest.jsonl" or info["size_bytes"]>0),"Invalid artifact size")
        require(isinstance(info.get("sha256"),str) and re.fullmatch(r"[0-9a-f]{64}",info["sha256"]),"Invalid artifact checksum")
        require(info.get("object_key")==f"datasets/{manifest['dataset_version']}/{name}","Unexpected artifact key")
    cfg=manifest.get("retrieval",{})
    require(isinstance(cfg,dict),"Invalid retrieval schema")
    require(cfg.get("experiment_id")=="CH05" and cfg.get("method")=="dense_cosine" and
            cfg.get("index_type")=="IndexFlatIP" and cfg.get("index_metric")=="inner_product" and
            cfg.get("dtype")=="float32" and cfg.get("normalization")=="L2" and
            cfg.get("hybrid_search") is False and cfg.get("bm25") is False and
            cfg.get("parent_expansion") is False and cfg.get("reranking") is False,
            "Bundle is not the dense-only CH05 contract")
    require(cfg.get("top_k")==10 and cfg.get("query_instruction_verified") is True and
            isinstance(cfg.get("query_instruction"),str) and cfg["query_instruction"],"Missing verified query instruction")
    validate_model(cfg, require)
    require(cfg.get("document_prompt")=="" and cfg.get("document_input_field")=="text",
            "Missing CH05 text-only embedding provenance")
    count=manifest.get("counts",{})
    require(isinstance(count,dict),"Invalid counts schema")
    require(type(count.get("child_chunks")) is int and count["child_chunks"]>0 and
            count.get("vectors")==count["child_chunks"] and type(count.get("documents")) is int and count["documents"]>0,
            "Invalid chunk/vector/document counts")
    require(all(type(count.get(k)) is int and count[k]>=0 for k in ['image_occurrences','chunk_image_links']) and
            count['chunk_image_links']>=count['image_occurrences'],"Invalid image/link counts")
    require(manifest.get("page_numbering")=={"source_index_base":0,"sqlite_chunk_pages_base":0,"image_page_number_base":1},
            "Unexpected page numbering convention")
    return manifest


class ChunkStore:
    def __init__(self,path):
        self.path=Path(path).resolve()

    @contextmanager
    def connect(self):
        conn=sqlite3.connect(self.path.as_uri()+"?mode=ro&immutable=1",uri=True)
        conn.row_factory=sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        try:
            yield conn
        finally:
            conn.close()

    def chunk(self,chunk_id):
        with self.connect() as conn:
            row=conn.execute("SELECT * FROM chunks WHERE chunk_id=?",(chunk_id,)).fetchone()
        if not row:
            return None
        result=dict(row)
        result["section_path"]=json.loads(result.pop("section_path_json"))
        result["metadata"]=json.loads(result.pop("metadata_json"))
        return result

    def vector_chunk(self,vector_id):
        with self.connect() as conn:
            row=conn.execute("SELECT chunk_id FROM chunks WHERE vector_id=?",(vector_id,)).fetchone()
        return self.chunk(row[0]) if row else None

    def image(self,image_id):
        with self.connect() as conn:
            row=conn.execute("SELECT * FROM image_occurrences WHERE image_id=?",(image_id,)).fetchone()
        return dict(row) if row else None

    def images_for_chunk(self,chunk_id):
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("""SELECT i.* FROM image_occurrences i
                JOIN chunk_images c ON c.image_id=i.image_id WHERE c.chunk_id=? AND i.available=1
                ORDER BY i.page_number,i.source_index,i.image_id""",(chunk_id,))]


def validate_store(folder,manifest):
    store=ChunkStore(Path(folder)/"chunk_store.sqlite3")
    expected=manifest["counts"]
    with store.connect() as conn:
        require(conn.execute("PRAGMA user_version").fetchone()[0]==STORE_VERSION,"Unsupported chunk store version")
        tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        require(tables==TABLES,"Unexpected chunk store tables; parent expansion is not part of MVP")
        schema_columns={
            "chunks":{"chunk_id","vector_id","parent_id","doc_id","text","token_count","page_start","page_end","section_path_json","metadata_json"},
            "documents":{"doc_id","title","source_ref","language","category","page_count"},
            "image_occurrences":{"image_id","doc_id","page_number","source_index","caption","kind","source_rel_path","object_key","sha256","mime_type","size_bytes","available","semantic_ids_json"},
            "chunk_images":{"chunk_id","image_id"}}
        for table,expected_columns in schema_columns.items():
            columns={r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            require(expected_columns<=columns,f"Invalid {table} schema")
        require(conn.execute("PRAGMA quick_check").fetchone()[0]=="ok","SQLite quick_check failed")
        require(not conn.execute("PRAGMA foreign_key_check").fetchone(),"Chunk store foreign key mismatch")
        for table,key in [("chunks","child_chunks"),("documents","documents"),
                          ("image_occurrences","image_occurrences"),("chunk_images","chunk_image_links")]:
            require(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]==expected[key],f"Store count mismatch: {table}")
        require(not conn.execute("SELECT 1 FROM chunks WHERE page_start<0 OR page_end<page_start LIMIT 1").fetchone(),"Invalid chunk pages")
        require(not conn.execute("SELECT 1 FROM image_occurrences WHERE page_number<1 LIMIT 1").fetchone(),"Invalid image pages")
        cursor=conn.execute("SELECT vector_id,chunk_id FROM chunks ORDER BY vector_id")
        sentinel=object()
        for index,(mapping,row) in enumerate(zip_longest(rows(Path(folder)/"text_mapping.jsonl"),cursor,fillvalue=sentinel)):
            require(mapping is not sentinel and row is not sentinel,"Mapping count mismatch")
            require(isinstance(mapping,dict),"Invalid vector mapping JSONL schema")
            require(mapping.get("row_index")==row[0]==index and mapping.get("chunk_id")==row[1],"Vector ID mapping mismatch")
        require(index+1==expected["vectors"],"Vector mapping count mismatch")
        image_count=0; previous_image_id=""
        for record in rows(Path(folder)/"image_manifest.jsonl"):
            require(isinstance(record,dict),"Invalid image manifest JSONL schema")
            require(isinstance(record.get("image_id"),str) and record["image_id"]>previous_image_id,"Duplicate/unsorted image manifest IDs")
            previous_image_id=record["image_id"]
            row=conn.execute("SELECT * FROM image_occurrences WHERE image_id=?",(record.get("image_id"),)).fetchone()
            require(row is not None and dict(row)==record,"Image manifest/store mismatch")
            image_count+=1
        require(image_count==expected["image_occurrences"],"Image manifest count mismatch")
    return store


def verify_bundle(folder,expected_version=None,expected_manifest_sha256=None,load_index=True):
    folder=Path(folder).resolve()
    path=folder/"manifest.json"
    require(path.is_file() and path.stat().st_size<2*1024*1024,"Missing or oversized manifest")
    checksum=expected_manifest_sha256
    if checksum is None:
        checksum=(folder/"manifest.sha256").read_text(encoding="ascii").strip()
    require(re.fullmatch(r"[0-9a-f]{64}",checksum or ""),"Manifest checksum must be pinned")
    require(sha256(path)==checksum,"Manifest checksum mismatch")
    manifest=validate_manifest(read_json(path),expected_version)
    for name,info in manifest["files"].items():
        check_file(folder/name,info)
    require(read_json(folder/"retrieval_config.json")==manifest["retrieval"],"Retrieval config differs from manifest")
    try:
        store=validate_store(folder,manifest)
    except sqlite3.Error:
        raise BundleError("Invalid chunk store SQLite/schema") from None
    index=None
    if load_index:
        import faiss
        try:
            with (folder/"text.index").open("rb") as stream:
                index=faiss.read_index(faiss.PyCallbackIOReader(stream.read))
        except RuntimeError:
            raise BundleError("Invalid FAISS index serialization") from None
        cfg=manifest["retrieval"]
        require(isinstance(index,faiss.IndexFlatIP) and index.metric_type==faiss.METRIC_INNER_PRODUCT and
                index.is_trained and index.d==cfg["dimension"] and index.ntotal==manifest["counts"]["vectors"],
                "FAISS type/metric/count/dimension mismatch")
    return manifest,store,index
