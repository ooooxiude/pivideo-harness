
import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():

    server_path = Path(__file__).with_name("server.py")

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(server_path)]
    )

    async with stdio_client(server_params) as (
        read_stream,
        write_stream
    ):

        async with ClientSession(
            read_stream,
            write_stream
        ) as session:

            # 初始化连接
            await session.initialize()
            print("MCP Server connected")

            # 获取工具列表
            tools = await session.list_tools()

            print("\nAvailable tools:")
            for tool in tools.tools:
                print(tool.name)

            # 调用视频检索工具
            result = await session.call_tool(
                "search_video_segments",
                arguments={
                    "media_id": 1,
                    "query": "TypeScript",
                    "top_k": 5
                }
            )

            assert not result.isError
            print("\nSearch result:")
            print(result.model_dump_json(indent=2))

            # 调用视频片段读取工具
            context = await session.call_tool(
                "get_segment_context",
                arguments={
                    "media_id": 1,
                    "segment_id": "seg-001"
                }
            )

            assert not context.isError
            print("\nSegment context:")
            print(context.model_dump_json(indent=2))

            print("\nMCP TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())
