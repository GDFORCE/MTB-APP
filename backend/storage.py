"""Storage abstraction for uploaded files — Task 5.1.

A tiny backend-agnostic blob store. Two implementations:

- ``LocalDiskStorage`` (default): writes ``backend/uploads/<key>``. ``url()``
  returns ``None`` so blobs are streamed back through the authenticated API
  (``GET /api/files/{id}``) — never a public link. Keys are confined to the
  uploads dir (path-traversal is rejected).
- ``S3Storage``: stores objects in an S3 bucket and ``url()`` returns a short
  lived presigned GET. ``boto3`` is imported LAZILY (inside ``__init__`` and the
  methods) so the app boots and local mode works with boto3 absent from the venv.

``get_storage()`` picks the backend from ``STORAGE_BACKEND`` (``local`` | ``s3``,
default ``local``). This is a regulated clinical app — uploaded files may carry
PHI, so nothing here bypasses the API's scope checks: local ``url()`` is always
``None`` and the S3 presigned URL is short-lived and generated per request.
"""
from __future__ import annotations

import mimetypes
import os
import shutil
from pathlib import Path
from typing import BinaryIO, Optional, Protocol, Tuple, runtime_checkable

from starlette.concurrency import run_in_threadpool

# backend/uploads/ — sibling of this module.
UPLOADS_DIR = Path(__file__).resolve().parent / 'uploads'


@runtime_checkable
class Storage(Protocol):
    async def save(self, key: str, data: bytes, content_type: str) -> str: ...
    async def save_file(self, key: str, file: BinaryIO, content_type: str) -> str: ...   # in pieces, never whole in memory
    async def open(self, key: str) -> Tuple[bytes, str]: ...
    def path(self, key: str) -> Optional[Path]: ...    # a file on this disk, to send in pieces; None for S3
    async def exists(self, key: str) -> bool: ...
    async def delete(self, key: str) -> None: ...
    def url(self, key: str) -> Optional[str]: ...   # presigned for S3, None for local
    async def presign_upload(self, key: str, content_type: str, max_bytes: int) -> Optional[dict]: ...
    # Short-lived, size/content-type-constrained direct upload (S3 presigned
    # POST). Returns None when the backend can't offer this (local disk has
    # no such thing — the caller falls back to uploading through the API
    # instead, receiving the bytes itself and calling save()).


class LocalDiskStorage:
    """Blobs on local disk under ``backend/uploads/``. Served via the API."""

    def __init__(self, base_dir: Optional[Path] = None):
        self.base = Path(base_dir) if base_dir else UPLOADS_DIR
        self.base.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        """Map a key to an absolute path *inside* the uploads dir, rejecting any
        key that would escape it (``..`` segments, absolute paths, drive letters,
        symlink-ish tricks). Fail-closed: raises ValueError on traversal."""
        if not key or key in ('.', '..'):
            raise ValueError('invalid storage key')
        # Reject absolute paths and explicit parent traversal outright.
        p = Path(key)
        if p.is_absolute() or p.drive or '..' in p.parts:
            raise ValueError('invalid storage key: path traversal')
        target = (self.base / p).resolve()
        base = self.base.resolve()
        if target != base and base not in target.parents:
            raise ValueError('invalid storage key: escapes uploads dir')
        return target

    async def save(self, key: str, data: bytes, content_type: str) -> str:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)

        def _write():
            with open(target, 'wb') as fh:
                fh.write(data)
        await run_in_threadpool(_write)
        return key

    async def save_file(self, key: str, file: BinaryIO, content_type: str) -> str:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)

        def _copy():
            try:
                with open(target, 'wb') as fh:
                    shutil.copyfileobj(file, fh, 1024 * 1024)
            except OSError:             # no room left: half a file is not kept
                target.unlink(missing_ok=True)
                raise
        await run_in_threadpool(_copy)
        return key

    def path(self, key: str) -> Optional[Path]:
        return self._resolve(key)

    async def open(self, key: str) -> Tuple[bytes, str]:
        target = self._resolve(key)

        def _read() -> bytes:
            with open(target, 'rb') as fh:
                return fh.read()
        data = await run_in_threadpool(_read)
        # Content-type is authoritative on the db doc; disk keys carry no
        # extension, so guess (falls back to octet-stream).
        ct = mimetypes.guess_type(key)[0] or 'application/octet-stream'
        return data, ct

    async def exists(self, key: str) -> bool:
        """Cheap presence check without reading the object.

        Used before enqueueing worker jobs: a job for bytes that were never
        uploaded would otherwise fail in the worker and burn its whole retry
        budget before anyone learned the upload simply never happened.
        """
        target = self._resolve(key)
        return await run_in_threadpool(target.is_file)

    async def delete(self, key: str) -> None:
        target = self._resolve(key)

        def _rm():
            try:
                target.unlink()
            except FileNotFoundError:
                pass
        await run_in_threadpool(_rm)

    def url(self, key: str) -> Optional[str]:
        return None   # local blobs are streamed through the authenticated API

    async def presign_upload(self, key: str, content_type: str, max_bytes: int) -> Optional[dict]:
        return None   # local disk has no direct-upload equivalent -- caller falls back to server-mediated upload


class S3Storage:
    """S3-backed blob store. ``boto3`` is imported lazily so its absence never
    breaks local mode / app boot."""

    PRESIGN_TTL = 900   # 15 minutes

    def __init__(self, bucket: Optional[str] = None, region: Optional[str] = None):
        import boto3   # lazy: only when S3 is actually selected
        self.bucket = bucket or os.environ.get('S3_BUCKET')
        if not self.bucket:
            raise RuntimeError('S3_BUCKET is not configured for STORAGE_BACKEND=s3')
        self.region = region or os.environ.get('AWS_REGION') or 'us-east-1'
        self._client = boto3.client('s3', region_name=self.region)

    async def save(self, key: str, data: bytes, content_type: str) -> str:
        await run_in_threadpool(
            lambda: self._client.put_object(
                Bucket=self.bucket, Key=key, Body=data,
                ContentType=content_type or 'application/octet-stream'))
        return key

    async def save_file(self, key: str, file: BinaryIO, content_type: str) -> str:
        await run_in_threadpool(lambda: self._client.upload_fileobj(
            file, self.bucket, key, ExtraArgs={'ContentType': content_type or 'application/octet-stream'}))
        return key

    def path(self, key: str) -> Optional[Path]:
        return None

    async def open(self, key: str) -> Tuple[bytes, str]:
        def _get():
            obj = self._client.get_object(Bucket=self.bucket, Key=key)
            return obj['Body'].read(), obj.get('ContentType', 'application/octet-stream')
        return await run_in_threadpool(_get)

    async def exists(self, key: str) -> bool:
        """HEAD the object. A 404/NoSuchKey means "not uploaded"; any OTHER
        error is re-raised rather than reported as absent, so an S3 outage or a
        permissions mistake can never be mistaken for a missing upload."""
        def _head() -> bool:
            from botocore.exceptions import ClientError
            try:
                self._client.head_object(Bucket=self.bucket, Key=key)
                return True
            except ClientError as exc:
                code = str(exc.response.get('Error', {}).get('Code', ''))
                if code in ('404', 'NoSuchKey', 'NotFound'):
                    return False
                raise
        return await run_in_threadpool(_head)

    async def delete(self, key: str) -> None:
        await run_in_threadpool(
            lambda: self._client.delete_object(Bucket=self.bucket, Key=key))

    def url(self, key: str) -> Optional[str]:
        return self._client.generate_presigned_url(
            'get_object', Params={'Bucket': self.bucket, 'Key': key},
            ExpiresIn=self.PRESIGN_TTL)

    async def presign_upload(self, key: str, content_type: str, max_bytes: int) -> Optional[dict]:
        """A presigned POST (not a bare PUT) so the size cap is an enforced
        upload condition, not just documentation — S3 rejects the upload
        outright if the body exceeds ``max_bytes``."""
        def _presign():
            return self._client.generate_presigned_post(
                Bucket=self.bucket, Key=key,
                Fields={'Content-Type': content_type},
                Conditions=[
                    {'Content-Type': content_type},
                    ['content-length-range', 0, max_bytes],
                ],
                ExpiresIn=self.PRESIGN_TTL,
            )
        return await run_in_threadpool(_presign)


def get_storage() -> Storage:
    """Pick the storage backend from ``STORAGE_BACKEND`` (default ``local``)."""
    backend = (os.environ.get('STORAGE_BACKEND') or 'local').strip().lower()
    if backend == 's3':
        return S3Storage()
    return LocalDiskStorage()
