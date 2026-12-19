"""HTTP client for the Encontra CEP API.

Endpoints:
    - /cep/{cep}  → consultar_cep
"""

from __future__ import annotations

import re
from typing import Any

from mcp_brasil._shared.http_client import http_get
from mcp_brasil._shared.rate_limiter import RateLimiter

from .constants import CEP_URL, RATE_LIMIT_PERIOD, RATE_LIMIT_REQUESTS
from .schemas import CepInfo

_rate_limiter = RateLimiter(max_requests=RATE_LIMIT_REQUESTS, period=RATE_LIMIT_PERIOD)


def normalizar_cep(cep: str) -> str:
    """Remove tudo que não for dígito e valida os 8 dígitos do CEP."""
    clean = re.sub(r"\D", "", cep)
    if len(clean) != 8:
        raise ValueError(f"CEP inválido: '{cep}'. Informe 8 dígitos (ex: 01310-100).")
    return clean


async def _get(url: str) -> Any:
    """Rate-limited GET wrapper."""
    async with _rate_limiter:
        return await http_get(url)


async def consultar_cep(cep: str) -> CepInfo:
    """Fetch address, coordinates and nearby points for a CEP."""
    data: dict[str, Any] = await _get(f"{CEP_URL}/{normalizar_cep(cep)}")
    return CepInfo.model_validate(data)
