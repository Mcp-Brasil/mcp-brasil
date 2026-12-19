"""Tests for the PNCP HTTP client."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx

from mcp_brasil.data.compras.pncp import client
from mcp_brasil.data.compras.pncp.constants import (
    ATAS_ATUALIZACAO_URL,
    ATAS_URL,
    CONTRATACAO_DETALHE_URL,
    CONTRATACOES_URL,
    CONTRATOS_URL,
    ORGAOS_URL,
    PCA_CONSULTA_URL,
    PCA_URL,
)
from mcp_brasil.exceptions import HttpClientError

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture(nome: str) -> Any:
    return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))


# Common test dates (YYYYMMDD)
DATE_INI = "20240101"
DATE_FIM = "20240331"


# ---------------------------------------------------------------------------
# normalizar_data / validar_periodo
# ---------------------------------------------------------------------------


class TestNormalizarData:
    def test_yyyymmdd_passthrough(self) -> None:
        assert client.normalizar_data("20240315") == "20240315"

    def test_yyyy_mm_dd(self) -> None:
        assert client.normalizar_data("2024-03-15") == "20240315"

    def test_dd_mm_yyyy(self) -> None:
        assert client.normalizar_data("15/03/2024") == "20240315"

    def test_invalid_format_raises(self) -> None:
        with pytest.raises(ValueError, match="Formato de data inválido"):
            client.normalizar_data("March 15, 2024")

    def test_whitespace_stripped(self) -> None:
        assert client.normalizar_data("  20240315  ") == "20240315"


class TestValidarPeriodo:
    def test_valid_period(self) -> None:
        client.validar_periodo("20240101", "20240331")  # 90 days

    def test_end_before_start_raises(self) -> None:
        with pytest.raises(ValueError, match="anterior"):
            client.validar_periodo("20240331", "20240101")

    def test_exceeds_max_range_raises(self) -> None:
        with pytest.raises(ValueError, match="excede o máximo"):
            client.validar_periodo("20240101", "20250201")  # >365 days


# ---------------------------------------------------------------------------
# buscar_contratacoes
# ---------------------------------------------------------------------------


class TestBuscarContratacoes:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_contratacoes(self) -> None:
        respx.get(CONTRATACOES_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "totalRegistros": 1,
                    "data": [
                        {
                            "orgaoEntidade": {
                                "cnpj": "00394460000141",
                                "razaoSocial": "Ministério da Educação",
                                "ufSigla": "DF",
                                "municipioNome": "Brasília",
                                "esferaNome": "Federal",
                            },
                            "anoCompra": 2024,
                            "sequencialCompra": 1,
                            "numeroControlePNCP": "00394460000141-1-000001/2024",
                            "objetoCompra": "Aquisição de computadores",
                            "modalidadeId": 1,
                            "modalidadeNome": "Pregão eletrônico",
                            "situacaoCompraId": 1,
                            "situacaoCompraNome": "Publicada",
                            "valorTotalEstimado": 500000.0,
                            "valorTotalHomologado": 480000.0,
                            "dataPublicacaoPncp": "2024-03-15",
                            "dataAberturaProposta": "2024-04-01",
                            "linkPncp": "https://pncp.gov.br/app/editais/123",
                        }
                    ],
                },
            )
        )
        result = await client.buscar_contratacoes(
            data_inicial=DATE_INI, data_final=DATE_FIM, modalidade=6
        )
        assert result.total == 1
        assert len(result.contratacoes) == 1
        c = result.contratacoes[0]
        assert c.orgao_cnpj == "00394460000141"
        assert c.orgao_nome == "Ministério da Educação"
        assert c.objeto == "Aquisição de computadores"
        assert c.modalidade_id == 1
        assert c.valor_estimado == 500000.0
        assert c.valor_homologado == 480000.0
        assert c.uf == "DF"
        assert c.municipio == "Brasília"
        assert c.link_pncp == "https://pncp.gov.br/app/editais/123"

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_response(self) -> None:
        respx.get(CONTRATACOES_URL).mock(
            return_value=httpx.Response(
                200,
                json={"totalRegistros": 0, "data": []},
            )
        )
        result = await client.buscar_contratacoes(
            data_inicial=DATE_INI, data_final=DATE_FIM, modalidade=6
        )
        assert result.total == 0
        assert result.contratacoes == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_fallback_resultado_key(self) -> None:
        respx.get(CONTRATACOES_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "count": 1,
                    "resultado": [
                        {
                            "orgaoEntidade": {"cnpj": "11111111000100"},
                            "objetoCompra": "Teste fallback",
                        }
                    ],
                },
            )
        )
        result = await client.buscar_contratacoes(
            data_inicial=DATE_INI, data_final=DATE_FIM, modalidade=6
        )
        assert len(result.contratacoes) == 1
        assert result.contratacoes[0].objeto == "Teste fallback"

    @pytest.mark.asyncio
    @respx.mock
    async def test_client_side_text_filter(self) -> None:
        respx.get(CONTRATACOES_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "totalRegistros": 2,
                    "data": [
                        {
                            "orgaoEntidade": {},
                            "objetoCompra": "Aquisição de computadores",
                        },
                        {
                            "orgaoEntidade": {},
                            "objetoCompra": "Serviço de limpeza",
                        },
                    ],
                },
            )
        )
        result = await client.buscar_contratacoes(
            data_inicial=DATE_INI,
            data_final=DATE_FIM,
            modalidade=6,
            texto="computadores",
        )
        assert result.total == 1
        assert result.contratacoes[0].objeto == "Aquisição de computadores"


# ---------------------------------------------------------------------------
# buscar_contratos
# ---------------------------------------------------------------------------


class TestBuscarContratos:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_contratos(self) -> None:
        respx.get(CONTRATOS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "totalRegistros": 1,
                    "data": [
                        {
                            "orgaoEntidade": {
                                "cnpj": "00394460000141",
                                "razaoSocial": "Ministério da Saúde",
                            },
                            "fornecedor": {
                                "cnpj": "12345678000199",
                                "razaoSocial": "Empresa Pharma LTDA",
                            },
                            "numeroContratoEmpenho": "2024/001",
                            "objetoContrato": "Fornecimento de medicamentos",
                            "valorInicial": 100000.0,
                            "valorFinal": 95000.0,
                            "dataVigenciaInicio": "2024-01-01",
                            "dataVigenciaFim": "2024-12-31",
                            "dataPublicacaoPncp": "2024-01-10",
                            "nomeStatus": "Vigente",
                        }
                    ],
                },
            )
        )
        result = await client.buscar_contratos(data_inicial=DATE_INI, data_final=DATE_FIM)
        assert result.total == 1
        assert len(result.contratos) == 1
        c = result.contratos[0]
        assert c.orgao_cnpj == "00394460000141"
        assert c.orgao_nome == "Ministério da Saúde"
        assert c.fornecedor_cnpj == "12345678000199"
        assert c.fornecedor_nome == "Empresa Pharma LTDA"
        assert c.numero_contrato == "2024/001"
        assert c.objeto == "Fornecimento de medicamentos"
        assert c.valor_inicial == 100000.0
        assert c.valor_final == 95000.0
        assert c.vigencia_inicio == "2024-01-01"
        assert c.vigencia_fim == "2024-12-31"
        assert c.situacao == "Vigente"

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_response(self) -> None:
        respx.get(CONTRATOS_URL).mock(
            return_value=httpx.Response(
                200,
                json={"totalRegistros": 0, "data": []},
            )
        )
        result = await client.buscar_contratos(data_inicial=DATE_INI, data_final=DATE_FIM)
        assert result.total == 0
        assert result.contratos == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_fornecedor_cpfcnpj_fallback(self) -> None:
        respx.get(CONTRATOS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "totalRegistros": 1,
                    "data": [
                        {
                            "orgaoEntidade": {},
                            "fornecedor": {
                                "cpfCnpj": "99988877000166",
                                "nomeRazaoSocial": "Fornecedor Alt",
                            },
                            "objetoContrato": "Teste fallback fornecedor",
                        }
                    ],
                },
            )
        )
        result = await client.buscar_contratos(data_inicial=DATE_INI, data_final=DATE_FIM)
        c = result.contratos[0]
        assert c.fornecedor_cnpj == "99988877000166"
        assert c.fornecedor_nome == "Fornecedor Alt"

    @pytest.mark.asyncio
    @respx.mock
    async def test_client_side_text_filter(self) -> None:
        respx.get(CONTRATOS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "totalRegistros": 2,
                    "data": [
                        {
                            "orgaoEntidade": {},
                            "objetoContrato": "Fornecimento de medicamentos",
                        },
                        {
                            "orgaoEntidade": {},
                            "objetoContrato": "Serviço de TI",
                        },
                    ],
                },
            )
        )
        result = await client.buscar_contratos(
            data_inicial=DATE_INI,
            data_final=DATE_FIM,
            texto="medicamentos",
        )
        assert result.total == 1
        assert result.contratos[0].objeto == "Fornecimento de medicamentos"


# ---------------------------------------------------------------------------
# buscar_atas
# ---------------------------------------------------------------------------


class TestBuscarAtas:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_atas(self) -> None:
        respx.get(ATAS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "totalRegistros": 1,
                    "data": [
                        {
                            "orgaoEntidade": {
                                "cnpj": "00394460000141",
                                "razaoSocial": "Universidade Federal",
                            },
                            "fornecedor": {
                                "cnpj": "98765432000155",
                                "razaoSocial": "Papelaria Central LTDA",
                            },
                            "numeroAtaRegistroPreco": "2024/010",
                            "objetoContrato": "Material de escritório",
                            "valorInicial": 250000.0,
                            "dataVigenciaInicio": "2024-06-01",
                            "dataVigenciaFim": "2025-05-31",
                            "nomeStatus": "Vigente",
                        }
                    ],
                },
            )
        )
        result = await client.buscar_atas(data_inicial=DATE_INI, data_final=DATE_FIM)
        assert result.total == 1
        assert len(result.atas) == 1
        a = result.atas[0]
        assert a.orgao_cnpj == "00394460000141"
        assert a.orgao_nome == "Universidade Federal"
        assert a.fornecedor_cnpj == "98765432000155"
        assert a.fornecedor_nome == "Papelaria Central LTDA"
        assert a.numero_ata == "2024/010"
        assert a.objeto == "Material de escritório"
        assert a.valor_total == 250000.0
        assert a.vigencia_inicio == "2024-06-01"
        assert a.vigencia_fim == "2025-05-31"
        assert a.situacao == "Vigente"

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_response(self) -> None:
        respx.get(ATAS_URL).mock(
            return_value=httpx.Response(
                200,
                json={"totalRegistros": 0, "data": []},
            )
        )
        result = await client.buscar_atas(data_inicial=DATE_INI, data_final=DATE_FIM)
        assert result.total == 0
        assert result.atas == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_ata_fields_fallback(self) -> None:
        respx.get(ATAS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "totalRegistros": 1,
                    "data": [
                        {
                            "orgaoEntidade": {},
                            "fornecedor": {
                                "cpfCnpj": "11122233000144",
                                "nomeRazaoSocial": "Fornecedor Ata Alt",
                            },
                            "numeroAta": "ATA-001",
                            "objetoAta": "Objeto via campo ata",
                            "valorTotal": 300000.0,
                        }
                    ],
                },
            )
        )
        result = await client.buscar_atas(data_inicial=DATE_INI, data_final=DATE_FIM)
        a = result.atas[0]
        assert a.fornecedor_cnpj == "11122233000144"
        assert a.fornecedor_nome == "Fornecedor Ata Alt"
        assert a.numero_ata == "ATA-001"
        assert a.objeto == "Objeto via campo ata"
        assert a.valor_total == 300000.0


# ---------------------------------------------------------------------------
# consultar_orgao
# ---------------------------------------------------------------------------


class TestConsultarOrgao:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_orgao_by_cnpj(self) -> None:
        cnpj = "00394460000141"
        respx.get(f"{ORGAOS_URL}/{cnpj}").mock(
            return_value=httpx.Response(
                200,
                json={
                    "cnpj": cnpj,
                    "razaoSocial": "Ministério da Educação",
                    "esferaNome": "Federal",
                    "poderNome": "Executivo",
                    "ufSigla": "DF",
                    "municipioNome": "Brasília",
                },
            )
        )
        result = await client.consultar_orgao(cnpj=cnpj)
        assert result.total == 1
        assert len(result.orgaos) == 1
        o = result.orgaos[0]
        assert o.cnpj == cnpj
        assert o.razao_social == "Ministério da Educação"
        assert o.esfera == "Federal"
        assert o.poder == "Executivo"
        assert o.uf == "DF"
        assert o.municipio == "Brasília"

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_response(self) -> None:
        cnpj = "99999999999999"
        respx.get(f"{ORGAOS_URL}/{cnpj}").mock(
            return_value=httpx.Response(200, json={}),
        )
        result = await client.consultar_orgao(cnpj=cnpj)
        assert result.total == 0
        assert result.orgaos == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_orgao_fields_fallback(self) -> None:
        cnpj = "11111111000100"
        respx.get(f"{ORGAOS_URL}/{cnpj}").mock(
            return_value=httpx.Response(
                200,
                json={
                    "cnpj": cnpj,
                    "razaoSocial": "Prefeitura Municipal",
                    "esferaId": "Municipal",
                    "poderId": "Executivo",
                    "ufNome": "São Paulo",
                    "municipioNome": "Campinas",
                },
            )
        )
        result = await client.consultar_orgao(cnpj=cnpj)
        o = result.orgaos[0]
        assert o.cnpj == cnpj
        assert o.razao_social == "Prefeitura Municipal"
        assert o.esfera == "Municipal"
        assert o.poder == "Executivo"
        assert o.uf == "São Paulo"
        assert o.municipio == "Campinas"


# ---------------------------------------------------------------------------
# buscar_pca
# ---------------------------------------------------------------------------


class TestBuscarPca:
    def test_url_tem_barra_final(self) -> None:
        """/v1/pca devolve 403 no PNCP; só /v1/pca/ responde."""
        assert PCA_CONSULTA_URL == "https://pncp.gov.br/api/consulta/v1/pca/"

    @pytest.mark.asyncio
    @respx.mock
    async def test_chama_a_rota_com_barra_final(self) -> None:
        route = respx.get(PCA_CONSULTA_URL).mock(
            return_value=httpx.Response(200, json={"data": [], "totalRegistros": 0})
        )
        result = await client.buscar_pca(2025)
        assert route.called
        assert route.calls.last.request.url.path == "/api/consulta/v1/pca/"
        assert result.total == 0


# ---------------------------------------------------------------------------
# Issue #23 — formato atual da API e falhas da fonte (fixtures reais, dez/2026)
# ---------------------------------------------------------------------------


class TestFormatoAtualApi:
    @pytest.mark.asyncio
    @respx.mock
    async def test_contrato_fornecedor_achatado(self) -> None:
        """A API devolve niFornecedor/nomeRazaoSocialFornecedor, sem objeto 'fornecedor'."""
        respx.get(CONTRATOS_URL).mock(
            return_value=httpx.Response(200, json=_fixture("contratos_20261201.json"))
        )
        result = await client.buscar_contratos("20261201", "20261202")
        assert result.total == 19026
        c = result.contratos[0]
        assert c.fornecedor_nome == "FULLTECH EQUIPAMENTOS LTDA"
        assert c.fornecedor_cnpj == "19554960000121"
        assert c.orgao_nome == "BALNEARIO CAMBORIU CAMARA DE VEREADORES"

    @pytest.mark.asyncio
    @respx.mock
    async def test_texto_filtra_por_fornecedor_achatado(self) -> None:
        respx.get(CONTRATOS_URL).mock(
            return_value=httpx.Response(200, json=_fixture("contratos_20261201.json"))
        )
        result = await client.buscar_contratos("20261201", "20261202", texto="fulltech")
        assert [c.fornecedor_nome for c in result.contratos] == ["FULLTECH EQUIPAMENTOS LTDA"]

    @pytest.mark.asyncio
    @respx.mock
    async def test_ata_orgao_achatado_e_situacao(self) -> None:
        """Atas trazem cnpjOrgao/nomeOrgao e o booleano 'cancelado'."""
        respx.get(ATAS_URL).mock(
            return_value=httpx.Response(200, json=_fixture("atas_atualizacao_20261201.json"))
        )
        result = await client.buscar_atas("20261201", "20261202")
        a = result.atas[0]
        assert a.orgao_nome == "CONSORCIO PUBLICO DA REGIAO POLINORTE - CIM POLINORTE"
        assert a.orgao_cnpj == "02618132000107"
        assert a.numero_ata == "000058"
        assert a.situacao == "Ativa"
        assert a.fornecedor_nome is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_atas_atualizadas_usa_mesmo_parser(self) -> None:
        respx.get(ATAS_ATUALIZACAO_URL).mock(
            return_value=httpx.Response(200, json=_fixture("atas_atualizacao_20261201.json"))
        )
        result = await client.buscar_atas_atualizadas("20261201", "20261202")
        assert result.total == 8738
        assert result.atas[1].orgao_nome == "MUNICIPIO DE JAGUARUANA"
        assert result.atas[1].situacao == "Ativa"

    @pytest.mark.asyncio
    @respx.mock
    async def test_detalhe_usa_api_de_consulta(self) -> None:
        """A rota em /api/pncp/v1 devolve 301; o detalhe vem de /api/consulta/v1."""
        url = f"{CONTRATACAO_DETALHE_URL}/00497560000101/compras/2026/332"
        assert "/api/consulta/v1/" in url
        respx.get(url).mock(
            return_value=httpx.Response(
                200, json=_fixture("contratacao_00497560000101_2026_332.json")
            )
        )
        c = await client.consultar_contratacao_detalhe("00497560000101", 2026, 332)
        assert c is not None
        assert c.objeto == "Aquisição de equipamentos de áudio e vídeo."
        assert c.numero_controle_pncp == "00497560000101-1-000332/2026"
        assert c.municipio == "Brasília"
        assert c.uf == "DF"
        assert c.esfera == "Federal"
        assert c.link_pncp == "https://pncp.gov.br/app/editais/00497560000101/2026/332"

    @pytest.mark.asyncio
    @respx.mock
    async def test_detalhe_404_vira_none(self) -> None:
        url = f"{CONTRATACAO_DETALHE_URL}/00497560000101/compras/2026/999999"
        respx.get(url).mock(
            return_value=httpx.Response(
                404, json={"message": "A contratação informada não está cadastrada."}
            )
        )
        assert await client.consultar_contratacao_detalhe("00497560000101", 2026, 999999) is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_orgao_real_sem_local(self) -> None:
        cnpj = "00394460000141"
        respx.get(f"{ORGAOS_URL}/{cnpj}").mock(
            return_value=httpx.Response(200, json=_fixture("orgao_00394460000141.json"))
        )
        result = await client.consultar_orgao(cnpj)
        o = result.orgaos[0]
        assert o.razao_social == "MINISTERIO DA FAZENDA"
        assert o.esfera == "Federal"
        assert o.poder == "Executivo"
        assert o.uf is None


class TestFalhaDaFonte:
    @pytest.fixture(autouse=True)
    def _sem_backoff(self) -> Iterator[None]:
        with patch("mcp_brasil._shared.http_client.asyncio.sleep", new_callable=AsyncMock):
            yield

    @pytest.mark.asyncio
    @respx.mock
    async def test_204_vira_lista_vazia(self) -> None:
        """O PNCP responde 204 sem corpo quando não há registros."""
        respx.get(CONTRATOS_URL).mock(return_value=httpx.Response(204))
        result = await client.buscar_contratos("20261201", "20261202")
        assert result.total == 0
        assert result.contratos == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_5xx_vira_erro_claro(self) -> None:
        respx.get(CONTRATOS_URL).mock(return_value=httpx.Response(503))
        with pytest.raises(HttpClientError, match="falha da fonte") as exc:
            await client.buscar_contratos("20261201", "20261202")
        assert "PNCP (/api/consulta/v1/contratos)" in str(exc.value)
        assert exc.value.status_code == 503

    @pytest.mark.asyncio
    @respx.mock
    async def test_conexao_resetada_vira_erro_com_mensagem(self) -> None:
        respx.get(CONTRATOS_URL).mock(side_effect=httpx.ConnectError(""))
        with pytest.raises(HttpClientError, match=r"PNCP .* indisponível: .+"):
            await client.buscar_contratos("20261201", "20261202")

    @pytest.mark.asyncio
    @respx.mock
    async def test_pca_atualizacao_500_sem_retry(self) -> None:
        """/pca/atualizacao demora ~50 s para dar 500; não repetir a chamada."""
        rota = respx.get(f"{PCA_URL}/atualizacao").mock(return_value=httpx.Response(500))
        with pytest.raises(HttpClientError, match="falha da fonte"):
            await client.buscar_pca_atualizacao("20261201", "20261202")
        assert rota.call_count == 1

    @pytest.mark.asyncio
    @respx.mock
    async def test_orgao_404_e_400_viram_vazio(self) -> None:
        respx.get(f"{ORGAOS_URL}/11222333000181").mock(
            return_value=httpx.Response(404, json={"message": "Ente não cadastrado."})
        )
        respx.get(f"{ORGAOS_URL}/00000000000000").mock(
            return_value=httpx.Response(400, json={"erros": [{"mensagem": "CNPJ inválido"}]})
        )
        assert (await client.consultar_orgao("11222333000181")).orgaos == []
        assert (await client.consultar_orgao("00000000000000")).orgaos == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_orgao_5xx_nao_vira_vazio(self) -> None:
        respx.get(f"{ORGAOS_URL}/00394460000141").mock(return_value=httpx.Response(502))
        with pytest.raises(HttpClientError, match="falha da fonte"):
            await client.consultar_orgao("00394460000141")


class TestFiltroTextoLocal:
    @pytest.mark.asyncio
    @respx.mock
    async def test_texto_pede_pagina_maior_e_informa_examinados(self) -> None:
        rota = respx.get(CONTRATOS_URL).mock(
            return_value=httpx.Response(200, json=_fixture("contratos_20261201.json"))
        )
        result = await client.buscar_contratos("20261201", "20261202", texto="inexistente")
        assert rota.calls.last.request.url.params["tamanhoPagina"] == "50"
        assert result.contratos == []
        assert result.examinados == 2
        assert result.total_fonte == 19026

    @pytest.mark.asyncio
    @respx.mock
    async def test_sem_texto_mantem_pagina_padrao(self) -> None:
        rota = respx.get(CONTRATOS_URL).mock(
            return_value=httpx.Response(200, json=_fixture("contratos_20261201.json"))
        )
        await client.buscar_contratos("20261201", "20261202")
        assert rota.calls.last.request.url.params["tamanhoPagina"] == "10"
