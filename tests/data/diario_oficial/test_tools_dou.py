"""Tests for the DOU (federal) tool functions.

Tools are tested by mocking client_dou functions (never HTTP).
"""

from typing import ClassVar
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mcp_brasil.data.diario_oficial import tools_dou
from mcp_brasil.data.diario_oficial.schemas import EdicaoDOU, PublicacaoDOU, ResultadoDOU
from mcp_brasil.exceptions import HttpClientError

CLIENT_MODULE = "mcp_brasil.data.diario_oficial.client_dou"
URL_PAGINA = (
    "https://pesquisa.in.gov.br/imprensa/jsp/visualiza/index.jsp"
    "?jornal=515&pagina=397&data=18/12/2026"
)


def _mock_ctx() -> MagicMock:
    """Create a mock Context with async log methods."""
    ctx = MagicMock()
    ctx.info = AsyncMock()
    ctx.warning = AsyncMock()
    return ctx


def _sample_pub(**overrides: object) -> PublicacaoDOU:
    """A search hit as returned by the client (page of an edition)."""
    defaults: dict[str, object] = {
        "titulo": "Diário Oficial da União - Seção 1 Edição nr 238 de 18/12/2026 - Pág. 397",
        "resumo": "ATO Nº 1.398, DE 17 DE DEZEMBRO DE 2026 Decreta a liquidação extrajudicial",
        "secao": "Diário Oficial da União - Seção 1",
        "data_publicacao": "18/12/2026",
        "edicao": "238",
        "pagina": "397",
        "url": URL_PAGINA,
    }
    defaults.update(overrides)
    return PublicacaoDOU(**defaults)  # type: ignore[arg-type]


def _patch_buscar(**kwargs: object) -> object:
    return patch(f"{CLIENT_MODULE}.buscar_dou", new_callable=AsyncMock, **kwargs)


class TestDouBuscar:
    @pytest.mark.asyncio
    async def test_formats_results(self) -> None:
        mock_data = ResultadoDOU(total=1, publicacoes=[_sample_pub()])
        with _patch_buscar(return_value=mock_data):
            result = await tools_dou.dou_buscar("liquidação extrajudicial", _mock_ctx())
        assert "Edição nr 238 de 18/12/2026 - Pág. 397" in result
        assert "liquidação extrajudicial" in result
        assert URL_PAGINA in result

    @pytest.mark.asyncio
    async def test_empty_results(self) -> None:
        with _patch_buscar(return_value=ResultadoDOU(total=0, publicacoes=[])):
            result = await tools_dou.dou_buscar("xyzinexistente", _mock_ctx())
        assert "Nenhuma publicação encontrada" in result

    @pytest.mark.asyncio
    async def test_pagination_hint(self) -> None:
        mock_data = ResultadoDOU(total=25, publicacoes=[_sample_pub() for _ in range(10)])
        with _patch_buscar(return_value=mock_data):
            result = await tools_dou.dou_buscar("decreto", _mock_ctx())
        assert "Mostrando 1 a 10 de 25" in result
        assert "pagina=1" in result

    @pytest.mark.asyncio
    async def test_shows_period_warning(self) -> None:
        mock_data = ResultadoDOU(
            total=1, publicacoes=[_sample_pub()], aviso="o período foi limitado"
        )
        with _patch_buscar(return_value=mock_data):
            result = await tools_dou.dou_buscar("decreto", _mock_ctx())
        assert "o período foi limitado" in result

    @pytest.mark.asyncio
    async def test_source_error_is_not_empty_result(self) -> None:
        with _patch_buscar(side_effect=HttpClientError("Busca DOU indisponível (HTTP 503)")):
            result = await tools_dou.dou_buscar("portaria", _mock_ctx())
        assert "indisponível" in result
        assert "Nenhuma publicação" not in result

    @pytest.mark.asyncio
    async def test_invalid_argument_message(self) -> None:
        with _patch_buscar(side_effect=ValueError("Seção inválida: 'X'.")):
            result = await tools_dou.dou_buscar("portaria", _mock_ctx(), secao="X")
        assert result == "Seção inválida: 'X'."


class TestDouEdicaoDoDia:
    EDICOES: ClassVar[list[EdicaoDOU]] = [
        EdicaoDOU(
            jornal="515",
            nome="Diário Oficial da União - Seção 1",
            edicao="238",
            data="18/12/2026",
            paginas=441,
            url="https://pesquisa.in.gov.br/imprensa/jsp/visualiza/index.jsp?jornal=515&pagina=1&data=18/12/2026",
        ),
        EdicaoDOU(
            jornal="603",
            nome="DOU - Seção 1 - Edição Extra D",
            edicao="238",
            data="18/12/2026",
            paginas=151,
        ),
        EdicaoDOU(jornal="530", nome="Diário Oficial da União - Seção 3", paginas=798),
    ]

    def _patch(self, **kwargs: object) -> object:
        return patch(f"{CLIENT_MODULE}.listar_edicoes", new_callable=AsyncMock, **kwargs)

    @pytest.mark.asyncio
    async def test_lists_editions(self) -> None:
        with self._patch(return_value=self.EDICOES):
            result = await tools_dou.dou_edicao_do_dia("2026-12-18", _mock_ctx())
        assert "Edições do DOU de 2026-12-18** (3)" in result
        assert "edição 238, 441 páginas" in result
        assert "jornal=515&pagina=1" in result

    @pytest.mark.asyncio
    async def test_filters_section(self) -> None:
        with self._patch(return_value=self.EDICOES):
            result = await tools_dou.dou_edicao_do_dia("2026-12-18", _mock_ctx(), "SECAO_1")
        assert "Seção 1" in result and "Edição Extra D" in result
        assert "Seção 3" not in result

    @pytest.mark.asyncio
    async def test_filters_extra(self) -> None:
        with self._patch(return_value=self.EDICOES):
            result = await tools_dou.dou_edicao_do_dia("2026-12-18", _mock_ctx(), "EDICAO_EXTRA")
        assert "(1)" in result and "Edição Extra D" in result

    @pytest.mark.asyncio
    async def test_no_edition(self) -> None:
        with self._patch(return_value=[]):
            result = await tools_dou.dou_edicao_do_dia("2026-12-20", _mock_ctx())
        assert "Nenhuma edição do DOU publicada em 2026-12-20" in result

    @pytest.mark.asyncio
    async def test_source_error_is_not_empty_result(self) -> None:
        with self._patch(side_effect=HttpClientError("Lista de edições do DOU indisponível")):
            result = await tools_dou.dou_edicao_do_dia("2026-12-18", _mock_ctx())
        assert "indisponível" in result
        assert "Nenhuma edição" not in result


class TestDouBuscarPorOrgao:
    @pytest.mark.asyncio
    async def test_formats_results(self) -> None:
        mock_data = ResultadoDOU(total=36, publicacoes=[_sample_pub()])
        with _patch_buscar(return_value=mock_data) as mock_client:
            result = await tools_dou.dou_buscar_por_orgao("Banco Central do Brasil", _mock_ctx())
        assert "**Banco Central do Brasil** — 36 páginas" in result
        assert mock_client.call_args.kwargs["orgao"] == "Banco Central do Brasil"
        assert mock_client.call_args.kwargs["termo"] == ""

    @pytest.mark.asyncio
    async def test_empty_results(self) -> None:
        with _patch_buscar(return_value=ResultadoDOU(total=0, publicacoes=[])):
            result = await tools_dou.dou_buscar_por_orgao("Órgão Inexistente", _mock_ctx())
        assert "Nenhuma publicação" in result

    @pytest.mark.asyncio
    async def test_source_error_is_not_empty_result(self) -> None:
        with _patch_buscar(side_effect=HttpClientError("Busca DOU indisponível")):
            result = await tools_dou.dou_buscar_por_orgao("IBAMA", _mock_ctx())
        assert "indisponível" in result
        assert "Nenhuma publicação" not in result


class TestDouBuscarAvancado:
    @pytest.mark.asyncio
    async def test_formats_results(self) -> None:
        mock_data = ResultadoDOU(total=1, publicacoes=[_sample_pub()])
        with _patch_buscar(return_value=mock_data):
            result = await tools_dou.dou_buscar_avancado(
                _mock_ctx(), termo="liquidação", tipo="Ato"
            )
        assert "Busca avançada DOU" in result
        assert "tipo='Ato'" in result
        assert URL_PAGINA in result

    @pytest.mark.asyncio
    async def test_empty_results(self) -> None:
        with _patch_buscar(return_value=ResultadoDOU(total=0, publicacoes=[])):
            result = await tools_dou.dou_buscar_avancado(_mock_ctx(), termo="xyz")
        assert "Nenhuma publicação encontrada" in result

    @pytest.mark.asyncio
    async def test_passes_dates(self) -> None:
        with _patch_buscar(return_value=ResultadoDOU(total=0, publicacoes=[])) as mock_client:
            await tools_dou.dou_buscar_avancado(
                _mock_ctx(), termo="edital", data_inicio="2026-01-01", data_fim="2026-06-30"
            )
        kwargs = mock_client.call_args.kwargs
        assert kwargs["data_inicio"] == "2026-01-01"
        assert kwargs["data_fim"] == "2026-06-30"
