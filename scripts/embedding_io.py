"""Portable embedding artifact contracts and integrity checks. No model imports."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4
import zipfile

import numpy as np

SCHEMA = "embedding_v1"
NORM_ATOL = 1e-4


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def atomic_json(path, value):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name("."+path.name+"-"+uuid4().hex)
    with temporary.open("w",encoding="utf-8",newline="\n") as f:
        json.dump(value,f,indent=2,ensure_ascii=False,allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary,path)


def line_bytes(row):
    return (json.dumps(row,ensure_ascii=False)+"\n").encode("utf-8")


def rows(path):
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def safe_path(root, name):
    root=Path(root).resolve()
    require(isinstance(name,str) and ":" not in name and not name.startswith(("/","\\")),"Unsafe relative path")
    target=(root/name.replace("\\","/")).resolve()
    require(target.is_relative_to(root),"Path escapes artifact root")
    return target


def verify_files(root, hashes):
    for name,h in hashes.items():
        require(sha(safe_path(root,name))==h,f"Checksum mismatch: {name}")


def vector_check(matrix, dimension):
    require(matrix.dtype==np.float32 and matrix.ndim==2 and matrix.shape[1]==dimension,"Vector shape/dtype mismatch")
    require(np.isfinite(matrix).all(),"NaN or Inf vector")
    norms=np.linalg.norm(matrix,axis=1)
    require((norms>0).all(),"Zero vector")
    require(np.allclose(norms,1,atol=NORM_ATOL,rtol=0),"Vector norm outside tolerance")


def id_digest(records, field):
    h=hashlib.sha256()
    for row in records:
        h.update(line_bytes({field:row[field]}))
    return h.hexdigest()


def validate_artifact(folder, job=None, config=None):
    folder=Path(folder)
    manifest=read(folder/"manifest.json")
    require(manifest["schema_version"]==SCHEMA and manifest["status"]=="complete" and
            manifest["validation_status"]=="passed","Artifact incomplete")
    if config is not None:
        require(manifest["config_fingerprint"]==fingerprint(config) and manifest["embedding_config"]==config,
                "Embedding configuration differs")
    verify_files(folder,manifest["files_sha256"])
    matrix=np.load(folder/"embeddings.npy",mmap_mode="r",allow_pickle=False)
    require(matrix.shape==(manifest["row_count"],manifest["dimension"]),"Vector row count mismatch")
    for start in range(0,len(matrix),8192):
        vector_check(matrix[start:start+8192],manifest["dimension"])
    field=manifest["id_field"]
    metadata=list(rows(folder/manifest["ids_file"]))
    require(len(metadata)==len(matrix) and [r["row_index"] for r in metadata]==list(range(len(matrix))),"Invalid row indices")
    ids=[r[field] for r in metadata]
    require(len(ids)==len(set(ids)) and all(isinstance(i,str) and i for i in ids),"Duplicate/missing IDs")
    require(id_digest(metadata,field)==manifest["row_ids_sha256"],"Row ID order checksum differs")
    if job is not None:
        for key in ("input_sha256","source_sha256","row_count","id_field","kind"):
            require(manifest[key]==job[key],f"Input contract differs: {key}")
        if "input_path" in job:
            require(sha(job["input_path"])==job["input_sha256"],"Embedding input changed")
            expected=[r[field] for r in rows(job["input_path"])]
            require(ids==expected,"Input row ID order differs")
    return manifest


def copy_immutable(source, target):
    source,target=Path(source),Path(target)
    if target.exists():
        require(sha(source)==sha(target),f"Conflicting artifact: {target}")
        return
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary=target.with_name("."+target.name+"-"+uuid4().hex)
    shutil.copyfile(source,temporary)
    require(sha(source)==sha(temporary),"Copy checksum mismatch")
    os.rename(temporary,target)


@contextmanager
def exclusive_lock(root):
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    with (root/".run.lock").open("a+b") as f:
        f.seek(0)
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


@contextmanager
def source_directory(source):
    source=Path(source)
    if source.is_dir():
        yield source
        return
    with tempfile.TemporaryDirectory(prefix="embedding-import-") as temporary:
        root=Path(temporary)
        with zipfile.ZipFile(source) as archive:
            names=set()
            for info in archive.infolist():
                require(info.filename not in names,"Duplicate archive entry")
                names.add(info.filename)
                require((info.external_attr>>16)&0o170000 != 0o120000,"Archive symlink forbidden")
                target=safe_path(root,info.filename)
                if info.is_dir():
                    target.mkdir(parents=True,exist_ok=True)
                else:
                    target.parent.mkdir(parents=True,exist_ok=True)
                    with archive.open(info) as src,target.open("wb") as dst:
                        shutil.copyfileobj(src,dst)
        yield root
