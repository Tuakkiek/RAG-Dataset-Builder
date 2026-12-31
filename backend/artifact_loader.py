"""Load a pinned local/R2 bundle independently of the existing Chroma pipeline."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock

from . import config
from .pilot_bundle import (BundleError, check_file, read_json, require, sha256,
                           validate_manifest, verify_bundle, version_name)


@dataclass
class RetrievalBundle:
    directory: Path
    manifest: dict
    store: object
    index: object


def load_bundle(source,version,local_dir=None,cache_dir=None,manifest_sha256=None,storage=None,artifact_bucket=None):
    version_name(version)
    if source=="local":
        require(local_dir is not None and str(local_dir),"RAG_LOCAL_BUNDLE_DIR is not configured")
        folder=Path(local_dir).resolve()
    elif source=="r2":
        require(isinstance(manifest_sha256,str) and len(manifest_sha256)==64 and
                all(c in '0123456789abcdef' for c in manifest_sha256),"R2 manifest SHA-256 must be pinned")
        require(cache_dir is not None,"RAG_CACHE_DIR is not configured")
        root=Path(cache_dir).resolve()
        folder=root/version
        protected=[config.ROOT_DIR/name for name in ['data','reports','configs','scripts','src','artifacts/pilot']]
        require(not any(folder.is_relative_to(p.resolve()) for p in protected),"Cache cannot overlap research inputs")
        require(not folder.is_symlink(),"Version cache cannot be a symlink")
        require(folder.resolve().is_relative_to(root) and
                not any(folder.resolve().is_relative_to(p.resolve()) for p in protected),"Resolved cache escapes its dedicated root")
        if storage is None:
            from .r2_storage import R2Storage
            storage=R2Storage()
        bucket=artifact_bucket or config.R2_ARTIFACT_BUCKET
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/'manifest.json'
        require(not path.is_symlink(),"Cached manifest cannot be a symlink")
        if path.exists():
            require(sha256(path)==manifest_sha256,"Cached manifest checksum mismatch")
        else:
            storage.download(bucket,f"datasets/{version}/manifest.json",path,{"sha256":manifest_sha256},max_bytes=2*1024*1024)
        manifest=validate_manifest(read_json(path),version)
        for name,expected in manifest["files"].items():
            target=folder/name
            if target.exists():
                check_file(target,expected)
            else:
                storage.download(bucket,expected["object_key"],target,expected)
        sidecar=folder/'manifest.sha256'
        require(not sidecar.is_symlink(),"Cached checksum cannot be a symlink")
        sidecar.write_text(manifest_sha256+'\n',encoding='ascii')
    else:
        raise BundleError("RAG_DATA_SOURCE must be local or r2; no retrieval fallback is allowed")
    manifest,store,index=verify_bundle(folder,version,manifest_sha256)
    return RetrievalBundle(folder,manifest,store,index)


def rooted_path(value):
    path=Path(value)
    return path if path.is_absolute() else config.ROOT_DIR/path


_bundle_lock=Lock()


@lru_cache(maxsize=1)
def _configured_bundle():
    return load_bundle(config.RAG_DATA_SOURCE,config.RAG_DATASET_VERSION,
        local_dir=rooted_path(config.RAG_LOCAL_BUNDLE_DIR) if config.RAG_LOCAL_BUNDLE_DIR else None,
        cache_dir=rooted_path(config.RAG_CACHE_DIR),manifest_sha256=config.RAG_MANIFEST_SHA256 or None)


def configured_bundle():
    # lru_cache alone permits concurrent misses; serialize the first download/load.
    with _bundle_lock:
        return _configured_bundle()
