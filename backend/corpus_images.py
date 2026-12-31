"""Read approved associated image IDs as bounded bytes, never caller paths/URLs."""
import hashlib
import io

from PIL import Image, UnidentifiedImageError

from . import config
from .embedding_provider import RetrievalError
from .r2_storage import R2Storage, StorageError
from .pilot_bundle import BundleError


class CorpusImageLoader:
    def __init__(self, bundle, source=None, storage=None):
        self.bundle, self.source, self.storage = bundle, source or config.image_source(), storage

    def load(self, image_id, allowed_chunk_ids):
        row = self.bundle.store.image(image_id)
        if row is None or not row["available"] or not allowed_chunk_ids:
            raise RetrievalError("VISION_IMAGE_MISSING", "Thiếu ảnh tham chiếu.")
        with self.bundle.store.connect() as conn:
            marks = ",".join("?" for _ in allowed_chunk_ids)
            if not conn.execute(f"SELECT 1 FROM chunk_images WHERE image_id=? AND chunk_id IN ({marks}) LIMIT 1",
                                [image_id, *allowed_chunk_ids]).fetchone():
                raise RetrievalError("VISION_IMAGE_NOT_ASSOCIATED", "Ảnh không thuộc context của lượt này.")
        limit = config.RAG_IMAGE_MAX_BYTES
        if not 0 < row["size_bytes"] <= limit:
            raise RetrievalError("VISION_IMAGE_TOO_LARGE", "Ảnh vượt giới hạn kích thước.")
        try:
            if self.source == "local" and config.APP_ENV in {"development", "test"}:
                path = (config.MINERU_DIR / row["source_rel_path"]).resolve()
                if not path.is_relative_to(config.MINERU_DIR.resolve()) or not path.is_file() or path.stat().st_size != row["size_bytes"]:
                    raise RetrievalError("VISION_IMAGE_MISSING", "Ảnh local chưa sẵn sàng.")
                with path.open("rb") as stream:
                    data = stream.read(limit+1)
            elif self.source == "r2":
                if self.storage is None:
                    self.storage = R2Storage()
                data = self.storage.read_image(row, config.R2_IMAGE_BUCKET, limit)
            else:
                raise RetrievalError("VISION_STORE_UNAVAILABLE", "Kho ảnh không khả dụng.")
            if len(data) != row["size_bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise RetrievalError("VISION_IMAGE_CORRUPT", "Ảnh không khớp checksum.")
            with Image.open(io.BytesIO(data)) as image:
                mime = {"JPEG":"image/jpeg", "PNG":"image/png", "WEBP":"image/webp"}.get(image.format)
                if mime is None or mime != row["mime_type"]:
                    raise RetrievalError("VISION_IMAGE_TYPE_INVALID", "Định dạng ảnh không hỗ trợ.")
                if image.width*image.height > 16_000_000:
                    raise RetrievalError("VISION_IMAGE_TOO_LARGE", "Ảnh vượt giới hạn pixel.")
                if max(image.size) < 256:
                    raise RetrievalError("VISION_IMAGE_TOO_SMALL", "Ảnh quá nhỏ để đọc đáng tin cậy.")
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                image.load()
                if max(image.size) > config.RAG_IMAGE_MAX_EDGE:
                    image.thumbnail((config.RAG_IMAGE_MAX_EDGE,config.RAG_IMAGE_MAX_EDGE),Image.Resampling.LANCZOS)
                    output=io.BytesIO()
                    image.convert("RGB").save(output,format="JPEG",quality=92)
                    data,mime=output.getvalue(),"image/jpeg"
            if len(data)>limit:
                raise RetrievalError("VISION_IMAGE_TOO_LARGE", "Ảnh sau xử lý vượt giới hạn.")
            return dict(data=data,mime_type=mime,sha256=row["sha256"],page_number=row["page_number"])
        except RetrievalError:
            raise
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError, StorageError, BundleError):
            raise RetrievalError("VISION_IMAGE_UNAVAILABLE", "Không đọc được bằng chứng hình ảnh.") from None
