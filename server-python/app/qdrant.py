import hashlib
import json
import math
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .media_delete import QdrantMediaCleaner
from .agent_budget import remaining_timeout


class QdrantVectorStore(QdrantMediaCleaner):
    """Use the same collection, payload fields and deterministic IDs as Java."""

    def __init__(self) -> None:
        super().__init__()
        self.ready = False

    def _request(self, method: str, path: str, body=None):
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["api-key"] = self.api_key
        request = Request(self.base_url + path, method=method, headers=headers,
                          data=json.dumps(body).encode() if body is not None else None)
        with urlopen(request, timeout=remaining_timeout(10)) as response:
            payload = response.read()
        return json.loads(payload) if payload else {}

    def _ensure_collection(self, size: int) -> None:
        if self.ready:
            return
        path = f"/collections/{self.collection}"
        try:
            self._request("GET", path)
        except HTTPError as exc:
            exc.close()
            if exc.code != 404:
                raise
            self._request("PUT", path, {"vectors": {"size": size, "distance": "Cosine"}})
        self.ready = True

    def upsert(self, media_id: int, chunks: list[dict]) -> None:
        if not self.enabled:
            return
        vectorized = [chunk for chunk in chunks if chunk["embedding"]]
        if not vectorized:
            return
        try:
            self._ensure_collection(len(vectorized[0]["embedding"]))
            points = []
            for chunk in vectorized:
                name = f"{media_id}:{chunk['startTime']}:{chunk['endTime']}"
                point_id = str(uuid.UUID(bytes=hashlib.md5(name.encode()).digest(), version=3))
                points.append({"id": point_id, "vector": chunk["embedding"], "payload": {
                    "mediaId": media_id, "startMs": chunk["startTime"], "endMs": chunk["endTime"],
                }})
            self._request("PUT", f"/collections/{self.collection}/points?wait=true", {"points": points})
        except Exception:
            self.ready = False
            raise

    def search(self, media_id: int, embedding: list[float], limit: int) -> list[dict]:
        if not self.enabled or not embedding:
            return []
        try:
            self._ensure_collection(len(embedding))
            result = self._request("POST", f"/collections/{self.collection}/points/query", {
                "query": embedding, "filter": {"must": [{"key": "mediaId", "match": {"value": media_id}}]},
                "limit": limit, "with_payload": True,
            })
            hits = []
            for point in (result.get("result") or {}).get("points") or []:
                payload = point.get("payload")
                if payload is None:
                    continue
                score = float(point.get("score", 0))
                if not math.isfinite(score):
                    raise ValueError("Invalid Qdrant score")
                hits.append({"startMs": payload.get("startMs", 0), "endMs": payload.get("endMs", 0), "score": score})
            return hits
        except Exception:
            self.ready = False
            raise


def get_vector_store():
    return QdrantVectorStore
