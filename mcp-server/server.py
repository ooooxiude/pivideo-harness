from mcp.server.fastmcp import FastMCP

from tools.evidence_tools import register_evidence_tools
from tools.video_tools import register_video_tools
from tools.task_tools import register_task_tools
from tools.research_tools import register_research_tools

mcp = FastMCP("PIVideo-MCP")

register_evidence_tools(mcp)
register_video_tools(mcp)
register_task_tools(mcp)
register_research_tools(mcp)

if __name__ == "__main__":
    mcp.run(transport="stdio")