import json
import sys
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from backend.config import settings

SERVER = {"production_kpi": "data", "quality_issues": "data", "sales_analysis": "data",
          "inventory": "erp", "order_status": "erp", "open_orders": "erp",
          "approval_rules": "eip", "approval_status": "eip", "knowledge_search": "knowledge"}


async def call_tool(tool: str, capability: str, params: dict[str, Any]) -> dict[str, Any]:
    if tool not in SERVER:
        raise ValueError("Unknown tool")
    config = settings()
    env = {
        "DATABASE_URL": config.database_url,
        "MCP_SIGNING_KEY": config.mcp_signing_key,
        "PUBLIC_DEMO_MODE": str(config.public_demo_mode).lower(),
    }
    if tool == "knowledge_search" and config.knowledge_semantic_enabled and not config.public_demo_mode:
        env.update({
            "KNOWLEDGE_SEMANTIC_ENABLED": "true",
            "KNOWLEDGE_EMBEDDING_MODEL": config.knowledge_embedding_model,
            "KNOWLEDGE_EMBEDDING_DIMENSIONS": str(config.knowledge_embedding_dimensions),
            "KNOWLEDGE_EMBEDDING_TIMEOUT": str(config.knowledge_embedding_timeout),
            "KNOWLEDGE_SEMANTIC_MIN_SIMILARITY": str(config.knowledge_semantic_min_similarity),
            "KNOWLEDGE_EMBEDDING_BASE_URL": config.knowledge_embedding_base_url,
            "KNOWLEDGE_EMBEDDING_API_KEY": config.knowledge_embedding_api_key or (
                "" if config.knowledge_embedding_base_url else config.openai_api_key
            ),
        })
    server = StdioServerParameters(command=sys.executable,
        args=["-m", f"backend.mcp_servers.{SERVER[tool]}"], env=env)
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as client:
            await client.initialize()
            response = await client.call_tool(tool, {**params, "capability": capability})
    if response.isError:
        raise ValueError("MCP tool failed or access denied")
    # FastMCP returns structured content for dict results; accept text as a compatibility fallback.
    if response.structuredContent:
        payload = response.structuredContent
        return payload.get("result", payload)
    content = next((item for item in response.content if isinstance(item, TextContent)), None)
    if content is None:
        raise ValueError("MCP tool returned no text")
    return json.loads(content.text)
