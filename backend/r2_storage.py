"""Small S3-compatible R2 adapter. No public ACLs, ETag-as-SHA or secret logging."""
import hashlib
from pathlib import Path
from urllib.parse import urlparse

from . import config
from .pilot_bundle import BundleError, check_file, require


class StorageError(RuntimeError):
    pass


def client_for(role="read"):
    import boto3
    from botocore.config import Config
    endpoint=config.R2_ENDPOINT_URL or (f"https://{config.R2_ACCOUNT_ID}.r2.cloudflarestorage.com" if config.R2_ACCOUNT_ID else "")
    key=config.R2_UPLOAD_ACCESS_KEY_ID if role=="write" else config.R2_ACCESS_KEY_ID
    secret=config.R2_UPLOAD_SECRET_ACCESS_KEY if role=="write" else config.R2_SECRET_ACCESS_KEY
    if not endpoint or not key or not secret:
        raise StorageError(f"R2 {role} credentials/endpoint are not configured")
    parsed=urlparse(endpoint)
    if parsed.scheme!="https" or not parsed.hostname or parsed.path not in {'','/'} or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise StorageError("R2 endpoint must be HTTPS without embedded credentials/query")
    try:
        return boto3.client("s3",endpoint_url=endpoint,region_name="auto",aws_access_key_id=key,aws_secret_access_key=secret,
            config=Config(signature_version="s3v4",connect_timeout=10,read_timeout=60,
                          retries={"max_attempts":3,"mode":"standard"},request_checksum_calculation="when_required",
                          response_checksum_validation="when_required"))
    except Exception:
        raise StorageError("R2 client initialization failed") from None


def error_code(error):
    response=getattr(error,"response",{})
    return str(response.get("Error",{}).get("Code",""))


def safe_key(key):
    require(isinstance(key,str) and key and not key.startswith('/') and
            ".." not in key.split('/') and '\\' not in key,"Unsafe object key")


class R2Storage:
    def __init__(self,client=None,role="read"):
        self.client=client if client is not None else client_for(role)

    def head(self,bucket,key):
        safe_key(key)
        try:
            return self.client.head_object(Bucket=bucket,Key=key)
        except Exception as error:
            if error_code(error) in {"404","NoSuchKey","NotFound"}:
                return None
            raise StorageError("R2 object metadata request failed") from None

    def read_image(self,row,bucket,max_bytes):
        """Private, bounded GET by a trusted store row; never presign for the LLM."""
        safe_key(row["object_key"])
        require(0<row["size_bytes"]<=max_bytes,"Image exceeds byte limit")
        body=None
        try:
            response=self.client.get_object(Bucket=bucket,Key=row["object_key"])
            body=response['Body']
            require(response.get('ContentLength')==row['size_bytes'],"Image size mismatch")
            data=bytearray()
            while block:=body.read(min(65536,max_bytes+1-len(data))):
                data.extend(block)
                require(len(data)<=row['size_bytes'],"Image exceeds declared size")
            require(len(data)==row['size_bytes'] and hashlib.sha256(data).hexdigest()==row['sha256'],"Image checksum mismatch")
            return bytes(data)
        except Exception:
            raise StorageError("R2 image read failed") from None
        finally:
            if body is not None:body.close()

    def verify_object(self,bucket,key,expected):
        head=self.head(bucket,key)
        require(head is not None and head.get("ContentLength")==expected["size_bytes"],"Remote object missing/size conflict")
        body=None
        try:
            response=self.client.get_object(Bucket=bucket,Key=key)
            body=response["Body"]
            digest=hashlib.sha256(); size=0
            while block:=body.read(1024*1024):
                size+=len(block)
                require(size<=expected["size_bytes"],"Remote object exceeds expected size")
                digest.update(block)
            require(size==expected["size_bytes"] and digest.hexdigest()==expected["sha256"],"Remote object checksum conflict")
        except BundleError:
            raise
        except Exception:
            raise StorageError("R2 object verification failed") from None
        finally:
            if body is not None: body.close()

    def put_immutable(self,bucket,key,path,expected,mime="application/octet-stream"):
        check_file(path,expected)
        head=self.head(bucket,key)
        if head is not None:
            self.verify_object(bucket,key,expected)
            return "reused"
        raced=False
        try:
            with Path(path).open("rb") as stream:
                self.client.put_object(Bucket=bucket,Key=key,Body=stream,ContentLength=expected["size_bytes"],
                    ContentType=mime,Metadata={"sha256":expected["sha256"]},IfNoneMatch="*")
        except Exception as error:
            # Conditional creation resolves an uploader race without overwriting.
            if error_code(error) not in {"412","PreconditionFailed"}:
                raise StorageError("R2 conditional upload failed") from None
            raced=True
        self.verify_object(bucket,key,expected)
        return "reused" if raced else "uploaded"

    def download(self,bucket,key,target,expected,max_bytes=None):
        safe_key(key)
        target=Path(target)
        require(not target.is_symlink(),"Cache target cannot be a symlink")
        partial=target.with_name(target.name+".part")
        require(not partial.is_symlink(),"Cache partial cannot be a symlink")
        target.parent.mkdir(parents=True,exist_ok=True)
        body=None
        try:
            response=self.client.get_object(Bucket=bucket,Key=key)
            body=response["Body"]
            digest=hashlib.sha256(); size=0
            bound=expected.get("size_bytes",max_bytes)
            require(bound is not None and bound>=0,"Download must have a size bound")
            with partial.open("wb") as stream:
                while block:=body.read(1024*1024):
                    size+=len(block)
                    require(size<=bound,"Downloaded artifact exceeds expected size")
                    digest.update(block); stream.write(block)
            require("size_bytes" not in expected or size==expected["size_bytes"],"Incomplete artifact download")
            require(digest.hexdigest()==expected["sha256"],"Downloaded artifact checksum mismatch")
            partial.replace(target)
        except BundleError:
            raise
        except Exception:
            raise StorageError("R2 artifact download failed") from None
        finally:
            if body is not None: body.close()

    def image_url(self,row,bucket,ttl):
        require(type(ttl) is int and 1<=ttl<=3600,"Presigned URL TTL must be 1..3600 seconds")
        key=row["object_key"]
        head=self.head(bucket,key)
        if head is None:
            return None
        require(head.get("ContentLength")==row["size_bytes"],"Image object size conflict")
        metadata=head.get("Metadata",{})
        require(metadata.get("sha256")==row["sha256"],"Image object SHA metadata conflict; verify/upload it first")
        try:
            return self.client.generate_presigned_url("get_object",Params={"Bucket":bucket,"Key":key},
                ExpiresIn=ttl,HttpMethod="GET")
        except Exception:
            raise StorageError("R2 image signing failed") from None
