import os
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit


@dataclass(frozen=True)
class VideoScope:
    media_id: int
    user_id: int
    capability: str


@dataclass(frozen=True)
class BackendConfig:
    tool_url: str
    service_token: str

    def get_tool_url(self, endpoint: str) -> str:
        allowed_endpoints = {
            "search-video-segments",
            "get-video-metadata",
            "get-segment-context",
            "get-transcription-status",
            "get-analysis-status",
            "get-analysis-history",
            "get-analysis-report",
        }

        if endpoint not in allowed_endpoints:
            raise ValueError("Unsupported backend endpoint")

        parsed = urlsplit(self.tool_url)

        suffix = "/search-video-segments"

        if not parsed.path.endswith(suffix):
            raise ValueError("Invalid backend tool URL")

        path = parsed.path.removesuffix(suffix) + "/" + endpoint

        return urlunsplit((
            parsed.scheme,
            parsed.netloc,
            path,
            "",
            "",
        ))


def get_video_scope() -> VideoScope:
    return VideoScope(
        media_id=int(os.environ["PIVIDEO_MEDIA_ID"]),
        user_id=int(os.environ["PIVIDEO_USER_ID"]),
        capability=os.environ["PIVIDEO_CAPABILITY"],
    )


def get_backend_config() -> BackendConfig:
    return BackendConfig(
        tool_url=os.environ["PIVIDEO_TOOL_URL"],
        service_token=os.environ["PIVIDEO_SERVICE_TOKEN"],
    )