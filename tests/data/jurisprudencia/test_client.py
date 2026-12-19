"""Tests for the Jurisprudência HTTP client.

Payloads are trimmed copies of real responses (STF Elasticsearch and TST
pesquisa-textual) captured on 2026-12-19.
"""

import json

import httpx
import pytest
import respx

from mcp_brasil.data.jurisprudencia import client
from mcp_brasil.data.jurisprudencia.constants import STF_API_BASE, TST_API_BASE
from mcp_brasil.exceptions import HttpClientError


def _stf_response(*sources: dict) -> dict:
    return {
        "result": {
            "took": 33,
            "timed_out": False,
            "hits": {
                "total": {"value": len(sources), "relation": "eq"},
                "hits": [
                    {"_index": "jurisprudencia-idx20230518", "_id": f"x{i}", "_source": s}
                    for i, s in enumerate(sources)
                ],
            },
        }
    }


STF_ACORDAO = {
    "base": "acordaos",
    "titulo": "HC 129553",
    "ministro_facet": ["ROSA WEBER"],
    "processo_classe_processual_unificada_classe_sigla": "HC",
    "relator_processo_nome": "ROSA WEBER",
    "julgamento_data": "2015-09-22",
    "orgao_julgador": "Primeira Turma",
    "publicacao_data": "2015-10-13",
    "ementa_texto": "EMENTA\n\n    HABEAS CORPUS. PROCESSUAL PENAL. IMPETRAÇÃO CONTRA DECISÃO.",
    "acordao_ata": "A Turma concedeu a ordem de ofício.",
    "inteiro_teor_url": "https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp?idDocumento=956325",
}

STF_SUMULA = {
    "base": "sumulas",
    "titulo": "Súmula vinculante 25",
    "sumula_numero": 25,
    "julgamento_data": "2009-12-16",
    "is_vinculante": True,
    "sumula_texto": "É ilícita a prisão civil de depositário infiel, qualquer que seja a "
    "modalidade  do depósito.\r\n",
    "situacao_sumula": "Aprovada",
}

STF_RG_MERITO = {
    "titulo": "RE 990115",
    "relator_processo_nome": "CRISTIANO ZANIN",
    "julgamento_data": "2026-09-28",
    "documental_tese_tipo": "Repercussão Geral",
    "documental_tese_texto": "Não incide ICMS sobre a subvenção econômica destinada à "
    "modicidade da tarifa.",
    "documental_tese_tema_texto": "1113 - Inclusão do valor da subvenção econômica da "
    "Lei 10.604/2002 na base de cálculo do ICMS sobre energia elétrica.",
}
STF_RG_ADMISSIBILIDADE = {
    "titulo": "RE 990115 RG",
    "relator_processo_nome": "MINISTRO PRESIDENTE",
    "julgamento_data": "2020-10-01",
    "documental_tese_texto": None,
    "documental_tese_tema_texto": "1113 - Inclusão do valor da subvenção econômica da "
    "Lei 10.604/2002 na base de cálculo do ICMS sobre energia elétrica.\r\n",
}

STF_INFORMATIVO = {
    "base": "novo_informativo",
    "volume_informativo": "1241",
    "titulo": "ADI 2945",
    "processo_classe_processual_unificada_classe_sigla": "ADI",
    "julgamento_data": "2026-12-09T03:00:00-03:00",
    "relator_processo_nome": "NUNES MARQUES",
    "orgao_julgador": "Tribunal Pleno",
    "titulo_noticia": "Emendas parlamentares em matéria de iniciativa reservada",
    "resumo_noticia": "São inconstitucionais dispositivos de lei de iniciativa parlamentar.",
    "informativo_url": "https://www.stf.jus.br/arquivo/cms/informativoSTF/anexo/Informativo_PDF/Informativo_stf_1241.pdf",
}

TST_REGISTRO = {
    "id": "eed3f3773204a7ba4b8af5548dcf4f31",
    "numero": "10003705920175020462",
    "tipo": {"codigoTipoJurisprudencia": "ACORDAO", "nome": "Acordão"},
    "orgaoJudicante": {"codigo": 516, "descricao": "6ª Turma"},
    "codFase": "RRAg",
    "dtaJulgamento": "2026-12-15",
    "numFormatado": "RRAg - 1000370-59.2017.5.02.0462",
    "dtaPublicacao": "2026-12-18",
    "nomRelator": "augusto cesar leite de carvalho",
    "nomRelatorSemTratamento": "Augusto César Leite de Carvalho",
    "ementa": "I - AGRAVO DE INSTRUMENTO DO RECLAMANTE. HORAS EXTRAS. INTERVALO.",
    "dispositivo": ", por unanimidade: dar provimento ao agravo de instrumento.",
    "numeracaoUnica": {
        "numero": 1000370,
        "digito": 59,
        "ano": 2017,
        "orgao": 5,
        "tribunal": 2,
        "vara": 462,
    },
}


class TestBuscarSTF:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_results(self) -> None:
        route = respx.post(STF_API_BASE).mock(
            return_value=httpx.Response(200, json=_stf_response(STF_ACORDAO))
        )
        result = await client.buscar_stf("habeas corpus E nulidade", pagina=2, tamanho=5)
        assert len(result) == 1
        r = result[0]
        assert r.tribunal == "STF"
        assert r.numero_processo == "HC 129553"
        assert r.classe == "HC"
        assert r.relator == "ROSA WEBER"
        assert r.orgao_julgador == "Primeira Turma"
        assert r.url and "obterInteiroTeor" in r.url

        body = json.loads(route.calls[0].request.content)
        assert body["size"] == 5
        assert body["from"] == 5
        assert {"term": {"base": "acordaos"}} in body["query"]["bool"]["filter"]
        qs = body["query"]["bool"]["must"][0]["query_string"]
        assert qs["query"] == "habeas corpus AND nulidade"

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty(self) -> None:
        respx.post(STF_API_BASE).mock(return_value=httpx.Response(200, json=_stf_response()))
        assert await client.buscar_stf("inexistente") == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_http_error_raises(self) -> None:
        respx.post(STF_API_BASE).mock(return_value=httpx.Response(404, json={"detail": "x"}))
        with pytest.raises(HttpClientError, match="STF indisponível") as exc:
            await client.buscar_stf("erro")
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    @respx.mock
    async def test_unexpected_payload_raises(self) -> None:
        respx.post(STF_API_BASE).mock(return_value=httpx.Response(200, json={"result": []}))
        with pytest.raises(HttpClientError, match="resposta inesperada"):
            await client.buscar_stf("erro")

    @pytest.mark.asyncio
    @respx.mock
    async def test_connection_error_raises(self) -> None:
        respx.post(STF_API_BASE).mock(side_effect=httpx.ConnectError("boom"))
        with pytest.raises(HttpClientError, match="STF indisponível"):
            await client.buscar_stf("erro")

    def test_operator_translation(self) -> None:
        assert client._stf_query_string("dano E moral OU estético NÃO $culpa") == (
            "dano AND moral OR estético NOT *culpa"
        )


class TestBuscarTST:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_results(self) -> None:
        route = respx.post(f"{TST_API_BASE}/11/10").mock(
            return_value=httpx.Response(
                200,
                json={
                    "tempoGasto": 337,
                    "totalRegistros": 426880,
                    "registros": [{"registro": TST_REGISTRO}],
                },
            )
        )
        result = await client.buscar_tst("horas extras", pagina=2)
        assert len(result) == 1
        r = result[0]
        assert r.tribunal == "TST"
        assert r.numero_processo == "RRAg - 1000370-59.2017.5.02.0462"
        assert r.relator == "Augusto César Leite de Carvalho"
        assert r.orgao_julgador == "6ª Turma"
        assert r.url and "numeroTst=1000370" in r.url and "tribunalTst=02" in r.url
        assert "varaTst=0462" in r.url

        body = json.loads(route.calls[0].request.content)
        assert body == {"tipos": ["ACORDAO"], "e": "horas extras"}

    @pytest.mark.asyncio
    @respx.mock
    async def test_exact_phrase(self) -> None:
        route = respx.post(f"{TST_API_BASE}/1/10").mock(
            return_value=httpx.Response(200, json={"totalRegistros": 0, "registros": []})
        )
        assert await client.buscar_tst('"intervalo intrajornada"') == []
        body = json.loads(route.calls[0].request.content)
        assert body["termoExato"] == "intervalo intrajornada"

    @pytest.mark.asyncio
    @respx.mock
    async def test_html_404_raises(self) -> None:
        respx.post(f"{TST_API_BASE}/1/10").mock(
            return_value=httpx.Response(404, text="<html><h1>Resource not found</h1></html>")
        )
        with pytest.raises(HttpClientError, match="TST indisponível"):
            await client.buscar_tst("horas extras")


class TestBuscarSumulasSTF:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_sumulas(self) -> None:
        route = respx.post(STF_API_BASE).mock(
            return_value=httpx.Response(200, json=_stf_response(STF_SUMULA))
        )
        result = await client.buscar_sumulas_stf("prisão")
        assert len(result) == 1
        assert result[0].numero == 25
        assert result[0].vinculante is True
        assert result[0].situacao == "Aprovada"
        assert result[0].enunciado and result[0].enunciado.endswith("depósito.")
        body = json.loads(route.calls[0].request.content)
        assert {"term": {"base": "sumulas"}} in body["query"]["bool"]["filter"]

    @pytest.mark.asyncio
    @respx.mock
    async def test_without_query_sorts_by_date(self) -> None:
        route = respx.post(STF_API_BASE).mock(
            return_value=httpx.Response(200, json=_stf_response(STF_SUMULA))
        )
        await client.buscar_sumulas_stf()
        body = json.loads(route.calls[0].request.content)
        assert body["query"]["bool"]["must"] == []
        assert body["sort"] == [{"julgamento_data": {"order": "desc"}}]


class TestBuscarRepercussaoGeral:
    @pytest.mark.asyncio
    @respx.mock
    async def test_dedupes_by_theme_and_prefers_tese(self) -> None:
        respx.post(STF_API_BASE).mock(
            return_value=httpx.Response(
                200, json=_stf_response(STF_RG_ADMISSIBILIDADE, STF_RG_MERITO)
            )
        )
        result = await client.buscar_repercussao_geral(query="ICMS")
        assert len(result) == 1
        t = result[0]
        assert t.numero_tema == 1113
        assert t.titulo and t.titulo.startswith("Inclusão do valor")
        assert t.leading_case == "RE 990115"
        assert t.tese and "ICMS" in t.tese
        assert t.situacao == "Tese fixada"

    @pytest.mark.asyncio
    @respx.mock
    async def test_tema_filters_exact_number(self) -> None:
        outro = {**STF_RG_MERITO, "documental_tese_tema_texto": "11 - Outro tema."}
        respx.post(STF_API_BASE).mock(
            return_value=httpx.Response(200, json=_stf_response(STF_RG_MERITO, outro))
        )
        result = await client.buscar_repercussao_geral(tema=11)
        assert [t.numero_tema for t in result] == [11]


class TestBuscarInformativosSTF:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed(self) -> None:
        route = respx.post(STF_API_BASE).mock(
            return_value=httpx.Response(200, json=_stf_response(STF_INFORMATIVO))
        )
        result = await client.buscar_informativos_stf()
        assert len(result) == 1
        r = result[0]
        assert r.numero_processo == "ADI 2945"
        assert r.data_julgamento == "2026-12-09"
        assert r.decisao and r.decisao.startswith("Informativo 1241:")
        assert r.url and r.url.endswith("Informativo_stf_1241.pdf")
        body = json.loads(route.calls[0].request.content)
        assert {"term": {"base": "novo_informativo"}} in body["query"]["bool"]["filter"]


class TestParserEdgeCases:
    def test_parse_stf_resultado_empty(self) -> None:
        result = client._parse_stf_resultado({})
        assert result.tribunal == "STF"
        assert result.ementa is None

    def test_parse_tst_resultado_empty(self) -> None:
        result = client._parse_tst_resultado({})
        assert result.tribunal == "TST"
        assert result.ementa is None
        assert result.url is None

    def test_parse_sumula_numero_as_string(self) -> None:
        result = client._parse_sumula({"sumula_numero": "42"}, "STF")
        assert result.numero == 42

    def test_parse_sumula_numero_invalid(self) -> None:
        result = client._parse_sumula({"sumula_numero": "abc"}, "STF")
        assert result.numero is None

    def test_parse_repercussao_empty(self) -> None:
        result = client._parse_repercussao({})
        assert result.numero_tema is None
        assert result.titulo is None
