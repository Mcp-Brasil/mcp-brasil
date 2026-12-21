"""Shared async HTTP client for mcp-brasil.

Provides a configured httpx.AsyncClient factory and a fetch helper
with retry + exponential backoff for transient errors (5xx, 429, timeouts).

Usage:
    from mcp_brasil._shared.http_client import create_client, http_get

    # Option 1: client factory (for multiple requests in a feature client)
    async with create_client(base_url="https://api.example.com") as client:
        response = await client.get("/endpoint")

    # Option 2: one-shot fetch with automatic retry
    data = await http_get("https://api.example.com/endpoint")
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from mcp_brasil.exceptions import HttpClientError
from mcp_brasil.settings import HTTP_BACKOFF_BASE, HTTP_MAX_RETRIES, HTTP_TIMEOUT, USER_AGENT

logger = logging.getLogger(__name__)

# Status codes that trigger a retry
_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def create_client(
    base_url: str = "",
    timeout: float | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.AsyncClient:
    """Create a configured httpx.AsyncClient.

    Args:
        base_url: Base URL for all requests.
        timeout: Request timeout in seconds. Default: settings.HTTP_TIMEOUT.
        headers: Extra headers to merge with defaults.

    Returns:
        Configured httpx.AsyncClient (use as async context manager).
    """
    default_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    if headers:
        default_headers.update(headers)

    return httpx.AsyncClient(
        base_url=base_url,
        timeout=httpx.Timeout(timeout or HTTP_TIMEOUT),
        headers=default_headers,
        follow_redirects=True,
    )


def _parse_json_response(response: httpx.Response, url: str) -> Any:
    """Parse JSON from an HTTP response, handling empty/204 bodies cleanly."""
    if response.status_code == 204 or not response.content.strip():
        return None
    try:
        return response.json()
    except ValueError as exc:
        raise HttpClientError(
            f"Invalid JSON response from {url} (HTTP {response.status_code}): "
            f"{response.text[:200]}"
        ) from exc


async def http_get(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
) -> Any:
    """Make a GET request with retry + exponential backoff.

    Retries on: HTTP 429/5xx, timeouts, and connection errors.
    Does NOT retry on 4xx (except 429) — those are client errors.

    Args:
        url: Full URL to request.
        params: Query parameters.
        headers: Extra headers (merged with defaults).
        timeout: Request timeout in seconds.
        max_retries: Max retry attempts. Default: settings.HTTP_MAX_RETRIES.

    Returns:
        Parsed JSON response, or None for HTTP 204 / empty body.

    Raises:
        HttpClientError: On non-retryable errors, invalid JSON, or exhausted retries.
    """
    retries = max_retries if max_retries is not None else HTTP_MAX_RETRIES
    last_error: Exception | None = None

    async with create_client(timeout=timeout, headers=headers) as client:
        for attempt in range(retries + 1):
            try:
                response = await client.get(url, params=params)

                if response.status_code in _RETRYABLE_STATUS_CODES:
                    if attempt < retries:
                        wait = HTTP_BACKOFF_BASE * (2**attempt)
                        logger.warning(
                            "Retry %d/%d for %s (HTTP %d), waiting %.1fs",
                            attempt + 1,
                            retries,
                            url,
                            response.status_code,
                            wait,
                        )
                        await asyncio.sleep(wait)
                        continue
                    # Last attempt still failed with retryable status
                    raise HttpClientError(
                        f"Request to {url} failed after {retries + 1} attempts "
                        f"(last: HTTP {response.status_code})",
                        status_code=response.status_code,
                    )

                response.raise_for_status()
                return _parse_json_response(response, url)

            except httpx.HTTPStatusError as exc:
                raise HttpClientError(
                    f"HTTP {exc.response.status_code} from {url}: {exc.response.text[:200]}",
                    status_code=exc.response.status_code,
                ) from exc

            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_error = exc
                if attempt < retries:
                    wait = HTTP_BACKOFF_BASE * (2**attempt)
                    logger.warning(
                        "Request to %s failed (attempt %d/%d): %s, waiting %.1fs",
                        url,
                        attempt + 1,
                        retries,
                        type(exc).__name__,
                        wait,
                    )
                    await asyncio.sleep(wait)
                    continue

    raise HttpClientError(f"Request to {url} failed after {retries + 1} attempts") from last_error


async def http_post(
    url: str,
    *,
    json_body: Any | None = None,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
) -> Any:
    """Make a POST request with retry + exponential backoff.

    Retries on: HTTP 429/5xx, timeouts, and connection errors.

    Args:
        url: Full URL to request.
        json_body: JSON body to send.
        params: Query parameters.
        headers: Extra headers (merged with defaults).
        timeout: Request timeout in seconds.
        max_retries: Max retry attempts. Default: settings.HTTP_MAX_RETRIES.

    Returns:
        Parsed JSON response, or None for HTTP 204 / empty body.

    Raises:
        HttpClientError: On non-retryable errors, invalid JSON, or exhausted retries.
    """
    retries = max_retries if max_retries is not None else HTTP_MAX_RETRIES
    last_error: Exception | None = None

    async with create_client(timeout=timeout, headers=headers) as client:
        for attempt in range(retries + 1):
            try:
                response = await client.post(url, json=json_body, params=params)

                if response.status_code in _RETRYABLE_STATUS_CODES:
                    if attempt < retries:
                        wait = HTTP_BACKOFF_BASE * (2**attempt)
                        logger.warning(
                            "Retry %d/%d for %s (HTTP %d), waiting %.1fs",
                            attempt + 1,
                            retries,
                            url,
                            response.status_code,
                            wait,
                        )
                        await asyncio.sleep(wait)
                        continue
                    raise HttpClientError(
                        f"Request to {url} failed after {retries + 1} attempts "
                        f"(last: HTTP {response.status_code})",
                        status_code=response.status_code,
                    )

                response.raise_for_status()
                return _parse_json_response(response, url)

            except httpx.HTTPStatusError as exc:
                raise HttpClientError(
                    f"HTTP {exc.response.status_code} from {url}: {exc.response.text[:200]}",
                    status_code=exc.response.status_code,
                ) from exc

            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_error = exc
                if attempt < retries:
                    wait = HTTP_BACKOFF_BASE * (2**attempt)
                    logger.warning(
                        "Request to %s failed (attempt %d/%d): %s, waiting %.1fs",
                        url,
                        attempt + 1,
                        retries,
                        type(exc).__name__,
                        wait,
                    )
                    await asyncio.sleep(wait)
                    continue

    raise HttpClientError(f"Request to {url} failed after {retries + 1} attempts") from last_error


# --- Falha da fonte ≠ resultado vazio (issue #62) ----------------------------

# Status em que repetir a chamada mais tarde costuma resolver.
_TRANSIENT_STATUS_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})


def retry_hint(status_code: int | None) -> str:
    """Dica curta, em PT-BR, sobre valer a pena tentar de novo.

    ``None`` é falha sem resposta HTTP (timeout, conexão, JSON inválido ou
    formato inesperado), que em geral é passageira.
    """
    if status_code is None or status_code in _TRANSIENT_STATUS_CODES:
        return "Vale tentar de novo em alguns minutos."
    if status_code in (401, 403):
        return (
            "A fonte recusou o acesso (chave de API inválida ou bloqueio do firewall "
            "da fonte); repetir a mesma chamada não deve resolver."
        )
    return "Repetir a mesma chamada não deve resolver; confira os parâmetros."


def source_failure(
    fonte: str,
    exc: HttpClientError,
    *,
    ausencia: str = "dados",
) -> HttpClientError:
    """Reembala uma falha de requisição com a fonte nomeada.

    O texto diz qual fonte falhou, o que aconteceu, que isso não é ausência de
    dados e se vale tentar de novo. Mantém o ``status_code`` original.

    Args:
        fonte: Nome e host da fonte (ex: "Senado (legis.senado.leg.br)").
        exc: Erro original de ``http_get``/``http_post``.
        ausencia: O que o usuário poderia achar que não existe (ex: "sanções").
    """
    return HttpClientError(
        f"{fonte} indisponível: {exc}. Isso é falha da fonte, não ausência de {ausencia}. "
        f"{retry_hint(exc.status_code)}",
        status_code=exc.status_code,
    )


def unexpected_response(
    fonte: str,
    detalhe: str,
    *,
    ausencia: str = "dados",
) -> HttpClientError:
    """Erro para resposta 200 em formato que o cliente não reconhece.

    Usado quando a fonte responde, mas sem o envelope esperado (página de
    erro em JSON, mudança de formato da API). Sem isso o cliente devolveria
    lista vazia e a tool diria "nenhum resultado".
    """
    return HttpClientError(
        f"{fonte} devolveu uma resposta em formato inesperado ({detalhe}). "
        f"Isso é falha da fonte, não ausência de {ausencia}. {retry_hint(None)}"
    )
