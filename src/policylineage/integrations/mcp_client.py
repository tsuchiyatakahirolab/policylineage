from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from mcp import ClientSession


class MCPToolError(RuntimeError):
    """Raised when an MCP tool reports an error or an unreadable payload."""


class ToolSession(Protocol):
    async def list_tools(self) -> set[str]: ...

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...


class SDKToolSession:
    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def list_tools(self) -> set[str]:
        response = await self._session.list_tools()
        return {tool.name for tool in response.tools}

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        result = await self._session.call_tool(name, arguments=arguments)
        if result.isError:
            message = " ".join(str(getattr(block, "text", "")) for block in result.content).strip()
            raise MCPToolError(f"DataHub MCP tool {name!r} failed: {message or 'unknown error'}")

        structured = getattr(result, "structuredContent", None)
        if structured is None:
            structured = getattr(result, "structured_content", None)
        if structured is not None:
            return structured

        text = "\n".join(str(getattr(block, "text", "")) for block in result.content).strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"message": text}


@asynccontextmanager
async def connect_datahub_mcp(
    *,
    url: str,
    token: str | None = None,
    timeout_seconds: float = 45,
) -> AsyncIterator[ToolSession]:
    """Open one initialized Streamable HTTP session to the official DataHub MCP server."""

    try:
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
    except ImportError as exc:
        raise MCPToolError("Live DataHub mode requires: uv sync --extra datahub") from exc

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    timeout = httpx.Timeout(timeout_seconds)
    async with (
        httpx.AsyncClient(
            headers=headers,
            timeout=timeout,
            follow_redirects=True,
        ) as http_client,
        streamable_http_client(url, http_client=http_client) as (
            read_stream,
            write_stream,
            _,
        ),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        yield SDKToolSession(session)
