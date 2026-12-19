"""Load the Postgres tools from the MCP server and hand them to LangGraph."""
from __future__ import annotations

import logging
import os
import sys

from langchain_core.tools import BaseTool

from app.config import PROJECT_ROOT, Settings

logger = logging.getLogger(__name__)


async def load_mcp_tools(settings: Settings) -> list[BaseTool]:
    """Start the Postgres MCP server over stdio and convert its tools to LangChain tools.

    The MCP server runs as a subprocess of this app with the read-only database URL.
    """
    from langchain_mcp_adapters.client import MultiServerMCPClient

    env = dict(os.environ)
    env["DATABASE_URL"] = settings.mcp_db_url
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(PROJECT_ROOT), env.get("PYTHONPATH", "")]))

    connection: dict = {
        "transport": "stdio",
        "command": sys.executable,
        "args": ["-m", "mcp_server.postgres_server"],
        "env": env,
        "cwd": str(PROJECT_ROOT),
    }
    client = MultiServerMCPClient({"postgres": connection})
    tools = await client.get_tools(server_name="postgres")
    logger.info("Loaded %d MCP tools: %s", len(tools), ", ".join(t.name for t in tools))
    return list(tools)
