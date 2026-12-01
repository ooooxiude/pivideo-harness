from mcp.server.fastmcp import FastMCP

from config import get_backend_config
from backend_client import call_backend


def register_evidence_tools(mcp: FastMCP):

    @mcp.tool()
    async def search_video_segments(query: str) -> dict:
        """Search ASR and OCR evidence in the current authorized video."""

        query = query.strip()

        if not query or len(query) > 300:
            raise ValueError("Invalid search query")

        config = get_backend_config()

        result = await call_backend(
            config.tool_url,
            {"query": query}
        )

        if not isinstance(result.get("data"), list):
            raise RuntimeError("Invalid video search response")

        return {
            "code": 0,
            "data": result["data"][:4]
        }

    @mcp.tool()
    async def get_segment_context(
        timestamp_ms: int,
        before_ms: int = 30000,
        after_ms: int = 30000
    ) -> dict:
        """Read original ASR and OCR evidence around a video timestamp."""

        if timestamp_ms < 0:
            raise ValueError("Invalid timestamp")

        if not 0 <= before_ms <= 60000 or not 0 <= after_ms <= 60000:
            raise ValueError("Invalid context window")

        if before_ms + after_ms == 0:
            raise ValueError("Empty context window")

        config = get_backend_config()

        result = await call_backend(
            config.get_tool_url("get-segment-context"),
            {
                "timestampMs": timestamp_ms,
                "beforeMs": before_ms,
                "afterMs": after_ms,
            }
        )

        data = result.get("data")

        if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
            raise RuntimeError("Invalid segment context response")

        return {
            "code": 0,
            "data": data,
        }