"""Verify optional year reaches the v2 API through the real MCP tools."""

from __future__ import annotations

import pytest
import respx
from fastmcp import Client
from httpx import Response

from mcp_brasil.data.tabua_mares.constants import TABUA_MARES_API
from mcp_brasil.data.tabua_mares.server import mcp


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "args", "path"),
    [
        ("listar_portos", {"estado": "PB"}, "/harbor_names/pb"),
        ("buscar_portos", {"ids": ["pb01"]}, "/harbors/[pb01]"),
        (
            "consultar_tabua_mare",
            {"porto_id": "pb01", "mes": 1, "dias": "1,2"},
            "/tabua-mare/pb01/1/[1,2]",
        ),
        (
            "porto_mais_proximo",
            {"estado": "PB", "lat": -7.0, "lng": -34.0},
            "/nearested-harbor/pb/[-7.0,-34.0]",
        ),
        (
            "porto_mais_proximo_geral",
            {"lat": -7.0, "lng": -34.0},
            "/nearest-harbor-independent-state/[-7.0,-34.0]",
        ),
        (
            "tabua_mare_por_geolocalizacao",
            {"lat": -7.0, "lng": -34.0, "estado": "PB", "mes": 1, "dias": "[1,2]"},
            "/geo-tabua-mare/[-7.0,-34.0]/pb/1/[1,2]",
        ),
    ],
)
@pytest.mark.parametrize("ano", [None, 2025])
async def test_year_through_mcp(
    tool: str, args: dict[str, object], path: str, ano: int | None
) -> None:
    fixture = {
        "id": "pb01",
        "year": ano if ano is not None else 2026,
        "harbor_name": "PORTO SINTÉTICO",
        "state": "pb",
        "timezone": "UTC",
        "card": "test",
        "data_collection_institution": "TESTE",
        "mean_level": 0.0,
        "months": [],
    }
    params = {"year": str(ano)} if ano is not None else {}
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as router:
        route = router.get(f"{TABUA_MARES_API}{path}", params=params).mock(
            return_value=Response(200, json={"data": [fixture], "total": 1})
        )
        async with Client(mcp) as client:
            if ano is not None:
                args = {**args, "ano": ano}
            result = await client.call_tool(tool, args)
        assert route.called
        assert route.call_count == 1
        assert dict(route.calls[0].request.url.params) == params
        assert "PORTO SINTÉTICO" in result.data
