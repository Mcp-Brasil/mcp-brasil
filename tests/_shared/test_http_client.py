"""Testes do HTTP client compartilhado."""

from unittest.mock import patch

import httpx
import pytest
import respx

from mcp_brasil._shared.http_client import (
    create_client,
    http_get,
    http_post,
    retry_hint,
    source_failure,
    unexpected_response,
)
from mcp_brasil.exceptions import HttpClientError


class TestCreateClient:
    def test_returns_async_client(self) -> None:
        client = create_client()
        assert isinstance(client, httpx.AsyncClient)

    def test_sets_default_headers(self) -> None:
        client = create_client()
        assert "mcp-brasil" in client.headers["user-agent"]
        assert client.headers["accept"] == "application/json"

    def test_custom_base_url(self) -> None:
        client = create_client(base_url="https://api.ibge.gov.br")
        assert str(client.base_url) == "https://api.ibge.gov.br"

    def test_custom_timeout(self) -> None:
        client = create_client(timeout=5.0)
        assert client.timeout.connect == 5.0

    def test_custom_headers_merged(self) -> None:
        client = create_client(headers={"X-Api-Key": "secret"})
        assert client.headers["x-api-key"] == "secret"
        assert "mcp-brasil" in client.headers["user-agent"]

    def test_follow_redirects_enabled(self) -> None:
        client = create_client()
        assert client.follow_redirects is True


class TestHttpGet:
    @pytest.mark.asyncio
    @respx.mock
    async def test_success_returns_json(self) -> None:
        respx.get("https://api.example.com/data").mock(
            return_value=httpx.Response(200, json={"ok": True})
        )
        result = await http_get("https://api.example.com/data")
        assert result == {"ok": True}

    @pytest.mark.asyncio
    @respx.mock
    async def test_with_params(self) -> None:
        respx.get("https://api.example.com/search").mock(
            return_value=httpx.Response(200, json=[1, 2, 3])
        )
        result = await http_get("https://api.example.com/search", params={"q": "test"})
        assert result == [1, 2, 3]

    @pytest.mark.asyncio
    @respx.mock
    async def test_404_raises_immediately(self) -> None:
        """4xx errors (except 429) should not retry."""
        respx.get("https://api.example.com/missing").mock(
            return_value=httpx.Response(404, text="Not Found")
        )
        with pytest.raises(HttpClientError, match="HTTP 404") as exc:
            await http_get("https://api.example.com/missing", max_retries=2)
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    @respx.mock
    async def test_500_retries_then_succeeds(self) -> None:
        """Server error on first attempt, success on second."""
        route = respx.get("https://api.example.com/flaky")
        route.side_effect = [
            httpx.Response(500, text="Internal Server Error"),
            httpx.Response(200, json={"recovered": True}),
        ]
        with patch("mcp_brasil._shared.http_client.asyncio.sleep"):
            result = await http_get("https://api.example.com/flaky", max_retries=2)
        assert result == {"recovered": True}

    @pytest.mark.asyncio
    @respx.mock
    async def test_429_retries(self) -> None:
        """Rate limited requests should retry."""
        route = respx.get("https://api.example.com/limited")
        route.side_effect = [
            httpx.Response(429, text="Too Many Requests"),
            httpx.Response(200, json={"ok": True}),
        ]
        with patch("mcp_brasil._shared.http_client.asyncio.sleep"):
            result = await http_get("https://api.example.com/limited", max_retries=2)
        assert result == {"ok": True}

    @pytest.mark.asyncio
    @respx.mock
    async def test_all_retries_exhausted(self) -> None:
        """After all retries fail, raises HttpClientError."""
        respx.get("https://api.example.com/down").mock(
            return_value=httpx.Response(503, text="Service Unavailable")
        )
        with (
            patch("mcp_brasil._shared.http_client.asyncio.sleep"),
            pytest.raises(HttpClientError, match="failed after") as exc,
        ):
            await http_get("https://api.example.com/down", max_retries=1)
        assert exc.value.status_code == 503

    @pytest.mark.asyncio
    @respx.mock
    async def test_timeout_retries(self) -> None:
        """Timeout errors should retry."""
        route = respx.get("https://api.example.com/slow")
        route.side_effect = [
            httpx.ReadTimeout("timeout"),
            httpx.Response(200, json={"ok": True}),
        ]
        with patch("mcp_brasil._shared.http_client.asyncio.sleep"):
            result = await http_get("https://api.example.com/slow", max_retries=2)
        assert result == {"ok": True}

    @pytest.mark.asyncio
    @respx.mock
    async def test_zero_retries_no_retry(self) -> None:
        """With max_retries=0, no retries happen."""
        respx.get("https://api.example.com/once").mock(
            return_value=httpx.Response(500, text="Error")
        )
        with pytest.raises(HttpClientError, match="HTTP 500"):
            await http_get("https://api.example.com/once", max_retries=0)

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_200_returns_none(self) -> None:
        """HTTP 200 with empty body should return None instead of JSONDecodeError."""
        respx.get("https://api.example.com/empty").mock(return_value=httpx.Response(200, text=""))
        result = await http_get("https://api.example.com/empty")
        assert result is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_whitespace_200_returns_none(self) -> None:
        """HTTP 200 with whitespace-only body should return None."""
        respx.get("https://api.example.com/ws").mock(
            return_value=httpx.Response(200, text="   \n\t ")
        )
        result = await http_get("https://api.example.com/ws")
        assert result is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_204_returns_none(self) -> None:
        """HTTP 204 No Content should return None."""
        respx.get("https://api.example.com/nocontent").mock(return_value=httpx.Response(204))
        result = await http_get("https://api.example.com/nocontent")
        assert result is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_invalid_json_raises_http_client_error(self) -> None:
        """Non-empty invalid JSON should raise HttpClientError."""
        respx.get("https://api.example.com/html").mock(
            return_value=httpx.Response(200, text="<html>Not JSON</html>")
        )
        with pytest.raises(HttpClientError, match="Invalid JSON response"):
            await http_get("https://api.example.com/html")


class TestHttpClientErrorStatus:
    def test_default_status_is_none(self) -> None:
        assert HttpClientError("x").status_code is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_connection_error_has_no_status(self) -> None:
        respx.get("https://api.example.com/off").mock(side_effect=httpx.ConnectError("x"))
        with pytest.raises(HttpClientError) as exc:
            await http_get("https://api.example.com/off", max_retries=0)
        assert exc.value.status_code is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_post_403_has_status(self) -> None:
        respx.post("https://api.example.com/waf").mock(
            return_value=httpx.Response(403, text="<html>challenge</html>")
        )
        with pytest.raises(HttpClientError) as exc:
            await http_post("https://api.example.com/waf", json_body={}, max_retries=0)
        assert exc.value.status_code == 403


class TestHttpPost:
    @pytest.mark.asyncio
    @respx.mock
    async def test_success_returns_json(self) -> None:
        respx.post("https://api.example.com/submit").mock(
            return_value=httpx.Response(200, json={"created": True})
        )
        result = await http_post("https://api.example.com/submit", json_body={"a": 1})
        assert result == {"created": True}

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_200_returns_none(self) -> None:
        respx.post("https://api.example.com/empty").mock(return_value=httpx.Response(200, text=""))
        result = await http_post("https://api.example.com/empty", json_body={})
        assert result is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_204_returns_none(self) -> None:
        respx.post("https://api.example.com/nocontent").mock(return_value=httpx.Response(204))
        result = await http_post("https://api.example.com/nocontent", json_body={})
        assert result is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_invalid_json_raises_http_client_error(self) -> None:
        respx.post("https://api.example.com/bad").mock(
            return_value=httpx.Response(200, text="not-json")
        )
        with pytest.raises(HttpClientError, match="Invalid JSON response"):
            await http_post("https://api.example.com/bad", json_body={})


class TestSourceFailure:
    """Mensagens de falha da fonte (issue #62)."""

    def test_keeps_status_and_names_source(self) -> None:
        exc = source_failure(
            "Fonte X (x.gov.br)", HttpClientError("HTTP 503", status_code=503), ausencia="itens"
        )
        assert exc.status_code == 503
        assert "Fonte X (x.gov.br) indisponível" in str(exc)
        assert "não ausência de itens" in str(exc)
        assert "tentar de novo" in str(exc)

    def test_unexpected_response_has_no_status(self) -> None:
        exc = unexpected_response("Fonte X", "esperava lista")
        assert exc.status_code is None
        assert "formato inesperado (esperava lista)" in str(exc)
        assert "falha da fonte" in str(exc)

    @pytest.mark.parametrize("status", [None, 408, 429, 500, 502, 503, 504])
    def test_transient_suggests_retry(self, status: int | None) -> None:
        assert "tentar de novo" in retry_hint(status)

    @pytest.mark.parametrize("status", [401, 403])
    def test_access_denied_does_not_suggest_retry(self, status: int) -> None:
        hint = retry_hint(status)
        assert "recusou o acesso" in hint
        assert "não deve resolver" in hint

    def test_other_4xx_points_to_parameters(self) -> None:
        assert "confira os parâmetros" in retry_hint(400)
