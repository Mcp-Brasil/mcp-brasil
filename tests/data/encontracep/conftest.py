"""Shared fixtures for Encontra CEP tests."""

from typing import Any

import pytest

SAMPLE: dict[str, Any] = {
    "cep": "01310100",
    "cepFormatado": "01310-100",
    "endereco": {
        "logradouro": "Avenida Paulista",
        "complemento": "de 612 a 1510 - lado par",
        "bairro": "Bela Vista",
    },
    "municipio": {"nome": "São Paulo", "uf": "SP", "ibge": 3550308},
    "localizacao": {"lat": -23.564774, "lon": -46.65241, "raioM": 458},
    "enderecosCenso2022": 1811,
    "escolas": [],
    "saude": [
        {
            "nome": "Hospital Sancta Maggiore",
            "tipo": "Hospital",
            "distanciaM": 300,
            "mesmoCep": False,
            "lat": -23.567284,
            "lon": -46.650834,
        }
    ],
    "fontes": ["Rua, bairro e complemento: DNE (Correios)"],
    "documentacao": "https://encontracep.com.br/desenvolvedores/",
}


@pytest.fixture
def sample_response() -> dict[str, Any]:
    return SAMPLE
