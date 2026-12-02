"""Shared async HTTP client for mcp-brasil.

Provides a configured httpx.AsyncClient factory and fetch helpers
with retry + exponential backoff for transient errors (5xx, 429, timeouts).

Usage:
    from mcp_brasil._shared.http_client import create_client, http_get, http_get_text

    # Option 1: client factory (for multiple requests in a feature client)
    async with create_client(base_url="https://api.example.com") as client:
        response = await client.get("/endpoint")

    # Option 2: one-shot JSON fetch with automatic retry
    data = await http_get("https://api.example.com/endpoint")

    # Option 3: one-shot raw bytes/text fetch (CSV, ZIP, XML)
    csv_text = await http_get_text("https://example.com/dados.csv")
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
    verify: bool | str = True,
) -> httpx.AsyncClient:
    """Create a configured httpx.AsyncClient.

    Args:
        base_url: Base URL for all requests.
        timeout: Request timeout in seconds. Default: settings.HTTP_TIMEOUT.
        headers: Extra headers to merge with defaults.
        verify: TLS certificate verification flag or CA bundle path.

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
        verify=verify,
    )


async def _request_with_retry(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: Any | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    verify: bool | str = True,
) -> httpx.Response:
    """Execute an HTTP request with retry + exponential backoff."""
    retries = max_retries if max_retries is not None else HTTP_MAX_RETRIES
    last_error: Exception | None = None

    async with create_client(timeout=timeout, headers=headers, verify=verify) as client:
        for attempt in range(retries + 1):
            try:
                if method == "POST":
                    response = await client.post(url, json=json_body, params=params)
                else:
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
                    raise HttpClientError(
                        f"Request to {url} failed after {retries + 1} attempts "
                        f"(last: HTTP {response.status_code})"
                    )

                response.raise_for_status()
                return response

            except httpx.HTTPStatusError as exc:
                raise HttpClientError(
                    f"HTTP {exc.response.status_code} from {url}: {exc.response.text[:200]}"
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


async def http_get(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    verify: bool | str = True,
) -> Any:
    """Make a GET request with retry + exponential backoff and parse JSON.

    Retries on: HTTP 429/5xx, timeouts, and connection errors.
    Does NOT retry on 4xx (except 429) — those are client errors.

    Args:
        url: Full URL to request.
        params: Query parameters.
        headers: Extra headers (merged with defaults).
        timeout: Request timeout in seconds.
        max_retries: Max retry attempts. Default: settings.HTTP_MAX_RETRIES.
        verify: TLS verification flag or CA bundle path.

    Returns:
        Parsed JSON response.

    Raises:
        HttpClientError: On non-retryable errors or exhausted retries.
    """
    response = await _request_with_retry(
        "GET",
        url,
        params=params,
        headers=headers,
        timeout=timeout,
        max_retries=max_retries,
        verify=verify,
    )
    return response.json()


async def http_get_bytes(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    verify: bool | str = True,
) -> bytes:
    """Make a GET request with retry + exponential backoff and return raw bytes.

    Useful for CSV, ZIP, XML, or other non-JSON payloads.

    Args:
        url: Full URL to request.
        params: Query parameters.
        headers: Extra headers (defaults to Accept: */*).
        timeout: Request timeout in seconds.
        max_retries: Max retry attempts. Default: settings.HTTP_MAX_RETRIES.
        verify: TLS verification flag or CA bundle path.

    Returns:
        Raw response body bytes.

    Raises:
        HttpClientError: On non-retryable errors or exhausted retries.
    """
    merged_headers = {"Accept": "*/*"}
    if headers:
        merged_headers.update(headers)

    response = await _request_with_retry(
        "GET",
        url,
        params=params,
        headers=merged_headers,
        timeout=timeout,
        max_retries=max_retries,
        verify=verify,
    )
    return response.content


async def http_get_text(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    verify: bool | str = True,
    encoding: str = "utf-8",
    fallback_encoding: str = "latin-1",
) -> str:
    """Make a GET request with retry + exponential backoff and decode text.

    Tries ``encoding`` first and falls back to ``fallback_encoding`` on
    UnicodeDecodeError (common in Brazilian government CSV exports).

    Args:
        url: Full URL to request.
        params: Query parameters.
        headers: Extra headers (defaults to Accept: text/plain, text/csv, */*).
        timeout: Request timeout in seconds.
        max_retries: Max retry attempts. Default: settings.HTTP_MAX_RETRIES.
        verify: TLS verification flag or CA bundle path.
        encoding: Primary text encoding (default: "utf-8").
        fallback_encoding: Fallback encoding on decode failure (default: "latin-1").

    Returns:
        Decoded text response.
    """
    merged_headers = {"Accept": "text/csv, text/plain, */*"}
    if headers:
        merged_headers.update(headers)

    raw = await http_get_bytes(
        url,
        params=params,
        headers=merged_headers,
        timeout=timeout,
        max_retries=max_retries,
        verify=verify,
    )
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError:
        return raw.decode(fallback_encoding, errors="replace")


async def http_post(
    url: str,
    *,
    json_body: Any | None = None,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    verify: bool | str = True,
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
        verify: TLS verification flag or CA bundle path.

    Returns:
        Parsed JSON response.

    Raises:
        HttpClientError: On non-retryable errors or exhausted retries.
    """
    response = await _request_with_retry(
        "POST",
        url,
        params=params,
        json_body=json_body,
        headers=headers,
        timeout=timeout,
        max_retries=max_retries,
        verify=verify,
    )
    return response.json()
