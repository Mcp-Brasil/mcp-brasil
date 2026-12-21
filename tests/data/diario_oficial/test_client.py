"""Tests for the Diário Oficial HTTP client."""

from unittest.mock import patch

import httpx
import pytest
import respx

from mcp_brasil.data.diario_oficial import client
from mcp_brasil.data.diario_oficial.constants import CITIES_URL, GAZETTES_URL
from mcp_brasil.exceptions import HttpClientError

# ---------------------------------------------------------------------------
# buscar_diarios
# ---------------------------------------------------------------------------


class TestBuscarDiarios:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_gazettes(self) -> None:
        respx.get(GAZETTES_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "total_gazettes": 1,
                    "gazettes": [
                        {
                            "territory_id": "3550308",
                            "territory_name": "São Paulo",
                            "state_code": "SP",
                            "date": "2024-01-15",
                            "edition_number": "1234",
                            "is_extra_edition": False,
                            "url": "https://example.com/gazette.pdf",
                            "txt_url": "https://example.com/gazette.txt",
                            "excerpts": ["Trecho relevante"],
                            "highlight_texts": [],
                        }
                    ],
                },
            )
        )
        result = await client.buscar_diarios(querystring="licitação")
        assert result.total_gazettes == 1
        assert len(result.gazettes) == 1
        assert result.gazettes[0].territory_name == "São Paulo"
        assert result.gazettes[0].state_code == "SP"
        assert result.gazettes[0].date == "2024-01-15"
        assert result.gazettes[0].excerpts == ["Trecho relevante"]

    @pytest.mark.asyncio
    @respx.mock
    async def test_querystring_in_params(self) -> None:
        route = respx.get(GAZETTES_URL).mock(
            return_value=httpx.Response(
                200,
                json={"total_gazettes": 0, "gazettes": []},
            )
        )
        await client.buscar_diarios(querystring="contrato")
        req_url = str(route.calls[0].request.url)
        assert "querystring=contrato" in req_url

    @pytest.mark.asyncio
    @respx.mock
    async def test_territory_ids_in_params(self) -> None:
        route = respx.get(GAZETTES_URL).mock(
            return_value=httpx.Response(
                200,
                json={"total_gazettes": 0, "gazettes": []},
            )
        )
        await client.buscar_diarios(
            querystring="teste",
            territory_ids=["3550308", "3304557"],
        )
        req_url = str(route.calls[0].request.url)
        assert "territory_ids=3550308%2C3304557" in req_url or "territory_ids=" in req_url

    @pytest.mark.asyncio
    @respx.mock
    async def test_date_filters_in_params(self) -> None:
        route = respx.get(GAZETTES_URL).mock(
            return_value=httpx.Response(
                200,
                json={"total_gazettes": 0, "gazettes": []},
            )
        )
        await client.buscar_diarios(
            querystring="teste",
            since="2024-01-01",
            until="2024-12-31",
        )
        req_url = str(route.calls[0].request.url)
        assert "since=2024-01-01" in req_url
        assert "until=2024-12-31" in req_url

    @pytest.mark.asyncio
    @respx.mock
    async def test_advanced_params(self) -> None:
        route = respx.get(GAZETTES_URL).mock(
            return_value=httpx.Response(
                200,
                json={"total_gazettes": 0, "gazettes": []},
            )
        )
        await client.buscar_diarios(
            querystring="teste",
            excerpt_size=300,
            number_of_excerpts=5,
            sort_by="descending_date",
        )
        req_url = str(route.calls[0].request.url)
        assert "excerpt_size=300" in req_url
        assert "number_of_excerpts=5" in req_url
        assert "sort_by=descending_date" in req_url

    @pytest.mark.asyncio
    @respx.mock
    async def test_fuzzy_search_params(self) -> None:
        route = respx.get(GAZETTES_URL).mock(
            return_value=httpx.Response(
                200,
                json={"total_gazettes": 0, "gazettes": []},
            )
        )
        await client.buscar_diarios(querystring="teste", is_exact_search=False)
        req_url = str(route.calls[0].request.url)
        assert "pre_tags=" in req_url
        assert "post_tags=" in req_url

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_response(self) -> None:
        respx.get(GAZETTES_URL).mock(
            return_value=httpx.Response(
                200,
                json={"total_gazettes": 0, "gazettes": []},
            )
        )
        result = await client.buscar_diarios(querystring="nada")
        assert result.total_gazettes == 0
        assert result.gazettes == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_new_schema_fields_parsed(self) -> None:
        respx.get(GAZETTES_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "total_gazettes": 1,
                    "gazettes": [
                        {
                            "territory_id": "3550308",
                            "territory_name": "São Paulo",
                            "state_code": "SP",
                            "date": "2024-01-15",
                            "scraped_at": "2024-01-16T10:00:00",
                            "themes": ["saúde"],
                            "subthemes": ["vacinação"],
                        }
                    ],
                },
            )
        )
        result = await client.buscar_diarios(querystring="teste")
        g = result.gazettes[0]
        assert g.scraped_at == "2024-01-16T10:00:00"
        assert g.themes == ["saúde"]
        assert g.subthemes == ["vacinação"]


# ---------------------------------------------------------------------------
# buscar_cidades
# ---------------------------------------------------------------------------


class TestBuscarCidades:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_cities(self) -> None:
        respx.get(CITIES_URL).mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "territory_id": "3550308",
                        "territory_name": "São Paulo",
                        "state_code": "SP",
                        "publication_urls": [],
                        "level": "city",
                    },
                    {
                        "territory_id": "3549904",
                        "territory_name": "São José dos Campos",
                        "state_code": "SP",
                    },
                ],
            )
        )
        result = await client.buscar_cidades("São")
        assert len(result) == 2
        assert result[0].territory_id == "3550308"
        assert result[0].territory_name == "São Paulo"
        assert result[1].territory_name == "São José dos Campos"

    @pytest.mark.asyncio
    @respx.mock
    async def test_city_name_in_params(self) -> None:
        route = respx.get(CITIES_URL).mock(return_value=httpx.Response(200, json=[]))
        await client.buscar_cidades("Natal")
        req_url = str(route.calls[0].request.url)
        assert "city_name=Natal" in req_url

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_response(self) -> None:
        respx.get(CITIES_URL).mock(return_value=httpx.Response(200, json=[]))
        result = await client.buscar_cidades("Inexistente")
        assert result == []


# ---------------------------------------------------------------------------
# listar_cidades
# ---------------------------------------------------------------------------


class TestListarCidades:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_all_cities(self) -> None:
        respx.get(CITIES_URL).mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "territory_id": "3550308",
                        "territory_name": "São Paulo",
                        "state_code": "SP",
                    },
                ],
            )
        )
        result = await client.listar_cidades()
        assert len(result) == 1
        assert result[0].territory_id == "3550308"
        assert result[0].state_code == "SP"

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_response(self) -> None:
        respx.get(CITIES_URL).mock(return_value=httpx.Response(200, json=[]))
        result = await client.listar_cidades()
        assert result == []


def test_querido_diario_usa_host_novo() -> None:
    """api.queridodiario.ok.org.br morreu; a API mora em api.queridodiario.org.br."""
    assert GAZETTES_URL == "https://api.queridodiario.org.br/gazettes"
    assert CITIES_URL == "https://api.queridodiario.org.br/cities"


# ---------------------------------------------------------------------------
# Falha da fonte (issue #62): erro, nunca resultado vazio
# ---------------------------------------------------------------------------


class TestFalhaDaFonte:
    @pytest.mark.asyncio
    @respx.mock
    async def test_buscar_diarios_http_error_raises(self) -> None:
        respx.get(GAZETTES_URL).mock(return_value=httpx.Response(404, text="Not Found"))
        with pytest.raises(HttpClientError, match="Querido Diário") as exc:
            await client.buscar_diarios("licitação")
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    @respx.mock
    async def test_buscar_cidades_connection_error_raises(self) -> None:
        respx.get(CITIES_URL).mock(side_effect=httpx.ConnectError("tls handshake"))
        with (
            patch("mcp_brasil._shared.http_client.asyncio.sleep"),
            pytest.raises(HttpClientError, match="indisponível"),
        ):
            await client.buscar_cidades("Campinas")

    @pytest.mark.asyncio
    @respx.mock
    async def test_listar_cidades_html_raises(self) -> None:
        respx.get(CITIES_URL).mock(return_value=httpx.Response(200, text="<html>home</html>"))
        with pytest.raises(HttpClientError, match="Querido Diário"):
            await client.listar_cidades()
