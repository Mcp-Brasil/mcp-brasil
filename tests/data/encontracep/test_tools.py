"""Tests for the Encontra CEP tool functions."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mcp_brasil.data.encontracep.schemas import CepInfo
from mcp_brasil.data.encontracep.tools import consultar_cep_detalhado
from mcp_brasil.exceptions import HttpClientError

CLIENT_MODULE = "mcp_brasil.data.encontracep.client"


def _ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.info = AsyncMock()
    return ctx


@pytest.mark.asyncio
async def test_formata_resposta_completa(sample_response: dict[str, Any]) -> None:
    info = CepInfo.model_validate(sample_response)
    with patch(f"{CLIENT_MODULE}.consultar_cep", new_callable=AsyncMock, return_value=info):
        out = await consultar_cep_detalhado("01310100", _ctx())
    assert "Avenida Paulista" in out
    assert "São Paulo/SP" in out
    assert "3550308" in out
    assert "-23.564774, -46.65241" in out
    assert "1.811" in out
    assert "Hospital Sancta Maggiore (Hospital) — ~300 m" in out
    assert "nenhum registro a até 500 m" in out
    assert "encontracep.com.br/desenvolvedores" in out


@pytest.mark.asyncio
async def test_resposta_minima() -> None:
    info = CepInfo.model_validate(
        {"cep": "69900000", "municipio": {"nome": "Rio Branco", "uf": "AC"}}
    )
    with patch(f"{CLIENT_MODULE}.consultar_cep", new_callable=AsyncMock, return_value=info):
        out = await consultar_cep_detalhado("69900000", _ctx())
    assert "Rio Branco/AC" in out
    assert "Coordenadas" not in out


@pytest.mark.asyncio
async def test_cep_inexistente_vira_mensagem() -> None:
    erro = HttpClientError("HTTP 404 from https://encontracep.com.br/api/v1/cep/00000000: {}")
    with patch(f"{CLIENT_MODULE}.consultar_cep", new_callable=AsyncMock, side_effect=erro):
        out = await consultar_cep_detalhado("00000-000", _ctx())
    assert out == "CEP 00000-000 não encontrado no Encontra CEP."


@pytest.mark.asyncio
async def test_falha_da_fonte_vira_mensagem() -> None:
    erro = HttpClientError("Request to https://encontracep.com.br failed after 4 attempts")
    with patch(f"{CLIENT_MODULE}.consultar_cep", new_callable=AsyncMock, side_effect=erro):
        out = await consultar_cep_detalhado("01310100", _ctx())
    assert "Não foi possível consultar o CEP 01310100" in out


@pytest.mark.asyncio
async def test_cep_mal_formado_vira_mensagem() -> None:
    out = await consultar_cep_detalhado("123", _ctx())
    assert "CEP inválido" in out
