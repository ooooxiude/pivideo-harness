from mcp.server.fastmcp import FastMCP

from config import get_backend_config
from backend_client import call_backend


ALLOWED_MODES = {"GENERAL", "LEARNING", "REVIEW", "CREATION"}


def register_task_tools(mcp: FastMCP):

    @mcp.tool()
    async def get_transcription_status() -> dict:
        """Get the transcription status of the current authorized video."""

        config = get_backend_config()

        result = await call_backend(
            config.get_tool_url("get-transcription-status"),
            {},
        )

        data = result.get("data")

        if not isinstance(data, dict) or not data:
            raise RuntimeError("Invalid transcription status response")

        return {"code": 0, "data": data}

    @mcp.tool()
    async def get_analysis_status(
        goal: str,
        mode: str = "GENERAL",
    ) -> dict:
        """Get the status of an existing analysis task for the authorized video."""

        goal = goal.strip()

        if not goal or len(goal) > 500:
            raise ValueError("Invalid analysis goal")

        if mode not in ALLOWED_MODES:
            raise ValueError("Invalid analysis mode")

        config = get_backend_config()

        result = await call_backend(
            config.get_tool_url("get-analysis-status"),
            {"goal": goal, "mode": mode},
        )

        data = result.get("data")

        if not isinstance(data, dict) or not data:
            raise RuntimeError("Invalid analysis status response")

        return {"code": 0, "data": data}