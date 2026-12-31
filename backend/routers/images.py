"""Resolve only known corpus image IDs; user uploads remain disabled."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, Response
from .. import config
from ..artifact_loader import configured_bundle
from ..pilot_bundle import BundleError, sha256
from ..r2_storage import R2Storage, StorageError
from .auth import api_error, require_current_user

router=APIRouter(tags=["corpus-images"])


def image_bundle(request: Request):
    try:
        return configured_bundle()
    except (BundleError,OSError,ValueError):
        raise api_error(503,"ARTIFACT_UNAVAILABLE","Bundle truy xuất chưa sẵn sàng hoặc không hợp lệ.",request) from None


@router.get("/images/{image_id}/content", dependencies=[Depends(require_current_user)])
def local_image_content(image_id: str, request: Request, bundle=Depends(image_bundle)):
    row = bundle.store.image(image_id)
    if row is None or not row["available"]:
        raise api_error(404,"RESOURCE_NOT_FOUND","Không tìm thấy ảnh.",request)
    if config.image_source() == "r2":
        try:
            data=image_storage(request).read_image(row,config.R2_IMAGE_BUCKET,config.RAG_IMAGE_MAX_BYTES)
            return Response(data,media_type=row['mime_type'],headers={"X-Content-Type-Options":"nosniff"})
        except (StorageError,BundleError):
            raise api_error(503,"IMAGE_STORE_UNAVAILABLE","Ảnh R2 chưa sẵn sàng.",request) from None
    if config.APP_ENV not in {"development", "test"} or config.image_source() != "local":
        raise api_error(503,"IMAGE_STORE_UNAVAILABLE","Ảnh local chỉ được bật trong DEV.",request)
    path = (config.MINERU_DIR / row["source_rel_path"]).resolve()
    if not path.is_relative_to(config.MINERU_DIR.resolve()) or not path.is_file() or path.stat().st_size != row["size_bytes"] or sha256(path) != row["sha256"]:
        raise api_error(404,"RESOURCE_NOT_FOUND","Ảnh không khớp corpus đã chọn.",request)
    return FileResponse(path, media_type=row["mime_type"], headers={"X-Content-Type-Options":"nosniff"})


def image_storage(request: Request):
    try:
        return R2Storage()
    except StorageError:
        raise api_error(503,"IMAGE_STORE_UNAVAILABLE","Kho ảnh R2 chưa được cấu hình.",request) from None


@router.get("/images/{image_id}/url",dependencies=[Depends(require_current_user)])
def image_url(image_id: str,request: Request,bundle=Depends(image_bundle),storage=Depends(image_storage)):
    row=bundle.store.image(image_id)
    if row is None or not row["available"] or not row["object_key"]:
        raise api_error(404,"RESOURCE_NOT_FOUND","Không tìm thấy ảnh trong corpus đã chọn.",request)
    try:
        ttl=config.R2_PRESIGNED_URL_TTL_SECONDS
        url=storage.image_url(row,config.R2_IMAGE_BUCKET,ttl)
    except (StorageError,BundleError):
        raise api_error(503,"IMAGE_STORE_UNAVAILABLE","Ảnh chưa sẵn sàng trong kho R2.",request) from None
    if url is None:
        raise api_error(404,"RESOURCE_NOT_FOUND","Ảnh chưa được phát hành lên R2.",request)
    # No URL persistence and no arbitrary object key accepted from the caller.
    return {"imageId":image_id,"url":url,"expiresIn":ttl,"datasetVersion":bundle.manifest["dataset_version"]}
