"""Tests for the transparencia tool functions.

Tools are tested by mocking client functions (never HTTP).
"""

from unittest.mock import AsyncMock, patch

import pytest

from mcp_brasil.data.transparencia import tools
from mcp_brasil.data.transparencia.constants import DEFAULT_PAGE_SIZE, SANCOES_DATABASES
from mcp_brasil.data.transparencia.schemas import (
    AcordoLeniencia,
    BeneficioSocial,
    BolsaFamiliaMunicipio,
    BolsaFamiliaSacado,
    CartaoPagamento,
    ContratoDetalhe,
    ContratoFornecedor,
    Convenio,
    Emenda,
    Licitacao,
    LicitacaoDetalhe,
    NotaFiscal,
    PessoaExpostaPoliticamente,
    PessoaFisicaVinculos,
    PessoaJuridicaVinculos,
    RecursoRecebido,
    Sancao,
    Servidor,
    ServidorDetalhe,
    Viagem,
)
from mcp_brasil.exceptions import HttpClientError

MODULE = "mcp_brasil.data.transparencia.client"
VALID_CNPJ = "00360305000104"
VALID_CNPJ_FMT = "00.360.305/0001-04"
INVALID_CNPJ_CHECK = "00360305000161"
VALID_CPF = "52998224725"
VALID_CPF_FMT = "529.982.247-25"
INVALID_CPF_CHECK = "52998224726"


# ---------------------------------------------------------------------------
# buscar_contratos
# ---------------------------------------------------------------------------


class TestBuscarContratos:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            ContratoFornecedor(
                numero="CT-001",
                objeto="Serviço de TI",
                valor_final=120000.0,
                data_inicio="01/01/2024",
                data_fim="31/12/2024",
                orgao="MEC",
                fornecedor="Empresa XYZ",
            )
        ]
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.buscar_contratos(VALID_CNPJ_FMT)
        assert "CT-001" in result
        assert "R$ 120.000,00" in result
        assert "Empresa XYZ" not in result  # fornecedor is in header, not table
        assert "MEC" in result

    @pytest.mark.asyncio
    async def test_accepts_valid_cpf(self) -> None:
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock, return_value=[]) as mock:
            result = await tools.buscar_contratos(VALID_CPF_FMT)
        mock.assert_awaited_once_with(VALID_CPF_FMT, 1)
        assert "Nenhum contrato" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_contratos(VALID_CNPJ)
        assert "Nenhum contrato" in result

    @pytest.mark.asyncio
    async def test_rejects_invalid_cnpj_check_digits_before_api(self) -> None:
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock) as mock:
            result = await tools.buscar_contratos(INVALID_CNPJ_CHECK)
        mock.assert_not_called()
        assert "CNPJ inválido" in result
        assert "Dígitos verificadores inválidos" in result

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cnpj", ["12.ABC.345/01DE-35", "12.ABC.345/0001-88"])
    async def test_accepts_alphanumeric_cnpj(self, cnpj: str) -> None:
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock, return_value=[]) as mock:
            await tools.buscar_contratos(cnpj)
        mock.assert_awaited_once_with(cnpj, 1)

    @pytest.mark.asyncio
    async def test_rejects_invalid_cpf_check_digits_before_api(self) -> None:
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock) as mock:
            result = await tools.buscar_contratos(INVALID_CPF_CHECK)
        mock.assert_not_called()
        assert "CPF inválido" in result

    @pytest.mark.asyncio
    async def test_rejects_invalid_length_before_api(self) -> None:
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock) as mock:
            result = await tools.buscar_contratos("12345")
        mock.assert_not_called()
        assert "CPF ou CNPJ inválido" in result

    @pytest.mark.asyncio
    async def test_http_400_vs_403_distinction(self) -> None:
        with patch(
            f"{MODULE}.buscar_contratos",
            new_callable=AsyncMock,
            side_effect=HttpClientError(
                "HTTP 400 from https://api.portaldatransparencia.gov.br/"
                "api-de-dados/contratos/cpf-cnpj?cpfCnpj=403: Parâmetro inválido"
            ),
        ):
            res_400 = await tools.buscar_contratos(VALID_CNPJ)
        assert "HTTP 400" in res_400
        assert "Parâmetro inválido" in res_400
        assert "Acesso negado" not in res_400

        with patch(
            f"{MODULE}.buscar_contratos",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 403 from https://api/...: Forbidden"),
        ):
            res_403 = await tools.buscar_contratos(VALID_CNPJ)
        assert "Acesso negado" in res_403
        assert "403" in res_403


# ---------------------------------------------------------------------------
# consultar_despesas
# ---------------------------------------------------------------------------


class TestConsultarDespesas:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            RecursoRecebido(
                ano=2024,
                mes=6,
                valor=50000.0,
                favorecido_nome="João Silva",
                orgao_nome="Min. Saúde",
                uf="DF",
            )
        ]
        with patch(f"{MODULE}.consultar_despesas", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.consultar_despesas("01/2024", "06/2024")
        assert "R$ 50.000,00" in result
        assert "João Silva" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.consultar_despesas", new_callable=AsyncMock, return_value=[]):
            result = await tools.consultar_despesas("01/2024", "06/2024")
        assert "Nenhuma despesa" in result


# ---------------------------------------------------------------------------
# buscar_servidores
# ---------------------------------------------------------------------------


class TestBuscarServidores:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            Servidor(
                cpf="***123***",
                nome="Maria Santos",
                tipo_servidor="Civil",
                situacao="Ativo",
                orgao="INSS",
            )
        ]
        with patch(f"{MODULE}.buscar_servidores", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.buscar_servidores(cpf=VALID_CPF)
        assert "Maria Santos" in result
        assert "INSS" in result

    @pytest.mark.asyncio
    async def test_no_params(self) -> None:
        result = await tools.buscar_servidores()
        assert "Informe CPF ou código de órgão" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_servidores", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_servidores(codigo_orgao_lotacao="3")
        assert "Nenhum servidor" in result

    @pytest.mark.asyncio
    async def test_rejects_invalid_cpf_before_api(self) -> None:
        with patch(f"{MODULE}.buscar_servidores", new_callable=AsyncMock) as mock:
            result = await tools.buscar_servidores(cpf=INVALID_CPF_CHECK)
        mock.assert_not_called()
        assert "CPF inválido" in result

    @pytest.mark.asyncio
    async def test_search_by_orgao_lotacao_only_no_none(self) -> None:
        mock_data = [
            Servidor(
                cpf="***123***",
                nome="Maria Santos",
                tipo_servidor="Civil",
                situacao="Ativo",
                orgao="MEC",
            )
        ]
        with patch(f"{MODULE}.buscar_servidores", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.buscar_servidores(codigo_orgao_lotacao="26000")
        assert "Maria Santos" in result
        assert "26000" in result
        assert "None" not in result

    @pytest.mark.asyncio
    async def test_http_400_vs_403(self) -> None:
        with patch(
            f"{MODULE}.buscar_servidores",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 400 from https://api/...: Parâmetro inválido"),
        ):
            res_400 = await tools.buscar_servidores(cpf=VALID_CPF)
        assert "HTTP 400" in res_400
        assert "Acesso negado" not in res_400

        with patch(
            f"{MODULE}.buscar_servidores",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 403 from https://api/...: Forbidden"),
        ):
            res_403 = await tools.buscar_servidores(cpf=VALID_CPF)
        assert "Acesso negado" in res_403


# ---------------------------------------------------------------------------
# buscar_licitacoes
# ---------------------------------------------------------------------------


class TestBuscarLicitacoes:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            Licitacao(
                numero="PE-001",
                objeto="Compra de PCs",
                modalidade="Pregão",
                situacao="Aberta",
                valor_estimado=500000.0,
                data_abertura="15/03/2024",
                orgao="UFPI",
            )
        ]
        with patch(f"{MODULE}.buscar_licitacoes", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.buscar_licitacoes(codigo_orgao="26246")
        assert "PE-001" in result
        assert "R$ 500.000,00" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_licitacoes", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_licitacoes()
        assert "Nenhuma licitação" in result


# ---------------------------------------------------------------------------
# consultar_bolsa_familia
# ---------------------------------------------------------------------------


class TestConsultarBolsaFamilia:
    @pytest.mark.asyncio
    async def test_no_params(self) -> None:
        result = await tools.consultar_bolsa_familia("202401")
        assert "Informe" in result

    @pytest.mark.asyncio
    async def test_by_municipio(self) -> None:
        mock_data = [
            BolsaFamiliaMunicipio(
                municipio="São Paulo",
                uf="SP",
                quantidade=100000,
                valor=25000000.0,
                data_referencia="202401",
            )
        ]
        with patch(
            f"{MODULE}.consultar_bolsa_familia_municipio",
            new_callable=AsyncMock,
            return_value=mock_data,
        ):
            result = await tools.consultar_bolsa_familia("202401", codigo_ibge="3550308")
        assert "São Paulo" in result
        assert "R$ 25.000.000,00" in result

    @pytest.mark.asyncio
    async def test_by_nis(self) -> None:
        mock_data = [
            BolsaFamiliaSacado(
                nis="12345678901",
                nome="Ana Lima",
                municipio="Teresina",
                uf="PI",
                valor=600.0,
            )
        ]
        with patch(
            f"{MODULE}.consultar_bolsa_familia_nis",
            new_callable=AsyncMock,
            return_value=mock_data,
        ):
            result = await tools.consultar_bolsa_familia("202401", nis="12345678901")
        assert "Ana Lima" in result
        assert "R$ 600,00" in result

    @pytest.mark.asyncio
    async def test_nis_empty(self) -> None:
        with patch(
            f"{MODULE}.consultar_bolsa_familia_nis",
            new_callable=AsyncMock,
            return_value=[],
        ):
            result = await tools.consultar_bolsa_familia("202401", nis="99999999999")
        assert "Nenhum dado" in result


# ---------------------------------------------------------------------------
# buscar_sancoes
# ---------------------------------------------------------------------------


class TestBuscarSancoes:
    @pytest.mark.asyncio
    async def test_formats_results(self) -> None:
        mock_data = [
            Sancao(
                fonte="CEIS",
                tipo="Inidoneidade",
                nome="Empresa Má",
                cpf_cnpj=VALID_CNPJ_FMT,
                orgao="CGU",
                data_inicio="01/01/2023",
                data_fim="01/01/2028",
                fundamentacao="Lei 8666/93",
            )
        ]
        with patch(
            f"{MODULE}.buscar_sancoes_com_falhas",
            new_callable=AsyncMock,
            return_value=(mock_data, {}),
        ):
            result = await tools.buscar_sancoes(VALID_CNPJ)
        assert "Empresa Má" in result
        assert "CEIS" in result
        assert "CGU" in result
        assert "Lei 8666/93" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(
            f"{MODULE}.buscar_sancoes_com_falhas", new_callable=AsyncMock, return_value=([], {})
        ):
            result = await tools.buscar_sancoes(VALID_CNPJ)
        assert "Nenhuma sanção" in result
        assert "falha da fonte" not in result

    @pytest.mark.asyncio
    async def test_rejects_invalid_alphanumeric_cnpj_before_api(self) -> None:
        with patch(f"{MODULE}.buscar_sancoes_com_falhas", new_callable=AsyncMock) as mock:
            result = await tools.buscar_sancoes("12.ABC.345/01DE-36")
        mock.assert_not_called()
        assert "CNPJ inválido" in result

    @pytest.mark.asyncio
    async def test_partial_failure_warns_about_failed_base(self) -> None:
        """Base que falhou não entra no "nenhuma sanção" (#62)."""
        cnep = SANCOES_DATABASES["cnep"]["nome"]
        falhas = {cnep: HttpClientError("HTTP 503 from x: down", status_code=503)}
        with patch(
            f"{MODULE}.buscar_sancoes_com_falhas",
            new_callable=AsyncMock,
            return_value=([], falhas),
        ):
            result = await tools.buscar_sancoes(VALID_CNPJ)
        assert "bases consultadas: CEIS, CEPIM, CEAF" in result
        assert "falha da fonte" in result
        assert cnep in result
        assert "tentar de novo" in result

    @pytest.mark.asyncio
    async def test_partial_failure_with_results_still_warns(self) -> None:
        cnep = SANCOES_DATABASES["cnep"]["nome"]
        falhas = {cnep: HttpClientError("HTTP 403 from x: WAF", status_code=403)}
        with patch(
            f"{MODULE}.buscar_sancoes_com_falhas",
            new_callable=AsyncMock,
            return_value=([Sancao(fonte="CEIS", nome="Empresa Má")], falhas),
        ):
            result = await tools.buscar_sancoes(VALID_CNPJ)
        assert "Empresa Má" in result
        assert "bases não consultadas" in result
        assert cnep in result

    @pytest.mark.asyncio
    async def test_all_bases_fail_is_error_not_empty(self) -> None:
        falhas = {
            db["nome"]: HttpClientError("HTTP 503 from x: down", status_code=503)
            for db in SANCOES_DATABASES.values()
        }
        with patch(
            f"{MODULE}.buscar_sancoes_com_falhas",
            new_callable=AsyncMock,
            return_value=([], falhas),
        ):
            result = await tools.buscar_sancoes(VALID_CNPJ)
        assert "Nenhuma sanção" not in result
        assert "falha da fonte" in result

    @pytest.mark.asyncio
    async def test_rejects_invalid_cnpj_check_digits_before_api(self) -> None:
        with patch(f"{MODULE}.buscar_sancoes_com_falhas", new_callable=AsyncMock) as mock:
            result = await tools.buscar_sancoes(INVALID_CNPJ_CHECK)
        mock.assert_not_called()
        assert "CNPJ inválido" in result

    @pytest.mark.asyncio
    async def test_allows_company_name_string(self) -> None:
        with patch(
            f"{MODULE}.buscar_sancoes_com_falhas", new_callable=AsyncMock, return_value=([], {})
        ) as mock:
            result = await tools.buscar_sancoes("Construtora XYZ")
        mock.assert_awaited_once()
        assert "Nenhuma sanção" in result


# ---------------------------------------------------------------------------
# buscar_emendas
# ---------------------------------------------------------------------------


class TestBuscarEmendas:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            Emenda(
                numero="EMD-001",
                autor="Dep. Fulano",
                tipo="Individual",
                localidade="Teresina",
                valor_empenhado=1000000.0,
                valor_pago=500000.0,
                ano=2024,
            )
        ]
        with patch(f"{MODULE}.buscar_emendas", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.buscar_emendas(ano=2024)
        assert "EMD-001" in result
        assert "Dep. Fulano" in result
        assert "R$ 1.000.000,00" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_emendas", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_emendas()
        assert "Nenhuma emenda" in result


# ---------------------------------------------------------------------------
# consultar_viagens
# ---------------------------------------------------------------------------


class TestConsultarViagens:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            Viagem(
                nome="Pedro Almeida",
                cargo="Analista",
                orgao="MRE",
                destino="Brasília/DF",
                data_inicio="01/03/2024",
                data_fim="05/03/2024",
                valor_passagens=1500.0,
                valor_diarias=2000.0,
            )
        ]
        with patch(f"{MODULE}.consultar_viagens", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.consultar_viagens(VALID_CPF)
        assert "Pedro Almeida" in result
        assert "R$ 2.000,00" in result
        assert "Brasília/DF" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.consultar_viagens", new_callable=AsyncMock, return_value=[]):
            result = await tools.consultar_viagens(VALID_CPF)
        assert "Nenhuma viagem" in result


# ---------------------------------------------------------------------------
# Pagination hints
# ---------------------------------------------------------------------------


def _make_contratos(n: int) -> list[ContratoFornecedor]:
    return [ContratoFornecedor(numero=f"CT-{i}") for i in range(n)]


class TestPaginationHints:
    @pytest.mark.asyncio
    async def test_shows_next_page_hint(self) -> None:
        """When results >= DEFAULT_PAGE_SIZE, hint to load next page."""
        data = _make_contratos(DEFAULT_PAGE_SIZE)
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock, return_value=data):
            result = await tools.buscar_contratos(VALID_CNPJ, pagina=1)
        assert "pagina=2" in result

    @pytest.mark.asyncio
    async def test_no_hint_below_page_size(self) -> None:
        """When results < DEFAULT_PAGE_SIZE on page 1, no hint."""
        data = _make_contratos(3)
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock, return_value=data):
            result = await tools.buscar_contratos(VALID_CNPJ, pagina=1)
        assert "pagina=" not in result
        assert "Última página" not in result

    @pytest.mark.asyncio
    async def test_last_page_hint(self) -> None:
        """When results < DEFAULT_PAGE_SIZE on page > 1, show last page hint."""
        data = _make_contratos(3)
        with patch(f"{MODULE}.buscar_contratos", new_callable=AsyncMock, return_value=data):
            result = await tools.buscar_contratos(VALID_CNPJ, pagina=2)
        assert "Última página" in result

    @pytest.mark.asyncio
    async def test_despesas_hint(self) -> None:
        data = [RecursoRecebido(ano=2024, mes=1, valor=100.0)] * DEFAULT_PAGE_SIZE
        with patch(f"{MODULE}.consultar_despesas", new_callable=AsyncMock, return_value=data):
            result = await tools.consultar_despesas("01/2024", "06/2024")
        assert "pagina=2" in result

    @pytest.mark.asyncio
    async def test_servidores_hint(self) -> None:
        data = [Servidor(nome="Test")] * DEFAULT_PAGE_SIZE
        with patch(f"{MODULE}.buscar_servidores", new_callable=AsyncMock, return_value=data):
            result = await tools.buscar_servidores(cpf=VALID_CPF)
        assert "pagina=2" in result

    @pytest.mark.asyncio
    async def test_licitacoes_hint(self) -> None:
        data = [Licitacao(numero="PE-001")] * DEFAULT_PAGE_SIZE
        with patch(f"{MODULE}.buscar_licitacoes", new_callable=AsyncMock, return_value=data):
            result = await tools.buscar_licitacoes()
        assert "pagina=2" in result

    @pytest.mark.asyncio
    async def test_emendas_hint(self) -> None:
        data = [Emenda(numero="EMD-001")] * DEFAULT_PAGE_SIZE
        with patch(f"{MODULE}.buscar_emendas", new_callable=AsyncMock, return_value=data):
            result = await tools.buscar_emendas()
        assert "pagina=2" in result

    @pytest.mark.asyncio
    async def test_viagens_hint(self) -> None:
        data = [Viagem(nome="Test")] * DEFAULT_PAGE_SIZE
        with patch(f"{MODULE}.consultar_viagens", new_callable=AsyncMock, return_value=data):
            result = await tools.consultar_viagens(VALID_CPF)
        assert "pagina=2" in result


# ---------------------------------------------------------------------------
# buscar_convenios
# ---------------------------------------------------------------------------


class TestBuscarConvenios:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            Convenio(
                numero="CV-001",
                objeto="Construção de escola",
                situacao="Vigente",
                valor_convenio=500000.0,
                valor_liberado=250000.0,
                orgao="MEC",
                convenente="Prefeitura de Teresina",
            )
        ]
        with patch(f"{MODULE}.buscar_convenios", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.buscar_convenios()
        assert "CV-001" in result
        assert "R$ 500.000,00" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_convenios", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_convenios()
        assert "Nenhum convênio" in result


# ---------------------------------------------------------------------------
# buscar_cartoes_pagamento
# ---------------------------------------------------------------------------


class TestBuscarCartoesPagamento:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            CartaoPagamento(
                portador="João Silva",
                orgao="MRE",
                valor=1500.0,
                data="15/03/2024",
                tipo="Suprimento",
                estabelecimento="Hotel Central",
            )
        ]
        with patch(
            f"{MODULE}.buscar_cartoes_pagamento",
            new_callable=AsyncMock,
            return_value=mock_data,
        ):
            result = await tools.buscar_cartoes_pagamento()
        assert "João Silva" in result
        assert "R$ 1.500,00" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_cartoes_pagamento", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_cartoes_pagamento()
        assert "Nenhum pagamento" in result


# ---------------------------------------------------------------------------
# buscar_pep
# ---------------------------------------------------------------------------


class TestBuscarPep:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            PessoaExpostaPoliticamente(
                cpf="***123***",
                nome="Maria Política",
                orgao="Senado Federal",
                funcao="Senadora",
                data_inicio="01/02/2023",
            )
        ]
        with patch(f"{MODULE}.buscar_pep", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.buscar_pep(nome="Maria")
        assert "Maria Política" in result
        assert "Senadora" in result

    @pytest.mark.asyncio
    async def test_no_params(self) -> None:
        result = await tools.buscar_pep()
        assert "Informe CPF ou nome" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_pep", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_pep(nome="Inexistente")
        assert "Nenhuma PEP" in result


# ---------------------------------------------------------------------------
# buscar_acordos_leniencia
# ---------------------------------------------------------------------------


class TestBuscarAcordosLeniencia:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            AcordoLeniencia(
                empresa="Construtora XYZ",
                cnpj="12345678000190",
                orgao="CGU",
                situacao="Vigente",
                data_inicio="01/06/2020",
                valor=10000000.0,
            )
        ]
        with patch(
            f"{MODULE}.buscar_acordos_leniencia",
            new_callable=AsyncMock,
            return_value=mock_data,
        ):
            result = await tools.buscar_acordos_leniencia()
        assert "Construtora XYZ" in result
        assert "R$ 10.000.000,00" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_acordos_leniencia", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_acordos_leniencia()
        assert "Nenhum acordo" in result


# ---------------------------------------------------------------------------
# buscar_notas_fiscais
# ---------------------------------------------------------------------------


class TestBuscarNotasFiscais:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            NotaFiscal(
                numero="NF-001",
                serie="1",
                emitente="Fornecedor ABC",
                cnpj_emitente="99888777000111",
                valor=5000.0,
                data_emissao="10/03/2024",
            )
        ]
        with patch(
            f"{MODULE}.buscar_notas_fiscais", new_callable=AsyncMock, return_value=mock_data
        ):
            result = await tools.buscar_notas_fiscais()
        assert "NF-001" in result
        assert "R$ 5.000,00" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.buscar_notas_fiscais", new_callable=AsyncMock, return_value=[]):
            result = await tools.buscar_notas_fiscais()
        assert "Nenhuma nota fiscal" in result


# ---------------------------------------------------------------------------
# consultar_beneficio_social
# ---------------------------------------------------------------------------


class TestConsultarBeneficioSocial:
    @pytest.mark.asyncio
    async def test_formats_table(self) -> None:
        mock_data = [
            BeneficioSocial(
                tipo="BPC",
                nome_beneficiario="José Lima",
                valor=1412.0,
                mes_referencia="202401",
                municipio="Teresina",
                uf="PI",
            )
        ]
        with patch(
            f"{MODULE}.consultar_beneficio_social",
            new_callable=AsyncMock,
            return_value=mock_data,
        ):
            result = await tools.consultar_beneficio_social(cpf=VALID_CPF)
        assert "BPC" in result
        assert "R$ 1.412,00" in result

    @pytest.mark.asyncio
    async def test_no_params(self) -> None:
        result = await tools.consultar_beneficio_social()
        assert "Informe CPF ou NIS" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(
            f"{MODULE}.consultar_beneficio_social", new_callable=AsyncMock, return_value=[]
        ):
            result = await tools.consultar_beneficio_social(cpf=VALID_CPF)
        assert "Nenhum benefício" in result

    @pytest.mark.asyncio
    async def test_rejects_invalid_cpf_before_api(self) -> None:
        with patch(f"{MODULE}.consultar_beneficio_social", new_callable=AsyncMock) as mock:
            result = await tools.consultar_beneficio_social(cpf=INVALID_CPF_CHECK)
        mock.assert_not_called()
        assert "CPF inválido" in result


# ---------------------------------------------------------------------------
# consultar_cpf
# ---------------------------------------------------------------------------


class TestConsultarCpf:
    @pytest.mark.asyncio
    async def test_formats_results(self) -> None:
        mock_data = [
            PessoaFisicaVinculos(
                cpf="***123***",
                nome="Ana Souza",
                tipo_vinculo="Servidor",
                orgao="INSS",
                nis="12345678901",
                sancoes="Nenhuma",
            )
        ]
        with patch(f"{MODULE}.consultar_cpf", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.consultar_cpf(VALID_CPF_FMT)
        assert "Ana Souza" in result
        assert "Servidor" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.consultar_cpf", new_callable=AsyncMock, return_value=[]):
            result = await tools.consultar_cpf(VALID_CPF)
        assert "Nenhum vínculo" in result

    @pytest.mark.asyncio
    async def test_rejects_invalid_cpf_before_api(self) -> None:
        with patch(f"{MODULE}.consultar_cpf", new_callable=AsyncMock) as mock:
            result = await tools.consultar_cpf(INVALID_CPF_CHECK)
        mock.assert_not_called()
        assert "CPF inválido" in result
        assert "Dígitos verificadores inválidos" in result

    @pytest.mark.asyncio
    async def test_http_400_vs_403(self) -> None:
        with patch(
            f"{MODULE}.consultar_cpf",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 400 from https://api/...: CPF inválido"),
        ):
            res_400 = await tools.consultar_cpf(VALID_CPF)
        assert "HTTP 400" in res_400
        assert "Acesso negado" not in res_400

        with patch(
            f"{MODULE}.consultar_cpf",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 403 from https://api/...: Forbidden"),
        ):
            res_403 = await tools.consultar_cpf(VALID_CPF)
        assert "Acesso negado" in res_403


# ---------------------------------------------------------------------------
# consultar_cnpj
# ---------------------------------------------------------------------------


class TestConsultarCnpj:
    @pytest.mark.asyncio
    async def test_formats_results(self) -> None:
        mock_data = [
            PessoaJuridicaVinculos(
                cnpj=VALID_CNPJ,
                razao_social="Empresa Teste LTDA",
                nome_fantasia="Empresa Teste",
                sancoes="Nenhuma",
                contratos="3 contratos ativos",
                vinculos=["Fornecedor em contratos"],
            )
        ]
        with patch(f"{MODULE}.consultar_cnpj", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.consultar_cnpj(VALID_CNPJ)
        assert "Empresa Teste" in result
        assert "3 contratos" in result

    @pytest.mark.asyncio
    async def test_accepts_formatted_cnpj(self) -> None:
        mock_data = [
            PessoaJuridicaVinculos(
                cnpj=VALID_CNPJ,
                razao_social="CAIXA ECONOMICA FEDERAL",
                contratos="Possui contratações",
            )
        ]
        with patch(
            f"{MODULE}.consultar_cnpj", new_callable=AsyncMock, return_value=mock_data
        ) as mock:
            result = await tools.consultar_cnpj(VALID_CNPJ_FMT)
        mock.assert_awaited_once()
        assert "CAIXA ECONOMICA FEDERAL" in result

    @pytest.mark.asyncio
    async def test_empty(self) -> None:
        with patch(f"{MODULE}.consultar_cnpj", new_callable=AsyncMock, return_value=[]):
            result = await tools.consultar_cnpj(VALID_CNPJ)
        assert "Nenhum vínculo" in result

    @pytest.mark.asyncio
    async def test_rejects_invalid_check_digits_before_api(self) -> None:
        with patch(f"{MODULE}.consultar_cnpj", new_callable=AsyncMock) as mock:
            result = await tools.consultar_cnpj(INVALID_CNPJ_CHECK)
        mock.assert_not_called()
        assert "CNPJ inválido" in result
        assert "Dígitos verificadores inválidos" in result

    @pytest.mark.asyncio
    async def test_http_400_vs_403(self) -> None:
        with patch(
            f"{MODULE}.consultar_cnpj",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 400 from https://api/...: CNPJ inválido"),
        ):
            res_400 = await tools.consultar_cnpj(VALID_CNPJ)
        assert "HTTP 400" in res_400
        assert "Acesso negado" not in res_400

        with patch(
            f"{MODULE}.consultar_cnpj",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 403 from https://api/...: Forbidden"),
        ):
            res_403 = await tools.consultar_cnpj(VALID_CNPJ)
        assert "Acesso negado" in res_403


# ---------------------------------------------------------------------------
# detalhar_contrato
# ---------------------------------------------------------------------------


class TestDetalharContrato:
    @pytest.mark.asyncio
    async def test_formats_detail(self) -> None:
        mock_data = ContratoDetalhe(
            id=123,
            numero="CT-DETAIL",
            objeto="Serviço completo",
            valor_inicial=100000.0,
            valor_final=150000.0,
            data_inicio="01/01/2024",
            data_fim="31/12/2024",
            orgao="MEC",
            fornecedor="Fornecedor Detail",
            modalidade="Pregão",
            situacao="Ativo",
        )
        with patch(f"{MODULE}.detalhar_contrato", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.detalhar_contrato(123)
        assert "CT-DETAIL" in result
        assert "R$ 150.000,00" in result
        assert "Pregão" in result

    @pytest.mark.asyncio
    async def test_not_found(self) -> None:
        with patch(f"{MODULE}.detalhar_contrato", new_callable=AsyncMock, return_value=None):
            result = await tools.detalhar_contrato(999)
        assert "não encontrado" in result

    @pytest.mark.asyncio
    async def test_http_400_vs_401(self) -> None:
        with patch(
            f"{MODULE}.detalhar_contrato",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 400 from https://api/...: ID inválido"),
        ):
            res_400 = await tools.detalhar_contrato(1000)
        assert "HTTP 400" in res_400
        assert "Acesso negado" not in res_400

        with patch(
            f"{MODULE}.detalhar_contrato",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 401 from https://api/...: Unauthorized"),
        ):
            res_401 = await tools.detalhar_contrato(1000)
        assert "Acesso negado" in res_401


# ---------------------------------------------------------------------------
# detalhar_servidor
# ---------------------------------------------------------------------------


class TestDetalharServidor:
    @pytest.mark.asyncio
    async def test_formats_detail(self) -> None:
        mock_data = ServidorDetalhe(
            id=42,
            cpf="***123***",
            nome="Servidor Completo",
            tipo_servidor="Civil",
            situacao="Ativo",
            orgao="INSS",
            cargo="Analista",
            funcao="Coordenador",
            remuneracao_basica=12000.0,
            remuneracao_apos_deducoes=9500.0,
        )
        with patch(f"{MODULE}.detalhar_servidor", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.detalhar_servidor(42)
        assert "Servidor Completo" in result
        assert "R$ 12.000,00" in result
        assert "Coordenador" in result

    @pytest.mark.asyncio
    async def test_not_found(self) -> None:
        with patch(f"{MODULE}.detalhar_servidor", new_callable=AsyncMock, return_value=None):
            result = await tools.detalhar_servidor(999)
        assert "não encontrado" in result

    @pytest.mark.asyncio
    async def test_http_400_error(self) -> None:
        with patch(
            f"{MODULE}.detalhar_servidor",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 400 from https://api/...: ID inválido"),
        ):
            result = await tools.detalhar_servidor(999)
        assert "HTTP 400" in result
        assert "Acesso negado" not in result


# ---------------------------------------------------------------------------
# detalhar_licitacao
# ---------------------------------------------------------------------------


class TestDetalharLicitacao:
    @pytest.mark.asyncio
    async def test_formats_detail(self) -> None:
        mock_data = LicitacaoDetalhe(
            id=55,
            numero="PE-005/2024",
            objeto="Aquisição de equipamentos",
            modalidade="Pregão Eletrônico",
            situacao="Encerrada",
            valor_estimado=250000.0,
            data_abertura="10/02/2024",
            orgao="MEC",
            processo="23000.000123/2024-11",
        )
        with patch(f"{MODULE}.detalhar_licitacao", new_callable=AsyncMock, return_value=mock_data):
            result = await tools.detalhar_licitacao(55)
        assert "PE-005/2024" in result
        assert "Aquisição de equipamentos" in result
        assert "MEC" in result

    @pytest.mark.asyncio
    async def test_not_found(self) -> None:
        with patch(f"{MODULE}.detalhar_licitacao", new_callable=AsyncMock, return_value=None):
            result = await tools.detalhar_licitacao(999)
        assert "não encontrada" in result or "não encontrado" in result

    @pytest.mark.asyncio
    async def test_http_400_vs_403(self) -> None:
        with patch(
            f"{MODULE}.detalhar_licitacao",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 400 from https://api/...: ID inválido"),
        ):
            res_400 = await tools.detalhar_licitacao(999)
        assert "HTTP 400" in res_400
        assert "Acesso negado" not in res_400

        with patch(
            f"{MODULE}.detalhar_licitacao",
            new_callable=AsyncMock,
            side_effect=HttpClientError("HTTP 403 from https://api/...: Forbidden"),
        ):
            res_403 = await tools.detalhar_licitacao(999)
        assert "Acesso negado" in res_403
