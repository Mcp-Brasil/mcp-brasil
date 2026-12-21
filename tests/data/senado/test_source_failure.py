"""Falha da fonte não pode virar resultado vazio no Senado (issue #62)."""

import contextlib
from typing import Any
from unittest.mock import patch

import httpx
import pytest
import respx
from fastmcp import Client

from mcp_brasil.data.senado import client
from mcp_brasil.data.senado.constants import (
    BLOCOS_URL,
    COMISSAO_URL,
    COMISSOES_URL,
    EMENDAS_URL,
    LIDERANCAS_URL,
    MATERIA_URL,
    MATERIAS_URL,
    RELATORIAS_URL,
    SENADORES_LISTA_URL,
    SENADORES_URL,
    VOTACOES_URL,
)
from mcp_brasil.data.senado.server import mcp
from mcp_brasil.exceptions import HttpClientError

NO_SLEEP = patch("mcp_brasil._shared.http_client.asyncio.sleep")
# Muitas requisições simuladas: o limite de 60 req/min do client só atrasaria os testes.
NO_RATE_LIMIT = patch.object(client, "_rate_limiter", contextlib.nullcontext())


def setup_module() -> None:
    NO_SLEEP.start()
    NO_RATE_LIMIT.start()


def teardown_module() -> None:
    NO_RATE_LIMIT.stop()
    NO_SLEEP.stop()


# (função, URL, args, envelope vazio legítimo)
ENVELOPADOS: list[tuple[Any, str, tuple[str, ...], dict[str, Any]]] = [
    (
        client.listar_senadores,
        SENADORES_LISTA_URL,
        (),
        {"ListaParlamentarEmExercicio": {"Parlamentares": {}}},
    ),
    (
        client.buscar_senador_por_nome,
        SENADORES_LISTA_URL,
        ("Fulano",),
        {"ListaParlamentarEmExercicio": {"Parlamentares": {}}},
    ),
    (
        client.votacoes_senador,
        f"{SENADORES_URL}/5012/votacoes",
        ("5012",),
        {"VotacaoParlamentar": {"Parlamentar": {}}},
    ),
    (
        client.buscar_materias,
        MATERIAS_URL,
        (),
        {"PesquisaBasicaMateria": {"Materias": {}}},
    ),
    (
        client.tramitacao_materia,
        f"{MATERIA_URL}/movimentacoes/1",
        ("1",),
        {"MovimentacaoMateria": {"Materia": {}}},
    ),
    (
        client.textos_materia,
        f"{MATERIA_URL}/textos/1",
        ("1",),
        {"TextoMateria": {"Materia": {}}},
    ),
    (
        client.votos_materia,
        f"{MATERIA_URL}/votacoes/1",
        ("1",),
        {"VotacaoMateria": {"Materia": {}}},
    ),
    (client.listar_comissoes, COMISSOES_URL, (), {"ListaColegiados": {"Colegiados": {}}}),
    (
        client.membros_comissao,
        f"{COMISSAO_URL}/38/membros",
        ("38",),
        {"ComposicaoComissao": {"Comissao": {}}},
    ),
    (client.listar_blocos, BLOCOS_URL, (), {"ListaBlocoParlamentar": {"Blocos": {}}}),
]
PLANOS: list[tuple[Any, str, tuple[str, ...]]] = [
    (client.listar_votacoes, VOTACOES_URL, ("2025",)),
    (client.votacoes_recentes, VOTACOES_URL, ("20250610",)),
    (client.emendas_materia, EMENDAS_URL, ("1",)),
    (client.listar_liderancas, LIDERANCAS_URL, ()),
    (client.relatorias_senador, RELATORIAS_URL, ("5012",)),
]
IDS_ENV = [f.__name__ for f, *_ in ENVELOPADOS]
IDS_PLANOS = [f.__name__ for f, *_ in PLANOS]
TODOS = [(f, u, a) for f, u, a, _ in ENVELOPADOS] + PLANOS
IDS_TODOS = IDS_ENV + IDS_PLANOS


class TestFalhaHttp:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "args"), TODOS, ids=IDS_TODOS)
    @respx.mock
    async def test_http_503_names_source(self, func: Any, url: str, args: tuple[str, ...]) -> None:
        respx.get(url).mock(return_value=httpx.Response(503, text="down"))
        with pytest.raises(HttpClientError, match=r"legis\.senado\.leg\.br") as exc:
            await func(*args)
        assert exc.value.status_code == 503
        assert "falha da fonte" in str(exc.value)
        assert "tentar de novo" in str(exc.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "args"), TODOS, ids=IDS_TODOS)
    @respx.mock
    async def test_timeout_raises(self, func: Any, url: str, args: tuple[str, ...]) -> None:
        respx.get(url).mock(side_effect=httpx.ConnectTimeout("lento"))
        with pytest.raises(HttpClientError, match="falha da fonte"):
            await func(*args)


class TestFormatoInesperado:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "args"), TODOS, ids=IDS_TODOS)
    @respx.mock
    async def test_error_object_raises(self, func: Any, url: str, args: tuple[str, ...]) -> None:
        """Objeto de erro com HTTP 200 não vira lista vazia nem linha fantasma."""
        respx.get(url).mock(
            return_value=httpx.Response(200, json={"status": 500, "detail": "Erro interno"})
        )
        with pytest.raises(HttpClientError, match="formato inesperado"):
            await func(*args)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "args", "vazio"), ENVELOPADOS, ids=IDS_ENV)
    @respx.mock
    async def test_empty_envelope_is_legit_empty(
        self, func: Any, url: str, args: tuple[str, ...], vazio: dict[str, Any]
    ) -> None:
        respx.get(url).mock(return_value=httpx.Response(200, json=vazio))
        assert await func(*args) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("func", "url", "args"), PLANOS, ids=IDS_PLANOS)
    @respx.mock
    async def test_empty_list_is_legit_empty(
        self, func: Any, url: str, args: tuple[str, ...]
    ) -> None:
        respx.get(url).mock(return_value=httpx.Response(200, json=[]))
        assert await func(*args) == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_single_item_object_still_accepted(self) -> None:
        """Objeto solto com a chave do item continua valendo como 1 resultado."""
        respx.get(LIDERANCAS_URL).mock(
            return_value=httpx.Response(
                200, json={"codigoParlamentar": 1, "nomeParlamentar": "Fulano"}
            )
        )
        result = await client.listar_liderancas()
        assert len(result) == 1
        assert result[0].nome_parlamentar == "Fulano"


class TestDetalhes:
    @pytest.mark.asyncio
    @respx.mock
    async def test_404_is_not_found(self) -> None:
        respx.get(f"{SENADORES_URL}/99999").mock(return_value=httpx.Response(404, json={}))
        assert await client.obter_senador("99999") is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_materia_404_is_not_found(self) -> None:
        respx.get(f"{MATERIA_URL}/1").mock(return_value=httpx.Response(404, json={}))
        assert await client.obter_materia("1") is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_detail_500_raises(self) -> None:
        respx.get(f"{SENADORES_URL}/5012").mock(return_value=httpx.Response(500, text="x"))
        with pytest.raises(HttpClientError, match="falha da fonte"):
            await client.obter_senador("5012")


class TestToolE2E:
    @pytest.mark.asyncio
    @respx.mock
    async def test_failure_is_tool_error(self) -> None:
        respx.get(SENADORES_LISTA_URL).mock(return_value=httpx.Response(503, text="down"))
        async with Client(mcp) as c:
            result = await c.call_tool("listar_senadores", {}, raise_on_error=False)
        assert result.is_error
        texto = result.content[0].text  # type: ignore[union-attr]
        assert "Senado" in texto
        assert "falha da fonte" in texto
        assert "Nenhum" not in texto

    @pytest.mark.asyncio
    @respx.mock
    async def test_unexpected_shape_is_tool_error(self) -> None:
        respx.get(MATERIAS_URL).mock(
            return_value=httpx.Response(200, json={"detail": "Bad request", "status": 400})
        )
        async with Client(mcp) as c:
            result = await c.call_tool("buscar_materia", {"ano": "2025"}, raise_on_error=False)
        assert result.is_error
        assert "formato inesperado" in result.content[0].text  # type: ignore[union-attr]
