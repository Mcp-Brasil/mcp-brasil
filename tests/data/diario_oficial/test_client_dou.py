"""Tests for the DOU client (pesquisa.in.gov.br).

Fixtures in ``fixtures/`` are trimmed copies of real portal responses
captured on 2026-12-19.
"""

from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from mcp_brasil.data.diario_oficial import client_dou
from mcp_brasil.data.diario_oficial.constants import (
    DOU_EDICOES_URL,
    DOU_SEARCH_URL,
    DOU_SECTIONS,
)
from mcp_brasil.exceptions import HttpClientError

FIXTURES = Path(__file__).parent / "fixtures"
BUSCA_HTML = (FIXTURES / "dou_busca_banco_central.html").read_text(encoding="utf-8")
EDICOES_HTML = (FIXTURES / "dou_edicoes_2026-12-18.html").read_text(encoding="utf-8")
VAZIO_HTML = (
    "<html><body><span class='titulo_jornal'>Nenhum item encontrado para a pesquisa "
    "solicitada.</span></body></html>"
)
EDICOES_VAZIO_HTML = (
    "<html><body>Resultado da Pesquisa nos Jornais Oficiais Nenhum registro encontrado "
    "para a pesquisa.</body></html>"
)
WAF_HTML = (
    "<html><head><title>Request Rejected</title></head><body>The requested URL was "
    "rejected. Please consult with your administrator.</body></html>"
)
HOME_IMPRENSA = "<html><head><title>Imprensa Nacional</title></head><body>gov.br</body></html>"


def _form(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


class TestBuscarDou:
    @pytest.mark.asyncio
    @respx.mock
    async def test_parses_real_results(self) -> None:
        route = respx.post(DOU_SEARCH_URL).mock(return_value=httpx.Response(200, text=BUSCA_HTML))
        result = await client_dou.buscar_dou(
            '"Banco Central"',
            secao="SECAO_1",
            data_inicio="2026-12-15",
            data_fim="2026-12-18",
        )
        assert result.total == 24
        assert len(result.publicacoes) == 3
        p = result.publicacoes[2]
        assert (
            p.titulo == "Diário Oficial da União - Seção 1 Edição nr 238 de 18/12/2026 - Pág. 397"
        )
        assert p.secao == "Diário Oficial da União - Seção 1"
        assert p.edicao == "238"
        assert p.pagina == "397"
        assert p.data_publicacao == "18/12/2026"
        assert p.resumo and "liquidação extrajudicial da BK Instituição" in p.resumo
        assert "<b>" not in p.resumo
        assert p.url == (
            "https://pesquisa.in.gov.br/imprensa/jsp/visualiza/index.jsp"
            "?jornal=515&pagina=397&data=18/12/2026"
        )

        form = _form(route.calls[0].request)
        assert form["edicao.txtPesquisa"] == '"Banco Central"'
        assert form["edicao.jornal"] == DOU_SECTIONS["SECAO_1"]
        assert form["edicao.dtInicio"] == "15/12"
        assert form["edicao.dtFim"] == "18/12"
        assert form["edicao.ano"] == "2026"

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_result_from_portal(self) -> None:
        respx.post(DOU_SEARCH_URL).mock(return_value=httpx.Response(200, text=VAZIO_HTML))
        result = await client_dou.buscar_dou("xyzzyqwert")
        assert result.total == 0
        assert result.publicacoes == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_unexpected_page_raises(self) -> None:
        """Issue #22: página sem a lista (ex.: redirect para a home) é falha, não vazio."""
        respx.post(DOU_SEARCH_URL).mock(return_value=httpx.Response(200, text=HOME_IMPRENSA))
        with pytest.raises(HttpClientError, match="Busca DOU indisponível"):
            await client_dou.buscar_dou("portaria")

    @pytest.mark.asyncio
    @respx.mock
    async def test_http_error_raises_with_status(self) -> None:
        respx.post(DOU_SEARCH_URL).mock(return_value=httpx.Response(503, text="down"))
        with pytest.raises(HttpClientError, match="HTTP 503") as exc:
            await client_dou.buscar_dou("portaria")
        assert exc.value.status_code == 503

    @pytest.mark.asyncio
    @respx.mock
    async def test_connection_error_raises(self) -> None:
        respx.post(DOU_SEARCH_URL).mock(side_effect=httpx.ConnectError("refused"))
        with pytest.raises(HttpClientError, match="falha de conexão"):
            await client_dou.buscar_dou("portaria")

    @pytest.mark.asyncio
    @respx.mock
    async def test_second_page_reuses_session(self) -> None:
        route = respx.post(DOU_SEARCH_URL).mock(return_value=httpx.Response(200, text=BUSCA_HTML))
        await client_dou.buscar_dou("Banco Central", pagina=1)
        assert route.call_count == 2
        assert _form(route.calls[0].request)["edicao.paginaAtual"] == "1"
        assert _form(route.calls[1].request)["edicao.paginaAtual"] == "2"

    @pytest.mark.asyncio
    @respx.mock
    async def test_orgao_and_tipo_become_phrases(self) -> None:
        route = respx.post(DOU_SEARCH_URL).mock(return_value=httpx.Response(200, text=VAZIO_HTML))
        await client_dou.buscar_dou("*", orgao="Banco Central do Brasil", tipo_publicacao="Ato")
        assert _form(route.calls[0].request)["edicao.txtPesquisa"] == (
            '"Banco Central do Brasil" "Ato"'
        )

    @pytest.mark.asyncio
    async def test_requires_some_term(self) -> None:
        with pytest.raises(ValueError, match="Informe um termo"):
            await client_dou.buscar_dou("*")

    @pytest.mark.asyncio
    async def test_invalid_section(self) -> None:
        with pytest.raises(ValueError, match="Seção inválida"):
            await client_dou.buscar_dou("portaria", secao="SECAO_9")


class TestWaf:
    @pytest.mark.asyncio
    @respx.mock
    async def test_retries_when_rejected(self) -> None:
        route = respx.post(DOU_SEARCH_URL)
        route.side_effect = [
            httpx.Response(200, text=WAF_HTML),
            httpx.Response(200, text=BUSCA_HTML),
        ]
        with patch("mcp_brasil.data.diario_oficial.client_dou.asyncio.sleep"):
            result = await client_dou.buscar_dou("Banco Central")
        assert result.total == 24
        assert route.call_count == 2

    @pytest.mark.asyncio
    @respx.mock
    async def test_persistent_rejection_is_clear_error(self) -> None:
        respx.post(DOU_SEARCH_URL).mock(return_value=httpx.Response(200, text=WAF_HTML))
        with (
            patch("mcp_brasil.data.diario_oficial.client_dou.asyncio.sleep"),
            pytest.raises(HttpClientError, match="firewall"),
        ):
            await client_dou.buscar_dou("Banco Central")

    @pytest.mark.asyncio
    @respx.mock
    async def test_single_hit_count(self) -> None:
        html = BUSCA_HTML.replace("24 itens encontrados, exibindo 1 a 10", "1 item encontrado")
        respx.post(DOU_SEARCH_URL).mock(return_value=httpx.Response(200, text=html))
        result = await client_dou.buscar_dou("Banco Central")
        assert result.total == 1


class TestResolverPeriodo:
    HOJE = date(2026, 12, 19)

    def test_mes(self) -> None:
        inicio, fim, aviso = client_dou.resolver_periodo("MES", hoje=self.HOJE)
        assert (inicio, fim, aviso) == (date(2026, 11, 19), self.HOJE, None)

    def test_ano(self) -> None:
        inicio, _, _ = client_dou.resolver_periodo("ANO", hoje=self.HOJE)
        assert inicio == date(2026, 1, 1)

    def test_dia(self) -> None:
        inicio, fim, _ = client_dou.resolver_periodo("dia", hoje=self.HOJE)
        assert inicio == fim == self.HOJE

    def test_custom_range_crossing_year_is_clamped(self) -> None:
        inicio, fim, aviso = client_dou.resolver_periodo(
            "PERSONALIZADO", "2025-12-20", "2026-01-10"
        )
        assert inicio == date(2026, 1, 1)
        assert fim == date(2026, 1, 10)
        assert aviso and "mesmo ano" in aviso

    def test_semana_in_january_is_clamped(self) -> None:
        inicio, _, aviso = client_dou.resolver_periodo("SEMANA", hoje=date(2027, 1, 3))
        assert inicio == date(2027, 1, 1)
        assert aviso

    def test_invalid_period(self) -> None:
        with pytest.raises(ValueError, match="Período inválido"):
            client_dou.resolver_periodo("SECULO")

    def test_invalid_date(self) -> None:
        with pytest.raises(ValueError, match="Data inválida"):
            client_dou.resolver_periodo("MES", "18-12-2026", "2026-12-19")


class TestListarEdicoes:
    @pytest.mark.asyncio
    @respx.mock
    async def test_parses_real_editions(self) -> None:
        route = respx.get(DOU_EDICOES_URL).mock(
            return_value=httpx.Response(200, text=EDICOES_HTML)
        )
        edicoes = await client_dou.listar_edicoes("2026-12-18")
        assert [(e.jornal, e.nome, e.edicao, e.paginas) for e in edicoes] == [
            ("515", "Diário Oficial da União - Seção 1", "238", 441),
            ("529", "Diário Oficial da União - Seção 2", "238", 87),
        ]
        assert edicoes[0].data == "18/12/2026"
        assert edicoes[0].url and "jornal=515&pagina=1&data=18/12/2026" in edicoes[0].url
        params = route.calls[0].request.url.params
        assert params["edicao.dtInicio"] == "18/12"
        assert params["edicao.ano"] == "2026"

    @pytest.mark.asyncio
    @respx.mock
    async def test_no_edition_that_day(self) -> None:
        respx.get(DOU_EDICOES_URL).mock(return_value=httpx.Response(200, text=EDICOES_VAZIO_HTML))
        assert await client_dou.listar_edicoes("2026-12-20") == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_unexpected_page_raises(self) -> None:
        respx.get(DOU_EDICOES_URL).mock(return_value=httpx.Response(200, text=HOME_IMPRENSA))
        with pytest.raises(HttpClientError, match="indisponível"):
            await client_dou.listar_edicoes("2026-12-18")
