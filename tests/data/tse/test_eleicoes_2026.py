"""Eleições gerais de 2026 no CDN de resultados do TSE.

Em 2026 o CDN não publica ``dados-simplificados/...-r.json``: o resultado por UF
e o nacional saem em ``dados/<uf>/<uf>-c<cargo>-e<eleicao>-u.json`` (formato
unificado). Os fixtures reproduzem a forma dos arquivos publicados em dez/2026.
"""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import respx

from mcp_brasil.data.tse import client, tools
from mcp_brasil.data.tse.constants import RESULTADOS_CDN_BASE
from mcp_brasil.exceptions import HttpClientError

BR_PRESIDENTE_T2 = f"{RESULTADOS_CDN_BASE}/ele2026/6258/dados/br/br-c0001-e006258-u.json"
SP_GOVERNADOR_T1 = f"{RESULTADOS_CDN_BASE}/ele2026/6259/dados/sp/sp-c0003-e006259-u.json"


def _cand(n: str, nm: str, vap: str, pvap: str, eleito: bool, vice: str | None = None) -> Any:
    cand: dict[str, Any] = {
        "n": n,
        "nm": nm,
        "nmu": nm.split()[0],
        "seq": "1" if eleito else "2",
        "e": "s" if eleito else "n",
        "st": "Eleito" if eleito else "Não eleito",
        "dvt": "Válido",
        "vap": vap,
        "pvap": pvap,
    }
    if vice:
        cand["vs"] = [{"tp": "v", "nm": f"{vice} COMPLETO", "nmu": vice}]
    return cand


def _unificado(
    ele: str, tpabr: str, cdabr: str, cargo: str, agrs: list[tuple[str, list[Any]]]
) -> dict[str, Any]:
    return {
        "ele": ele,
        "t": "2" if ele in {"6258", "6260"} else "1",
        "tpabr": tpabr,
        "cdabr": cdabr,
        "dt": "25/10/2026",
        "carg": [
            {
                "cd": cargo,
                "agr": [{"com": com, "par": [{"cand": cands}]} for com, cands in agrs],
            }
        ],
        "s": {"ts": "499248", "pst": "100,00"},
        "e": {"te": "158745502", "c": "128236074", "a": "30509005"},
    }


BR_T2_JSON = _unificado(
    "6258",
    "br",
    "br",
    "1",
    [
        ("PL", [_cand("22", "CANDIDATO B", "59826041", "48,21", False, "VICE B")]),
        ("PSB / PT", [_cand("13", "CANDIDATO A", "64256232", "51,79", True, "VICE A")]),
    ],
)


def _ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.info = AsyncMock()
    return ctx


class TestResolve2026:
    def test_presidente(self) -> None:
        assert client._resolve_eleicao(2026, "0001", 1) == ("ele2026", "006257", "6257")
        assert client._resolve_eleicao(2026, "0001", 2) == ("ele2026", "006258", "6258")

    def test_estaduais(self) -> None:
        for cargo in ("0003", "0005", "0006", "0007", "0008"):
            assert client._resolve_eleicao(2026, cargo, 1)[2] == "6259"
        assert client._resolve_eleicao(2026, "0003", 2)[2] == "6260"

    def test_any(self) -> None:
        assert client._resolve_eleicao_any(2026, 1)[0] == "ele2026"

    def test_ano_futuro_diz_que_nao_foi_publicado(self) -> None:
        with pytest.raises(ValueError, match="ainda não publicados pelo TSE"):
            client._resolve_eleicao(2028, "0011", 1)
        with pytest.raises(ValueError, match="ainda não publicados pelo TSE"):
            client._resolve_eleicao_any(2028, 1)

    def test_ano_impar_nao_e_tratado_como_futuro(self) -> None:
        with pytest.raises(ValueError, match="não mapeada"):
            client._resolve_eleicao(2027, "0001", 1)

    def test_proporcional_sem_segundo_turno(self) -> None:
        with pytest.raises(ValueError, match="não têm 2º turno"):
            client._resolve_eleicao(2026, "0006", 2)

    def test_majoritario_sem_segundo_turno(self) -> None:
        with pytest.raises(ValueError, match="não teve 2º turno em 2026"):
            client._resolve_eleicao(2026, "0005", 2)

    def test_cargo_fora_da_eleicao(self) -> None:
        with pytest.raises(ValueError, match="não foi disputado em 2026"):
            client._resolve_eleicao(2026, "0011", 1)


class TestResultadoSimplificado2026:
    @pytest.mark.asyncio
    @respx.mock
    async def test_nacional_usa_formato_unificado(self) -> None:
        route = respx.get(BR_PRESIDENTE_T2).mock(return_value=httpx.Response(200, json=BR_T2_JSON))
        result = await client.resultado_simplificado(2026, "presidente", "br", 2)
        assert route.called
        assert result is not None
        assert result.pct_apurado == "100,00"
        assert result.total_eleitores == 158745502
        assert [c.numero for c in result.candidatos] == ["13", "22"]
        vencedor = result.candidatos[0]
        assert vencedor.eleito is True
        assert vencedor.nome_vice == "VICE A"
        assert vencedor.coligacao == "PSB / PT"

    @pytest.mark.asyncio
    @respx.mock
    async def test_404_e_ausencia_legitima(self) -> None:
        """Sem 2º turno na UF, o CDN responde 404: resultado None, não erro."""
        url = f"{RESULTADOS_CDN_BASE}/ele2026/6260/dados/sp/sp-c0003-e006260-u.json"
        respx.get(url).mock(return_value=httpx.Response(404))
        assert await client.resultado_simplificado(2026, "governador", "sp", 2) is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_falha_da_fonte_vira_erro(self) -> None:
        respx.get(SP_GOVERNADOR_T1).mock(return_value=httpx.Response(503))
        with (
            patch("mcp_brasil._shared.http_client.asyncio.sleep"),
            pytest.raises(HttpClientError, match="CDN de resultados do TSE"),
        ):
            await client.resultado_simplificado(2026, "governador", "sp", 1)

    @pytest.mark.asyncio
    @respx.mock
    async def test_municipio_2026(self) -> None:
        url = f"{RESULTADOS_CDN_BASE}/ele2026/6259/dados/sp/sp71072-c0003-e006259-u.json"
        payload = _unificado(
            "6259",
            "mu",
            "71072",
            "3",
            [("REPUBLICANOS", [_cand("10", "GOVERNADOR X", "3233696", "52,10", True)])],
        )
        respx.get(url).mock(return_value=httpx.Response(200, json=payload))
        result = await client.resultado_municipio(2026, "governador", "sp", "71072", 1)
        assert result is not None
        assert result.candidatos[0].nome == "GOVERNADOR X"


class TestTools2026:
    @pytest.mark.asyncio
    @respx.mock
    async def test_resultado_nacional(self) -> None:
        respx.get(BR_PRESIDENTE_T2).mock(return_value=httpx.Response(200, json=BR_T2_JSON))
        out = await tools.resultado_nacional(2026, "presidente", _ctx(), 2)
        assert "Resultado Nacional — Presidente 2026 (T2)" in out
        assert "CANDIDATO A" in out
        assert "64.256.232" in out

    @pytest.mark.asyncio
    @respx.mock
    async def test_resultado_nacional_404(self) -> None:
        respx.get(BR_PRESIDENTE_T2).mock(return_value=httpx.Response(404))
        out = await tools.resultado_nacional(2026, "presidente", _ctx(), 2)
        assert "não encontrado" in out
        assert "HTTP 404" in out

    @pytest.mark.asyncio
    async def test_eleicao_futura(self) -> None:
        out = await tools.resultado_por_estado(2028, "prefeito", "SP", _ctx())
        assert "ainda não publicados pelo TSE" in out

    @pytest.mark.asyncio
    @respx.mock
    async def test_mapa_segundo_turno_so_com_ufs_que_tiveram(self) -> None:
        df_url = f"{RESULTADOS_CDN_BASE}/ele2026/6260/dados/df/df-c0003-e006260-u.json"
        payload = _unificado(
            "6260",
            "uf",
            "df",
            "3",
            [("PL", [_cand("22", "GOVERNADOR DF", "900000", "55,00", True)])],
        )
        respx.get(df_url).mock(return_value=httpx.Response(200, json=payload))
        respx.get(url__regex=r".*/ele2026/6260/dados/.*-u\.json").mock(
            return_value=httpx.Response(404)
        )
        out = await tools.mapa_resultado_estados(2026, "governador", _ctx(), 2)
        assert "1 estados com dados" in out
        assert "GOVERNADOR DF" in out


class TestDivulgaCandContasBloqueado:
    @pytest.mark.asyncio
    @respx.mock
    async def test_403_vira_erro_claro(self) -> None:
        from mcp_brasil.data.tse.constants import ELEICAO_URL

        respx.get(f"{ELEICAO_URL}/anos-eleitorais").mock(
            return_value=httpx.Response(403, text="<HTML>Access Denied</HTML>")
        )
        with pytest.raises(HttpClientError, match="recusou o acesso") as exc:
            await client.anos_eleitorais()
        assert exc.value.status_code == 403


class TestDatasetsTse2026:
    @pytest.mark.parametrize(
        ("modulo", "membro"),
        [
            ("tse_candidatos", "consulta_cand_2026_BRASIL.csv"),
            ("tse_bens", "bem_candidato_2026_BRASIL.csv"),
            ("tse_votacao", "votacao_candidato_munzona_2026_BRASIL.csv"),
            ("tse_redes_sociais", "rede_social_candidato_2026_BRASIL.csv"),
            ("tse_fefc", "fefc_genero_2026.csv"),
        ],
    )
    def test_fonte_2026_registrada(self, modulo: str, membro: str) -> None:
        import importlib

        spec = importlib.import_module(f"mcp_brasil.datasets.{modulo}").DATASET_SPEC
        fontes = {suffix: (url, zip_member) for url, zip_member, suffix in spec.sources}
        assert "2026" in fontes
        url, zip_member = fontes["2026"]
        assert url.startswith("https://cdn.tse.jus.br/estatistica/sead/odsele/")
        assert url.endswith("_2026.zip")
        assert zip_member == membro

    def test_fefc_inclui_2022(self) -> None:
        from mcp_brasil.datasets.tse_fefc import DATASET_SPEC

        assert [s for _, _, s in DATASET_SPEC.sources] == ["2020", "2022", "2024", "2026"]
