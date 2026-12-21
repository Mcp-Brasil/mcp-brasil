"""Falha da fonte não pode virar resultado vazio (issue #62).

Cada caminho tem um teste de falha (HTTP, timeout, formato inesperado, chave
ausente) e um de resultado vazio legítimo.
"""

from typing import Any
from unittest.mock import patch

import httpx
import pytest
import respx
from fastmcp import Client

from mcp_brasil.data.dados_gov_br import client
from mcp_brasil.data.dados_gov_br.constants import (
    CONJUNTOS_URL,
    ORGANIZACAO_URL,
    REUSO_URL,
    REUSOS_URL,
    TAGS_URL,
    TEMAS_URL,
)
from mcp_brasil.data.dados_gov_br.server import mcp
from mcp_brasil.exceptions import AuthError, HttpClientError

API_KEY_PATCH = patch.dict("os.environ", {"DADOS_GOV_BR_API_KEY": "test-key"})
NO_SLEEP = patch("mcp_brasil._shared.http_client.asyncio.sleep")


def setup_module() -> None:
    API_KEY_PATCH.start()
    NO_SLEEP.start()


def teardown_module() -> None:
    NO_SLEEP.stop()
    API_KEY_PATCH.stop()


# (função do client, URL mockada, kwargs)
LISTAGENS = [
    (client.buscar_conjuntos, CONJUNTOS_URL, {}),
    (client.listar_organizacoes, ORGANIZACAO_URL, {}),
    (client.listar_temas, TEMAS_URL, {}),
    (client.buscar_tags, TAGS_URL, {"nome": "saude"}),
    (client.listar_reusos, REUSOS_URL, {}),
    (client.listar_formatos, f"{CONJUNTOS_URL}/formatos", {}),
    (client.listar_ods, f"{CONJUNTOS_URL}/objetivos-desenvolvimento-sustentavel", {}),
    (client.listar_observancia_legal, f"{CONJUNTOS_URL}/observancia-legal", {}),
    (client.listar_tags_conjunto, f"{CONJUNTOS_URL}/abc/tag", {"conjunto_id": "abc"}),
]
DETALHES = [
    (client.detalhar_conjunto, f"{CONJUNTOS_URL}/abc", "abc"),
    (client.detalhar_organizacao, f"{ORGANIZACAO_URL}/abc", "abc"),
    (client.detalhar_reuso, f"{REUSO_URL}/abc", "abc"),
]
IDS_LISTAGENS = [f.__name__ for f, _, _ in LISTAGENS]
IDS_DETALHES = [f.__name__ for f, _, _ in DETALHES]


class TestListagensFalhaDaFonte:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "kwargs"), LISTAGENS, ids=IDS_LISTAGENS)
    @respx.mock
    async def test_http_503_raises_with_source(
        self, func: Any, url: str, kwargs: dict[str, Any]
    ) -> None:
        respx.get(url).mock(return_value=httpx.Response(503, text="down"))
        with pytest.raises(HttpClientError, match=r"dados\.gov\.br") as exc:
            await func(**kwargs)
        assert exc.value.status_code == 503
        assert "falha da fonte" in str(exc.value)
        assert "tentar de novo" in str(exc.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "kwargs"), LISTAGENS, ids=IDS_LISTAGENS)
    @respx.mock
    async def test_waf_403_raises(self, func: Any, url: str, kwargs: dict[str, Any]) -> None:
        respx.get(url).mock(return_value=httpx.Response(403, text="<html>blocked</html>"))
        with pytest.raises(HttpClientError) as exc:
            await func(**kwargs)
        assert exc.value.status_code == 403
        assert "não deve resolver" in str(exc.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "kwargs"), LISTAGENS, ids=IDS_LISTAGENS)
    @respx.mock
    async def test_timeout_raises(self, func: Any, url: str, kwargs: dict[str, Any]) -> None:
        respx.get(url).mock(side_effect=httpx.ReadTimeout("lento"))
        with pytest.raises(HttpClientError, match="falha da fonte"):
            await func(**kwargs)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "kwargs"), LISTAGENS, ids=IDS_LISTAGENS)
    @respx.mock
    async def test_non_json_raises(self, func: Any, url: str, kwargs: dict[str, Any]) -> None:
        respx.get(url).mock(return_value=httpx.Response(200, text="<html>manutenção</html>"))
        with pytest.raises(HttpClientError, match="falha da fonte"):
            await func(**kwargs)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "kwargs"), LISTAGENS, ids=IDS_LISTAGENS)
    @respx.mock
    async def test_unexpected_shape_raises(
        self, func: Any, url: str, kwargs: dict[str, Any]
    ) -> None:
        respx.get(url).mock(return_value=httpx.Response(200, json={"erro": "token expirado"}))
        with pytest.raises(HttpClientError, match="formato inesperado"):
            await func(**kwargs)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "kwargs"), LISTAGENS, ids=IDS_LISTAGENS)
    @respx.mock
    async def test_empty_list_is_legit_empty(
        self, func: Any, url: str, kwargs: dict[str, Any]
    ) -> None:
        respx.get(url).mock(return_value=httpx.Response(200, json=[]))
        result = await func(**kwargs)
        items = getattr(result, "conjuntos", getattr(result, "organizacoes", result))
        assert items == []


class TestDetalhesFalhaDaFonte:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "arg"), DETALHES, ids=IDS_DETALHES)
    @respx.mock
    async def test_http_500_raises(self, func: Any, url: str, arg: str) -> None:
        respx.get(url).mock(return_value=httpx.Response(500, text="erro"))
        with pytest.raises(HttpClientError, match="falha da fonte"):
            await func(arg)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "arg"), DETALHES, ids=IDS_DETALHES)
    @respx.mock
    async def test_404_is_not_found(self, func: Any, url: str, arg: str) -> None:
        respx.get(url).mock(return_value=httpx.Response(404, text="não encontrado"))
        assert await func(arg) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "arg"), DETALHES, ids=IDS_DETALHES)
    @respx.mock
    async def test_list_instead_of_object_raises(self, func: Any, url: str, arg: str) -> None:
        respx.get(url).mock(return_value=httpx.Response(200, json=["x"]))
        with pytest.raises(HttpClientError, match="formato inesperado"):
            await func(arg)


class TestChaveAusente:
    @pytest.mark.asyncio
    async def test_missing_key_is_auth_error_not_empty(self) -> None:
        """Antes a busca sem chave devolvia "Nenhum conjunto de dados encontrado"."""
        with (
            patch.dict("os.environ", {"DADOS_GOV_BR_API_KEY": ""}),
            pytest.raises(AuthError, match="DADOS_GOV_BR_API_KEY"),
        ):
            await client.buscar_conjuntos()


class TestToolE2E:
    @pytest.mark.asyncio
    @respx.mock
    async def test_failure_is_tool_error(self) -> None:
        respx.get(CONJUNTOS_URL).mock(return_value=httpx.Response(502, text="bad gateway"))
        async with Client(mcp) as c:
            result = await c.call_tool("buscar_conjuntos", {"nome": "saude"}, raise_on_error=False)
        assert result.is_error
        texto = result.content[0].text  # type: ignore[union-attr]
        assert "dados.gov.br" in texto
        assert "falha da fonte" in texto
        assert "Nenhum" not in texto

    @pytest.mark.asyncio
    @respx.mock
    async def test_legit_empty_says_nenhum(self) -> None:
        respx.get(CONJUNTOS_URL).mock(
            return_value=httpx.Response(200, json={"totalRegistros": 0, "registros": []})
        )
        async with Client(mcp) as c:
            result = await c.call_tool("buscar_conjuntos", {"nome": "xyz"})
        assert not result.is_error
        assert "Nenhum conjunto de dados encontrado" in result.data
