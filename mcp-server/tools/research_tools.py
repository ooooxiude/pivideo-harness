import re

from config import get_backend_config, get_video_scope
from backend_client import call_backend


def register_research_tools(mcp):

    @mcp.tool()
    async def get_analysis_history(
        limit: int = 5,
        offset: int = 0,
    ) -> dict:
        """List saved analysis records for the current authorized video."""

        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError("limit must be between 1 and 10")

        if type(offset) is not int or not 0 <= offset <= 1000000:
            raise ValueError("Invalid history offset")

        config = get_backend_config()
        scope = get_video_scope()

        result = await call_backend(
            config.get_tool_url("get-analysis-history"),
            {
                "limit": limit,
                "offset": offset,
            },
        )

        data = result.get("data")

        if (
            not isinstance(data, dict)
            or data.get("mediaId") != scope.media_id
            or not isinstance(data.get("items"), list)
            or type(data.get("hasMore")) is not bool
        ):
            raise RuntimeError("Invalid analysis history response")

        items = data["items"]

        if len(items) > limit:
            raise RuntimeError("History response exceeds limit")

        for item in items:
            if (
                not isinstance(item, dict)
                or item.get("mediaId") != scope.media_id
            ):
                raise RuntimeError("History scope mismatch")

        return {
            "code": 0,
            "data": data,
        }

    @mcp.tool()
    async def get_analysis_report(digest: str) -> dict:
        """Read a saved analysis report by its exact digest."""

        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid analysis digest")

        config = get_backend_config()
        scope = get_video_scope()

        result = await call_backend(
            config.get_tool_url("get-analysis-report"),
            {
                "digest": digest,
            },
        )

        data = result.get("data")

        if (
            not isinstance(data, dict)
            or data.get("mediaId") != scope.media_id
            or data.get("digest") != digest
            or not isinstance(data.get("content"), str)
            or type(data.get("warning")) is not bool
            or type(data.get("truncated")) is not bool
            or data.get("available") is not True
        ):
            raise RuntimeError("Invalid analysis report response")

        if len(data["content"]) > 12000:
            raise RuntimeError("Analysis report exceeds limit")

        return {
            "code": 0,
            "data": data,
        }