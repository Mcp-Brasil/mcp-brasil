"""Integration tests for the PNCP sub-feature using fastmcp.Client.

These tests verify the full pipeline: server -> tools -> client (mocked HTTP).
"""

from unittest.mock import AsyncMock, patch

import pytest
from fastmcp import Client

from mcp_brasil.data.compras.pncp.schemas import (
    Contratacao,
    ContratacaoResultado,
    PcaResultado,
)
from mcp_brasil.data.compras.pncp.server import mcp

CLIENT_MODULE = "mcp_brasil.data.compras.pncp.client"


class TestToolsRegistered:
    @pytest.mark.asyncio
    async def test_all_13_tools_registered(self) -> None:
        async with Client(mcp) as c:
            tool_list = await c.list_tools()
            names = {t.name for t in tool_list}
            expected = {
                "buscar_contratacoes",
                "buscar_contratos",
                "buscar_atas",
                "consultar_orgao",
                "buscar_contratacoes_abertas",
                "buscar_contratacoes_atualizadas",
                "buscar_contratos_atualizados",
                "buscar_atas_atualizadas",
                "consultar_contratacao_detalhe",
                "buscar_pca",
                "buscar_pca_atualizacao",
                "buscar_pca_usuario",
                "buscar_instrumentos_cobranca",
            }
            assert expected.issubset(names), f"Missing: {expected - names}"
            # /v1/fornecedores não existe na API de consulta do PNCP (#23)
            assert "consultar_fornecedor" not in names

    @pytest.mark.asyncio
    async def test_tools_have_docstrings(self) -> None:
        async with Client(mcp) as c:
            tool_list = await c.list_tools()
            for tool in tool_list:
                assert tool.description, f"Tool {tool.name} has no description"


class TestResourcesRegistered:
    @pytest.mark.asyncio
    async def test_1_resource_registered(self) -> None:
        async with Client(mcp) as c:
            resources = await c.list_resources()
            uris = {str(r.uri) for r in resources}
            expected = {"data://modalidades"}
            assert expected.issubset(uris), f"Missing: {expected - uris}"


class TestPromptsRegistered:
    @pytest.mark.asyncio
    async def test_1_prompt_registered(self) -> None:
        async with Client(mcp) as c:
            prompts = await c.list_prompts()
            names = {p.name for p in prompts}
            expected = {"investigar_fornecedor", "alienacoes_imoveis_spu"}
            assert expected.issubset(names), f"Missing: {expected - names}"

    @pytest.mark.asyncio
    async def test_alienacoes_spu_prompt_renders(self) -> None:
        from mcp_brasil.data.compras.pncp.prompts import alienacoes_imoveis_spu

        out = alienacoes_imoveis_spu("20260101", "20260331", uf="DF")
        assert "modalidade=1" in out
        assert "modalidade=13" in out
        assert "Lei 9.636/1998" in out
        assert "DF" in out
        # Cross-feature references
        assert "spu_geo" in out or "spu_imoveis" in out


class TestToolExecution:
    @pytest.mark.asyncio
    async def test_buscar_contratacoes_e2e(self) -> None:
        mock_data = ContratacaoResultado(
            total=1,
            contratacoes=[
                Contratacao(
                    orgao_nome="Ministério da Educação",
                    objeto="Aquisição de computadores",
                    modalidade_id=6,
                    situacao_nome="Publicada",
                    valor_estimado=500000.0,
                ),
            ],
        )
        with patch(
            f"{CLIENT_MODULE}.buscar_contratacoes",
            new_callable=AsyncMock,
            return_value=mock_data,
        ):
            async with Client(mcp) as c:
                result = await c.call_tool(
                    "buscar_contratacoes",
                    {
                        "data_inicial": "20240101",
                        "data_final": "20240331",
                        "modalidade": 6,
                    },
                )
                assert "Aquisição de computadores" in result.data
                assert "Ministério da Educação" in result.data

    @pytest.mark.asyncio
    async def test_consultar_orgao_invalid_cnpj(self) -> None:
        async with Client(mcp) as c:
            result = await c.call_tool("consultar_orgao", {"cnpj": "123"})
            assert "CNPJ inválido" in result.data

    @pytest.mark.asyncio
    async def test_buscar_pca_e2e(self) -> None:
        mock_data = PcaResultado(total=0, pcas=[])
        with patch(
            f"{CLIENT_MODULE}.buscar_pca",
            new_callable=AsyncMock,
            return_value=mock_data,
        ):
            async with Client(mcp) as c:
                result = await c.call_tool("buscar_pca", {"ano": 2025})
                assert "Nenhum PCA encontrado" in result.data

    @pytest.mark.asyncio
    async def test_consultar_contratacao_detalhe_e2e(self) -> None:
        mock_data = Contratacao(
            orgao_nome="Teste Órgão",
            objeto="Contratação teste",
            modalidade_id=6,
            situacao_nome="Publicada",
        )
        with patch(
            f"{CLIENT_MODULE}.consultar_contratacao_detalhe",
            new_callable=AsyncMock,
            return_value=mock_data,
        ):
            async with Client(mcp) as c:
                result = await c.call_tool(
                    "consultar_contratacao_detalhe",
                    {"cnpj": "00394460000141", "ano": 2024, "sequencial": 1},
                )
                assert "Contratação teste" in result.data
