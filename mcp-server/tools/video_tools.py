from mcp.server.fastmcp import FastMCP

from config import get_backend_config
from backend_client import call_backend


def register_video_tools(mcp: FastMCP):

    @mcp.tool()
    async def get_video_metadata() -> dict:
        """Get metadata of the current authorized video, including filename, status and upload time."""

        config = get_backend_config()

        result = await call_backend(
            config.get_tool_url("get-video-metadata"),
            {"query": "metadata"}
        )

        data = result.get("data")

        if not isinstance(data, dict):
            raise RuntimeError("Invalid video metadata response")

        return {
            "code": 0,
            "data": data,
        }