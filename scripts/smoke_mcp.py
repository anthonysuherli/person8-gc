"""Smoke: can ADK reach the Elastic Agent Builder MCP and list tools?

Tries direct streamable-HTTP (Form A). Run: python scripts/smoke_mcp.py
"""
from __future__ import annotations

import asyncio

from person8.config import settings


async def main() -> None:
    from google.adk.tools.mcp_tool import McpToolset
    from google.adk.tools.mcp_tool.mcp_session_manager import (
        StreamableHTTPConnectionParams,
    )

    toolset = McpToolset(
        connection_params=StreamableHTTPConnectionParams(
            url=settings.elastic_mcp_url,
            headers={
                "Authorization": f"ApiKey {settings.elastic_api_key}",
                "Accept": "application/json, text/event-stream",
            },
        )
    )
    tools = await toolset.get_tools()
    print(f"OK direct: {len(tools)} tools")
    for t in tools:
        print(" -", t.name)
    await toolset.close()


if __name__ == "__main__":
    asyncio.run(main())
