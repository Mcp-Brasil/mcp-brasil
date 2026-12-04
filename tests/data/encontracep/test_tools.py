"""Tests for the Encontra CEP tool functions."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mcp_brasil.data.encontracep.schemas import CepInfo
from mcp_brasil.data.encontracep.tools import consultar_cep_detalhado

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
