"""Falha da fonte não pode virar resultado vazio na Transparência (issue #62)."""

from unittest.mock import patch

import httpx
import pytest
import respx
from fastmcp import Client

from mcp_brasil.data.transparencia import client, tools
from mcp_brasil.data.transparencia.constants import (
    CONTRATO_DETALHE_URL,
    DESPESAS_URL,
    SANCOES_DATABASES,
)
from mcp_brasil.data.transparencia.server import mcp
from mcp_brasil.exceptions import HttpClientError

API_KEY_PATCH = patch.dict("os.environ", {"TRANSPARENCIA_API_KEY": "test-key"})
NO_SLEEP = patch("mcp_brasil._shared.http_client.asyncio.sleep")


def setup_module() -> None:
    API_KEY_PATCH.start()
    NO_SLEEP.start()


def teardown_module() -> None:
    NO_SLEEP.stop()
    API_KEY_PATCH.stop()


class TestDetalheFormatoInesperado:
    @pytest.mark.asyncio
    @respx.mock
    async def test_string_instead_of_object_raises(self) -> None:
        respx.get(CONTRATO_DETALHE_URL).mock(
            return_value=httpx.Response(200, json="Serviço em manutenção")
        )
        with pytest.raises(HttpClientError, match="formato inesperado"):
            await client.detalhar_contrato(123)

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_object_is_not_found(self) -> None:
        respx.get(CONTRATO_DETALHE_URL).mock(return_value=httpx.Response(200, json={}))
        assert await client.detalhar_contrato(123) is None


class TestFormatHttpError:
    def test_5xx_says_source_failure_and_retry(self) -> None:
        exc = HttpClientError(
            "Request to https://api/x failed after 3 attempts (last: HTTP 503)", status_code=503
        )
        msg = tools._format_http_error(exc, "consultar despesas")
        assert "Portal da Transparência" in msg
        assert "falha da fonte" in msg
        assert "tentar de novo" in msg

    def test_timeout_without_status_suggests_retry(self) -> None:
        exc = HttpClientError("Request to https://api/x failed after 3 attempts")
        msg = tools._format_http_error(exc, "consultar despesas")
        assert "falha da fonte" in msg
        assert "tentar de novo" in msg

    def test_unexpected_shape_message_is_not_duplicated(self) -> None:
        exc = client.unexpected_response(client.FONTE, "despesas: esperava lista, veio dict")
        msg = tools._format_http_error(exc, "consultar despesas")
        assert msg.count("falha da fonte") == 1

    def test_403_keeps_access_message(self) -> None:
        exc = HttpClientError("HTTP 403 from https://api/x: Forbidden", status_code=403)
        msg = tools._format_http_error(exc, "consultar despesas")
        assert "Acesso negado" in msg


class TestToolE2E:
    @pytest.mark.asyncio
    @respx.mock
    async def test_unexpected_shape_is_not_nenhum(self) -> None:
        respx.get(DESPESAS_URL).mock(
            return_value=httpx.Response(200, json={"erro": "limite de requisições"})
        )
        async with Client(mcp) as c:
            result = await c.call_tool(
                "consultar_despesas",
                {"mes_ano_inicio": "01/2024", "mes_ano_fim": "06/2024"},
                raise_on_error=False,
            )
        texto = result.content[0].text  # type: ignore[union-attr]
        assert "falha da fonte" in texto
        assert "Nenhum" not in texto

    @pytest.mark.asyncio
    @respx.mock
    async def test_sancoes_one_base_down_is_flagged(self) -> None:
        """CNEP fora do ar: a resposta não pode dizer que o CNPJ está limpo no CNEP."""
        for key, db in SANCOES_DATABASES.items():
            status = 503 if key == "cnep" else 200
            body = "down" if key == "cnep" else "[]"
            respx.get(db["url"]).mock(return_value=httpx.Response(status, text=body))
        async with Client(mcp) as c:
            result = await c.call_tool("buscar_sancoes", {"consulta": "00360305000104"})
        texto = result.data
        assert "bases consultadas: CEIS, CEPIM, CEAF" in texto
        assert "CNEP" in texto
        assert "falha da fonte" in texto

    @pytest.mark.asyncio
    @respx.mock
    async def test_sancoes_all_ok_and_empty_is_nenhuma(self) -> None:
        for db in SANCOES_DATABASES.values():
            respx.get(db["url"]).mock(return_value=httpx.Response(200, json=[]))
        async with Client(mcp) as c:
            result = await c.call_tool("buscar_sancoes", {"consulta": "00360305000104"})
        assert "Nenhuma sanção encontrada" in result.data
        assert "falha da fonte" not in result.data
