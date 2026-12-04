"""Tests for the Encontra CEP HTTP client."""

from typing import Any

import httpx
import pytest
import respx

from mcp_brasil._shared.rate_limiter import RateLimiter
from mcp_brasil.data.encontracep import client
from mcp_brasil.data.encontracep.constants import CEP_URL


class TestRateLimiter:
    def test_rate_limiter_config(self) -> None:
        assert isinstance(client._rate_limiter, RateLimiter)
        assert client._rate_limiter._max_requests == 60
        assert client._rate_limiter._period == 60.0


class TestNormalizarCep:
    def test_aceita_hifen(self) -> None:
        assert client.normalizar_cep("01310-100") == "01310100"

    def test_rejeita_tamanho_invalido(self) -> None:
        with pytest.raises(ValueError):
            client.normalizar_cep("1234")


class TestConsultarCep:
    @pytest.mark.asyncio
    @respx.mock
    async def test_sucesso(self, sample_response: dict[str, Any]) -> None:
        respx.get(f"{CEP_URL}/01310100").mock(
            return_value=httpx.Response(200, json=sample_response)
        )
        info = await client.consultar_cep("01310-100")
        assert info.municipio.ibge == 3550308
        assert info.localizacao is not None
        assert info.localizacao.raio_m == 458
        assert info.enderecos_censo_2022 == 1811
        assert info.saude[0].distancia_m == 300

    @pytest.mark.asyncio
    @respx.mock
    async def test_campos_opcionais_ausentes(self) -> None:
        respx.get(f"{CEP_URL}/69900000").mock(
            return_value=httpx.Response(
                200,
                json={"cep": "69900000", "municipio": {"nome": "Rio Branco", "uf": "AC"}},
            )
        )
        info = await client.consultar_cep("69900000")
        assert info.localizacao is None
        assert info.escolas == []
