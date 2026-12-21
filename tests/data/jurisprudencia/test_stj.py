"""STJ: busca nos espelhos de acórdãos do Portal de Dados Abertos (CKAN).

Os fixtures seguem a forma real de ``package_show`` e dos arquivos mensais
(``AAAAMMDD.json``) publicados em dadosabertos.web.stj.jus.br em dez/2026.
"""

from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import httpx
import pytest
import respx

from mcp_brasil._shared.rate_limiter import RateLimiter
from mcp_brasil.data.jurisprudencia import client_stj, tools
from mcp_brasil.data.jurisprudencia.constants import STJ_CKAN_PACKAGE_SHOW, STJ_ORGAOS
from mcp_brasil.exceptions import HttpClientError

BASE = "https://dadosabertos.web.stj.jus.br/dataset"


@pytest.fixture(autouse=True)
def _limpa_estado(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    client_stj.limpar_cache()
    monkeypatch.setattr(client_stj, "_rate_limiter", RateLimiter(max_requests=10_000, period=60.0))
    yield
    client_stj.limpar_cache()


def _url(slug: str, nome: str) -> str:
    return f"{BASE}/{slug}/resource/{nome[:6]}/download/{nome}"


def _package(slug: str, nomes: list[str]) -> dict[str, Any]:
    recursos: list[dict[str, Any]] = [
        {"name": "20220507.zip", "format": "ZIP", "url": f"{BASE}/{slug}/x.zip"},
        {"name": "dicionario-espelhodoacordao.csv", "format": "CSV", "url": f"{BASE}/d.csv"},
    ]
    recursos += [{"name": n, "format": "JSON", "url": _url(slug, n)} for n in nomes]
    return {
        "success": True,
        "result": {"name": f"espelhos-de-acordaos-{slug}", "resources": recursos},
    }


def _acordao(numero: str, ementa: str, data: str = "20261110", **extra: Any) -> dict[str, Any]:
    return {
        "id": numero,
        "numeroProcesso": numero,
        "numeroRegistro": f"2026{numero}",
        "siglaClasse": "REsp",
        "descricaoClasse": "RECURSO ESPECIAL",
        "nomeOrgaoJulgador": "TERCEIRA TURMA",
        "ministroRelator": "NANCY ANDRIGHI",
        "dataPublicacao": "DJEN       DATA:13/11/2026",
        "ementa": ementa,
        "tipoDeDecisao": "ACÓRDÃO",
        "dataDecisao": data,
        "decisao": "Acordam os Ministros...",
        "teseJuridica": None,
        "termosAuxiliares": None,
        "referenciasLegislativas": [],
        **extra,
    }


NOVEMBRO = [
    _acordao("1001", "DIREITO DO CONSUMIDOR. PLANO DE SAÚDE. Negativa de cobertura. Dano moral."),
    _acordao("1002", "PLANO DE SAÚDE. Reajuste por faixa etária. Dano moral não configurado."),
    _acordao("1003", "TRIBUTÁRIO. ICMS. Base de cálculo.", data="20261105"),
    _acordao(
        "1004",
        "Responsabilidade civil. Dano moral. Dano moral in re ipsa. Dano moral coletivo.",
        data="20261101",
    ),
]
OUTUBRO = [_acordao("0901", "PLANO DE SAÚDE. Home care. Cobertura obrigatória.", data="20261015")]


def _mock_terceira_turma(nomes: list[str] | None = None) -> None:
    slug = "terceira-turma"
    nomes = nomes or ["20261031.json", "20261130.json"]
    respx.get(STJ_CKAN_PACKAGE_SHOW, params={"id": f"espelhos-de-acordaos-{slug}"}).mock(
        return_value=httpx.Response(200, json=_package(slug, nomes))
    )
    respx.get(_url(slug, "20261130.json")).mock(return_value=httpx.Response(200, json=NOVEMBRO))
    respx.get(_url(slug, "20261031.json")).mock(return_value=httpx.Response(200, json=OUTUBRO))


class TestResolverOrgaos:
    def test_todos_por_padrao(self) -> None:
        assert client_stj.resolver_orgaos(None) == list(STJ_ORGAOS)

    @pytest.mark.parametrize(
        ("entrada", "slug"),
        [
            ("Terceira Turma", "terceira-turma"),
            ("3ª turma", "terceira-turma"),
            ("3a Turma", "terceira-turma"),
            ("corte especial", "corte-especial"),
            ("Segunda Seção", "segunda-secao"),
            ("sexta-turma", "sexta-turma"),
        ],
    )
    def test_aliases(self, entrada: str, slug: str) -> None:
        assert client_stj.resolver_orgaos(entrada) == [slug]

    def test_desconhecido(self) -> None:
        with pytest.raises(ValueError, match="não reconhecido"):
            client_stj.resolver_orgaos("Sétima Turma")


class TestBuscarSTJ:
    @pytest.mark.asyncio
    @respx.mock
    async def test_sucesso_ordena_por_relevancia(self) -> None:
        _mock_terceira_turma()
        busca = await client_stj.buscar_stj("dano moral", orgao="Terceira Turma")
        assert busca.total == 3
        assert busca.meses == ["2026-11"]
        assert busca.acordaos_lidos == 4
        # empate de pontuação e data: mantém a ordem do arquivo
        assert [r.numero_processo for r in busca.resultados] == ["1004", "1001", "1002"]
        primeiro = busca.resultados[0]
        assert primeiro.tribunal == "STJ"
        assert primeiro.classe == "REsp"
        assert primeiro.relator == "NANCY ANDRIGHI"
        assert primeiro.data_julgamento == "01/11/2026"
        assert primeiro.data_publicacao == "DJEN DATA:13/11/2026"
        assert primeiro.url is not None and "20261004" in primeiro.url

    @pytest.mark.asyncio
    @respx.mock
    async def test_sem_acento_frase_e_exclusao(self) -> None:
        _mock_terceira_turma()
        busca = await client_stj.buscar_stj('"plano de saude" -reajuste', orgao="3ª turma")
        assert [r.numero_processo for r in busca.resultados] == ["1001"]

    @pytest.mark.asyncio
    @respx.mock
    async def test_meses_inclui_arquivos_anteriores(self) -> None:
        _mock_terceira_turma()
        busca = await client_stj.buscar_stj("plano de saúde", orgao="terceira turma", meses=2)
        assert busca.meses == ["2026-10", "2026-11"]
        assert {r.numero_processo for r in busca.resultados} == {"1001", "1002", "0901"}

    @pytest.mark.asyncio
    @respx.mock
    async def test_vazio_legitimo(self) -> None:
        _mock_terceira_turma()
        busca = await client_stj.buscar_stj("usucapião extraordinária", orgao="Terceira Turma")
        assert busca.total == 0
        assert busca.resultados == []
        assert busca.acordaos_lidos == 4

    @pytest.mark.asyncio
    @respx.mock
    async def test_paginacao(self) -> None:
        _mock_terceira_turma()
        busca = await client_stj.buscar_stj("dano", 2, 2, orgao="Terceira Turma")
        assert busca.total == 3
        assert [r.numero_processo for r in busca.resultados] == ["1002"]

    @pytest.mark.asyncio
    @respx.mock
    async def test_cache_evita_novo_download(self) -> None:
        _mock_terceira_turma()
        await client_stj.buscar_stj("dano", orgao="Terceira Turma")
        chamadas = respx.calls.call_count
        await client_stj.buscar_stj("icms", orgao="Terceira Turma")
        assert respx.calls.call_count == chamadas

    @pytest.mark.asyncio
    @respx.mock
    async def test_ckan_fora_do_ar_e_erro(self) -> None:
        respx.get(url__startswith=STJ_CKAN_PACKAGE_SHOW).mock(return_value=httpx.Response(503))
        with (
            patch("mcp_brasil._shared.http_client.asyncio.sleep"),
            pytest.raises(HttpClientError, match="Portal de Dados Abertos do STJ") as exc,
        ):
            await client_stj.buscar_stj("dano moral")
        assert exc.value.status_code == 503

    @pytest.mark.asyncio
    @respx.mock
    async def test_arquivo_mensal_invalido_e_erro(self) -> None:
        slug = "terceira-turma"
        respx.get(STJ_CKAN_PACKAGE_SHOW, params={"id": f"espelhos-de-acordaos-{slug}"}).mock(
            return_value=httpx.Response(200, json=_package(slug, ["20261130.json"]))
        )
        respx.get(_url(slug, "20261130.json")).mock(
            return_value=httpx.Response(200, json={"erro": "manutenção"})
        )
        with pytest.raises(HttpClientError, match="não é uma lista"):
            await client_stj.buscar_stj("dano", orgao="Terceira Turma")

    @pytest.mark.asyncio
    @respx.mock
    async def test_ckan_sem_arquivos_e_erro(self) -> None:
        respx.get(url__startswith=STJ_CKAN_PACKAGE_SHOW).mock(
            return_value=httpx.Response(200, json=_package("corte-especial", []))
        )
        with pytest.raises(HttpClientError, match="não lista arquivos"):
            await client_stj.buscar_stj("dano", orgao="Corte Especial")

    @pytest.mark.asyncio
    @respx.mock
    async def test_falha_parcial_vira_aviso(self) -> None:
        _mock_terceira_turma(["20261130.json"])
        respx.get(url__startswith=STJ_CKAN_PACKAGE_SHOW).mock(return_value=httpx.Response(404))
        busca = await client_stj.buscar_stj("dano moral")
        assert busca.total == 3
        assert busca.orgaos == ["Terceira Turma"]
        assert len(busca.orgaos_com_falha) == 9

    @pytest.mark.asyncio
    async def test_consulta_vazia(self) -> None:
        with pytest.raises(ValueError, match="ao menos um termo"):
            await client_stj.buscar_stj('  "" ')


class TestToolBuscarJurisprudenciaSTJ:
    @pytest.mark.asyncio
    @respx.mock
    async def test_formata_resultados(self) -> None:
        _mock_terceira_turma()
        out = await tools.buscar_jurisprudencia_stj("dano moral", orgao="Terceira Turma")
        assert "**Jurisprudência STJ** — 'dano moral'" in out
        assert "3 acórdãos encontrados" in out
        assert "REsp 1004" in out
        assert "NANCY ANDRIGHI" in out
        assert "meses 2026-11" in out
        assert "CC-BY" in out

    @pytest.mark.asyncio
    @respx.mock
    async def test_vazio_diz_janela_e_sugere_ampliar(self) -> None:
        _mock_terceira_turma()
        out = await tools.buscar_jurisprudencia_stj("usucapião", orgao="Terceira Turma")
        assert "Nenhum acórdão do STJ encontrado para 'usucapião'" in out
        assert "ampliar `meses`" in out
        assert "2026-11" in out

    @pytest.mark.asyncio
    @respx.mock
    async def test_aviso_de_falha_parcial(self) -> None:
        _mock_terceira_turma(["20261130.json"])
        respx.get(url__startswith=STJ_CKAN_PACKAGE_SHOW).mock(return_value=httpx.Response(404))
        out = await tools.buscar_jurisprudencia_stj("dano moral")
        assert "Não foi possível ler" in out
        assert "Corte Especial" in out

    @pytest.mark.asyncio
    async def test_orgao_invalido(self) -> None:
        out = await tools.buscar_jurisprudencia_stj("dano", orgao="Sétima Turma")
        assert "não reconhecido" in out

    @pytest.mark.asyncio
    @respx.mock
    async def test_informativos_stj_usa_espelhos(self) -> None:
        _mock_terceira_turma(["20261130.json"])
        respx.get(url__startswith=STJ_CKAN_PACKAGE_SHOW).mock(return_value=httpx.Response(404))
        out = await tools.buscar_informativos("stj", "icms")
        assert "REsp 1003" in out
