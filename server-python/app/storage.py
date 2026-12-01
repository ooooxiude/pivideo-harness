import os
import mimetypes
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

from dotenv import load_dotenv


class MinioSourceResolver:
    def __init__(self, endpoint: str | None = None, bucket: str | None = None, client=None) -> None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        self.endpoint = (endpoint or os.getenv("MINIO_ENDPOINT", "http://localhost:9000")).rstrip("/")
        self.bucket = bucket or os.getenv("MINIO_BUCKET", "media")
        self.client = client

    def readable_source(self, source: str | None) -> str | None:
        if not self.is_managed_file(source):
            return source

        object_name = self._object_name(source)
        return self._get_client().presigned_get_object(
            self.bucket, object_name, expires=timedelta(hours=1)
        )

    def is_managed_file(self, source: str | None, object_prefix: str | None = None) -> bool:
        if source is None or not source.startswith(f"{self.endpoint}/{self.bucket}/"):
            return False
        if object_prefix is None:
            return True
        try:
            return self._object_name(source).startswith(object_prefix + "/")
        except ValueError:
            return False

    def remove_file(self, source: str | None) -> None:
        if not self.is_managed_file(source):
            return
        self._get_client().remove_object(self.bucket, self._object_name(source))

    def upload_local_file(self, path: Path) -> str:
        object_name = f"{uuid.uuid4()}{path.suffix.lower()}"
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as stream:
            self._get_client().put_object(
                self.bucket, object_name, stream, path.stat().st_size, content_type
            )
        return f"{self.endpoint}/{self.bucket}/{object_name}"

    def upload_file(self, filename: str, stream, size: int, content_type: str) -> str:
        object_name = f"{uuid.uuid4()}{Path(filename).suffix.lower()}"
        self._get_client().put_object(
            self.bucket, object_name, stream, size, content_type
        )
        return f"{self.endpoint}/{self.bucket}/{object_name}"

    def upload_object(self, object_name: str, stream, size: int, content_type: str) -> str:
        if not object_name or object_name.startswith("/") or ".." in object_name:
            raise ValueError("invalid MinIO object name")
        self._get_client().put_object(self.bucket, object_name, stream, size, content_type)
        return f"{self.endpoint}/{self.bucket}/{object_name}"

    def copy_object_to(self, object_name: str, output) -> None:
        if not object_name or object_name.startswith("/") or ".." in object_name:
            raise ValueError("invalid MinIO object name")
        response = self._get_client().get_object(self.bucket, object_name)
        try:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
        finally:
            response.close()
            response.release_conn()

    def remove_object(self, object_name: str) -> None:
        if not object_name or object_name.startswith("/") or ".." in object_name:
            raise ValueError("invalid MinIO object name")
        self._get_client().remove_object(self.bucket, object_name)

    def _object_name(self, source: str) -> str:
        path = unquote(urlsplit(source).path)
        bucket_prefix = f"/{self.bucket}/"
        start = path.find(bucket_prefix)
        if start < 0:
            raise ValueError("invalid MinIO object URL")
        object_name = path[start + len(bucket_prefix):]
        if not object_name or object_name.startswith("/") or ".." in object_name:
            raise ValueError("invalid MinIO object name")
        return object_name

    def _get_client(self):
        if self.client is None:
            from minio import Minio

            endpoint_url = urlsplit(self.endpoint)
            self.client = Minio(
                endpoint_url.netloc,
                access_key=os.environ["MINIO_ACCESS_KEY"],
                secret_key=os.environ["MINIO_SECRET_KEY"],
                secure=endpoint_url.scheme == "https",
            )
        return self.client


def get_source_resolver() -> Callable[[], MinioSourceResolver]:
    return MinioSourceResolver
