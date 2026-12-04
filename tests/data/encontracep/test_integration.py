"""Integration tests for the Encontra CEP feature using fastmcp.Client."""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastmcp import Client

from mcp_brasil.data.encontracep.schemas import CepInfo
from mcp_brasil.data.encontracep.server import mcp

CLIENT_MODULE = "mcp_brasil.data.encontracep.client"


@pytest.mark.asyncio
async def test_tool_registrada() -> None:
    async with Client(mcp) as c:
        names = {t.name for t in await c.list_tools()}
    assert "consultar_cep_detalhado" in names


@pytest.mark.asyncio
async def test_tool_via_mcp_client(sample_response: dict[str, Any]) -> None:
    info = CepInfo.model_validate(sample_response)
    with patch(f"{CLIENT_MODULE}.consultar_cep", new_callable=AsyncMock, return_value=info):
        async with Client(mcp) as c:
            result = await c.call_tool("consultar_cep_detalhado", {"cep": "01310-100"})
    assert "Avenida Paulista" in result.content[0].text
