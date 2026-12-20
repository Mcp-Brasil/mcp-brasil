"""HTTP client for the PNCP API.

Endpoints (verified against OpenAPI spec at /v3/api-docs):
    - /contratacoes/publicacao  → buscar_contratacoes (requires dates + modalidade)
    - /contratos                → buscar_contratos (requires dates)
    - /atas                     → buscar_atas (requires dates)
    - /api/pncp/v1/orgaos/{cnpj} → consultar_orgao

A API de consulta não tem endpoint de fornecedores (o antigo /fornecedores
não existe na OpenAPI e devolve HTML ou conexão resetada). Dados cadastrais de
fornecedor ficam em compras_dadosabertos_consultar_fornecedor.

IMPORTANT: The PNCP API has NO text search parameter (`q`).
All text filtering is done client-side after fetching results.
Date format for all endpoints: YYYYMMDD.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from mcp_brasil._shared.http_client import http_get
from mcp_brasil.exceptions import HttpClientError

from .constants import (
    ATAS_ATUALIZACAO_URL,
    ATAS_URL,
    CONTRATACAO_DETALHE_URL,
    CONTRATACOES_ATUALIZACAO_URL,
    CONTRATACOES_PROPOSTA_URL,
    CONTRATACOES_URL,
    CONTRATOS_ATUALIZACAO_URL,
    CONTRATOS_URL,
    INSTRUMENTOS_COBRANCA_URL,
    MAX_DATE_RANGE_DAYS,
    ORGAOS_URL,
    PCA_CONSULTA_URL,
    PCA_URL,
)
from .schemas import (
    AtaRegistroPreco,
    AtaResultado,
    Contratacao,
    ContratacaoResultado,
    Contrato,
    ContratoResultado,
    InstrumentoCobranca,
    InstrumentoCobrancaResultado,
    ItemPca,
    OrgaoContratante,
    OrgaoResultado,
    Pca,
    PcaResultado,
)

_DATE_RE = re.compile(r"^\d{8}$")

_ESFERA_MAP: dict[str, str] = {"F": "Federal", "E": "Estadual", "M": "Municipal", "D": "Distrital"}
_PODER_MAP: dict[str, str] = {"E": "Executivo", "L": "Legislativo", "J": "Judiciário"}


async def _get(
    url: str,
    params: dict[str, str] | None = None,
    *,
    max_retries: int | None = None,
) -> dict[str, Any]:
    """GET no PNCP: falha da fonte vira erro claro, 204 vira resposta vazia.

    O PNCP responde 204 sem corpo quando não há registros; isso é ausência de
    resultado, não falha. Qualquer outro erro (5xx, timeout, conexão) sobe como
    HttpClientError com o status preservado, para o usuário não confundir falha
    da fonte com "nenhum resultado".
    """
    try:
        data = await http_get(url, params=params, max_retries=max_retries)
    except HttpClientError as exc:
        caminho = url.split("pncp.gov.br", 1)[-1]
        raise HttpClientError(
            f"PNCP ({caminho}) indisponível: {exc or type(exc).__name__}. "
            "Isso é falha da fonte, não ausência de resultados.",
            status_code=exc.status_code,
        ) from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise HttpClientError(f"PNCP ({url}) devolveu resposta inesperada: {str(data)[:200]}")
    return data


def normalizar_data(data: str) -> str:
    """Normalize a date string to YYYYMMDD format.

    Accepts: YYYYMMDD, YYYY-MM-DD, DD/MM/YYYY.
    Raises ValueError for invalid formats.
    """
    cleaned = data.strip()

    # Already YYYYMMDD
    if _DATE_RE.match(cleaned):
        datetime.strptime(cleaned, "%Y%m%d")  # validate
        return cleaned

    # YYYY-MM-DD
    if len(cleaned) == 10 and cleaned[4] == "-":
        dt = datetime.strptime(cleaned, "%Y-%m-%d")
        return dt.strftime("%Y%m%d")

    # DD/MM/YYYY
    if len(cleaned) == 10 and cleaned[2] == "/":
        dt = datetime.strptime(cleaned, "%d/%m/%Y")
        return dt.strftime("%Y%m%d")

    msg = f"Formato de data inválido: '{data}'. Use YYYYMMDD, YYYY-MM-DD ou DD/MM/YYYY."
    raise ValueError(msg)


def validar_periodo(data_inicial: str, data_final: str) -> None:
    """Validate that the date range does not exceed MAX_DATE_RANGE_DAYS."""
    dt_ini = datetime.strptime(data_inicial, "%Y%m%d")
    dt_fim = datetime.strptime(data_final, "%Y%m%d")
    if dt_fim < dt_ini:
        msg = f"data_final ({data_final}) é anterior a data_inicial ({data_inicial})."
        raise ValueError(msg)
    diff = (dt_fim - dt_ini).days
    if diff > MAX_DATE_RANGE_DAYS:
        msg = (
            f"Período de {diff} dias excede o máximo de {MAX_DATE_RANGE_DAYS} dias. "
            f"Reduza o intervalo entre data_inicial e data_final."
        )
        raise ValueError(msg)


def _default_data_inicial() -> str:
    """Return 30 days ago in YYYYMMDD format (sensible default)."""
    return (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")


def _default_data_final() -> str:
    """Return today in YYYYMMDD format."""
    return datetime.now().strftime("%Y%m%d")


# A API não tem busca textual: com "texto", cada página pedida traz o máximo
# que todos os endpoints aceitam, para o filtro local examinar mais registros.
_TAMANHO_FILTRO_TEXTO = 50


def _filtrar_por_texto(items: list[dict[str, Any]], texto: str | None) -> list[dict[str, Any]]:
    """Filter API results client-side by text match on relevant fields."""
    if not texto:
        return items
    termo = texto.lower()
    filtered = []
    for item in items:
        searchable = " ".join(
            str(v).lower()
            for v in [
                item.get("objetoCompra"),
                item.get("objetoContrato"),
                item.get("objetoAta"),
                item.get("objetoContratacao"),
                (item.get("orgaoEntidade") or {}).get("razaoSocial"),
                item.get("nomeOrgao"),
                (item.get("fornecedor") or {}).get("razaoSocial"),
                (item.get("fornecedor") or {}).get("nomeRazaoSocial"),
                item.get("nomeRazaoSocialFornecedor"),
            ]
            if v
        )
        if termo in searchable:
            filtered.append(item)
    return filtered


def _link_edital(cnpj: str | None, item: dict[str, Any]) -> str | None:
    """Link do edital no portal do PNCP (a API atual não devolve linkPncp)."""
    ano, seq = item.get("anoCompra"), item.get("sequencialCompra")
    if cnpj and ano and seq:
        return f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}"
    return None


def _parse_contratacao(item: dict[str, Any]) -> Contratacao:
    """Parse a raw API response item into a Contratacao model."""
    orgao = item.get("orgaoEntidade", {}) or {}
    unidade = item.get("unidadeOrgao", {}) or {}
    return Contratacao(
        orgao_cnpj=orgao.get("cnpj"),
        orgao_nome=orgao.get("razaoSocial"),
        ano=item.get("anoCompra"),
        numero_sequencial=item.get("sequencialCompra"),
        numero_controle_pncp=item.get("numeroControlePNCP"),
        objeto=item.get("objetoCompra"),
        modalidade_id=item.get("modalidadeId"),
        modalidade_nome=item.get("modalidadeNome"),
        situacao_id=item.get("situacaoCompraId"),
        situacao_nome=item.get("situacaoCompraNome"),
        valor_estimado=item.get("valorTotalEstimado"),
        valor_homologado=item.get("valorTotalHomologado"),
        data_publicacao=item.get("dataPublicacaoPncp"),
        data_abertura=item.get("dataAberturaProposta"),
        uf=unidade.get("ufSigla") or orgao.get("ufSigla"),
        municipio=unidade.get("municipioNome") or orgao.get("municipioNome"),
        esfera=orgao.get("esferaNome") or _ESFERA_MAP.get(orgao.get("esferaId") or ""),
        link_pncp=item.get("linkPncp") or _link_edital(orgao.get("cnpj"), item),
    )


def _parse_contrato(item: dict[str, Any]) -> Contrato:
    """Parse a raw API response item into a Contrato model."""
    orgao = item.get("orgaoEntidade", {}) or {}
    fornecedor = item.get("fornecedor", {}) or {}
    return Contrato(
        orgao_cnpj=orgao.get("cnpj"),
        orgao_nome=orgao.get("razaoSocial"),
        numero_contrato=item.get("numeroContratoEmpenho"),
        objeto=item.get("objetoContrato"),
        # A API atual devolve o fornecedor achatado (niFornecedor /
        # nomeRazaoSocialFornecedor); o objeto "fornecedor" fica como fallback.
        fornecedor_cnpj=(
            item.get("niFornecedor") or fornecedor.get("cnpj") or fornecedor.get("cpfCnpj")
        ),
        fornecedor_nome=(
            item.get("nomeRazaoSocialFornecedor")
            or fornecedor.get("razaoSocial")
            or fornecedor.get("nomeRazaoSocial")
        ),
        valor_inicial=item.get("valorInicial"),
        valor_final=item.get("valorFinal"),
        vigencia_inicio=item.get("dataVigenciaInicio"),
        vigencia_fim=item.get("dataVigenciaFim"),
        data_publicacao=item.get("dataPublicacaoPncp"),
        situacao=item.get("nomeStatus"),
    )


def _parse_ata(item: dict[str, Any]) -> AtaRegistroPreco:
    """Parse a raw API response item into an AtaRegistroPreco model.

    A API atual de /atas e /atas/atualizacao devolve o órgão achatado
    (cnpjOrgao / nomeOrgao), sem fornecedor nem valor, e indica cancelamento
    pelo booleano "cancelado". O formato antigo (orgaoEntidade, fornecedor)
    fica como fallback.
    """
    orgao = item.get("orgaoEntidade", {}) or {}
    fornecedor = item.get("fornecedor", {}) or {}
    cancelado = item.get("cancelado")
    situacao = item.get("nomeStatus")
    if situacao is None and cancelado is not None:
        situacao = "Cancelada" if cancelado else "Ativa"
    return AtaRegistroPreco(
        orgao_cnpj=item.get("cnpjOrgao") or orgao.get("cnpj"),
        orgao_nome=item.get("nomeOrgao") or orgao.get("razaoSocial"),
        numero_ata=item.get("numeroAtaRegistroPreco") or item.get("numeroAta"),
        objeto=(
            item.get("objetoContratacao") or item.get("objetoAta") or item.get("objetoContrato")
        ),
        fornecedor_cnpj=fornecedor.get("cnpj") or fornecedor.get("cpfCnpj"),
        fornecedor_nome=fornecedor.get("razaoSocial") or fornecedor.get("nomeRazaoSocial"),
        valor_total=item.get("valorTotal") or item.get("valorInicial"),
        vigencia_inicio=item.get("vigenciaInicio") or item.get("dataVigenciaInicio"),
        vigencia_fim=item.get("vigenciaFim") or item.get("dataVigenciaFim"),
        situacao=situacao,
    )


async def buscar_contratacoes(
    data_inicial: str,
    data_final: str,
    modalidade: int,
    *,
    texto: str | None = None,
    uf: str | None = None,
    cnpj_orgao: str | None = None,
    modo_disputa: int | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> ContratacaoResultado:
    """Search published procurement processes.

    Required by the API: dataInicial, dataFinal, codigoModalidadeContratacao.
    Text filtering is done client-side (API has no text search).
    """
    data_ini = normalizar_data(data_inicial)
    data_fim = normalizar_data(data_final)
    validar_periodo(data_ini, data_fim)

    params: dict[str, str] = {
        "dataInicial": data_ini,
        "dataFinal": data_fim,
        "codigoModalidadeContratacao": str(modalidade),
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, _TAMANHO_FILTRO_TEXTO if texto else 10), 50)),
    }
    if uf:
        params["uf"] = uf
    if cnpj_orgao:
        params["cnpj"] = cnpj_orgao
    if modo_disputa:
        params["codigoModoDisputa"] = str(modo_disputa)

    data = await _get(CONTRATACOES_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []

    # Client-side text filtering
    examinados = len(items)
    items = _filtrar_por_texto(items, texto)

    contratacoes = [_parse_contratacao(item) for item in items]
    return ContratacaoResultado(
        total=len(contratacoes) if texto else data.get("totalRegistros", len(contratacoes)),
        examinados=examinados,
        total_fonte=data.get("totalRegistros", examinados),
        contratacoes=contratacoes,
    )


async def buscar_contratos(
    data_inicial: str,
    data_final: str,
    *,
    texto: str | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> ContratoResultado:
    """Search public contracts.

    Required by the API: dataInicial, dataFinal.
    Text filtering is done client-side (API has no text search).
    """
    data_ini = normalizar_data(data_inicial)
    data_fim = normalizar_data(data_final)
    validar_periodo(data_ini, data_fim)

    params: dict[str, str] = {
        "dataInicial": data_ini,
        "dataFinal": data_fim,
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, _TAMANHO_FILTRO_TEXTO if texto else 10), 500)),
    }
    if cnpj_orgao:
        params["cnpjOrgao"] = cnpj_orgao

    data = await _get(CONTRATOS_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []

    # Client-side text filtering
    examinados = len(items)
    items = _filtrar_por_texto(items, texto)

    contratos = [_parse_contrato(item) for item in items]
    return ContratoResultado(
        total=len(contratos) if texto else data.get("totalRegistros", len(contratos)),
        examinados=examinados,
        total_fonte=data.get("totalRegistros", examinados),
        contratos=contratos,
    )


async def buscar_atas(
    data_inicial: str,
    data_final: str,
    *,
    texto: str | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> AtaResultado:
    """Search price record minutes (atas de registro de preço).

    Required by the API: dataInicial, dataFinal.
    Filters by validity period (vigência), not publication date.
    Text filtering is done client-side (API has no text search).
    """
    data_ini = normalizar_data(data_inicial)
    data_fim = normalizar_data(data_final)
    validar_periodo(data_ini, data_fim)

    params: dict[str, str] = {
        "dataInicial": data_ini,
        "dataFinal": data_fim,
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, _TAMANHO_FILTRO_TEXTO if texto else 10), 500)),
    }
    if cnpj_orgao:
        params["cnpj"] = cnpj_orgao

    data = await _get(ATAS_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []

    # Client-side text filtering
    examinados = len(items)
    items = _filtrar_por_texto(items, texto)

    atas = [_parse_ata(item) for item in items]
    return AtaResultado(
        total=len(atas) if texto else data.get("totalRegistros", len(atas)),
        examinados=examinados,
        total_fonte=data.get("totalRegistros", examinados),
        atas=atas,
    )


def _parse_orgao(item: dict[str, Any]) -> OrgaoContratante:
    """Parse a raw API response item into an OrgaoContratante model."""
    esfera_id = item.get("esferaId") or ""
    poder_id = item.get("poderId") or ""
    return OrgaoContratante(
        cnpj=item.get("cnpj"),
        razao_social=item.get("razaoSocial"),
        esfera=item.get("esferaNome") or _ESFERA_MAP.get(esfera_id, esfera_id),
        poder=item.get("poderNome") or _PODER_MAP.get(poder_id, poder_id),
        uf=item.get("ufSigla") or item.get("ufNome"),
        municipio=item.get("municipioNome"),
    )


async def consultar_orgao(cnpj: str) -> OrgaoResultado:
    """Fetch a contracting body by CNPJ.

    The PNCP API only supports lookup by exact CNPJ at /api/pncp/v1/orgaos/{cnpj}.
    Text search is not available in the API. 404 ("Ente não cadastrado") e
    400 ("CNPJ inválido") viram resultado vazio; outras falhas sobem como erro.
    """
    url = f"{ORGAOS_URL}/{cnpj}"
    try:
        data = await _get(url)
    except HttpClientError as exc:
        if exc.status_code in (400, 404):
            return OrgaoResultado(total=0, orgaos=[])
        raise
    if data.get("cnpj"):
        orgao = _parse_orgao(data)
        return OrgaoResultado(total=1, orgaos=[orgao])
    return OrgaoResultado(total=0, orgaos=[])


async def buscar_contratacoes_abertas(
    data_final: str,
    *,
    texto: str | None = None,
    modalidade: int | None = None,
    uf: str | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> ContratacaoResultado:
    """Search procurement processes with open proposal submission.

    API: GET /v1/contratacoes/proposta
    Required: dataFinal, pagina.
    """
    data_fim = normalizar_data(data_final)
    params: dict[str, str] = {
        "dataFinal": data_fim,
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, _TAMANHO_FILTRO_TEXTO if texto else 10), 50)),
    }
    if modalidade:
        params["codigoModalidadeContratacao"] = str(modalidade)
    if uf:
        params["uf"] = uf
    if cnpj_orgao:
        params["cnpj"] = cnpj_orgao

    data = await _get(CONTRATACOES_PROPOSTA_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []
    examinados = len(items)
    items = _filtrar_por_texto(items, texto)
    contratacoes = [_parse_contratacao(item) for item in items]
    return ContratacaoResultado(
        total=len(contratacoes) if texto else data.get("totalRegistros", len(contratacoes)),
        examinados=examinados,
        total_fonte=data.get("totalRegistros", examinados),
        contratacoes=contratacoes,
    )


async def buscar_contratacoes_atualizadas(
    data_inicial: str,
    data_final: str,
    modalidade: int,
    *,
    texto: str | None = None,
    uf: str | None = None,
    cnpj_orgao: str | None = None,
    modo_disputa: int | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> ContratacaoResultado:
    """Search procurement processes by global update date.

    API: GET /v1/contratacoes/atualizacao
    Required: dataInicial, dataFinal, codigoModalidadeContratacao, pagina.
    """
    data_ini = normalizar_data(data_inicial)
    data_fim = normalizar_data(data_final)
    validar_periodo(data_ini, data_fim)

    params: dict[str, str] = {
        "dataInicial": data_ini,
        "dataFinal": data_fim,
        "codigoModalidadeContratacao": str(modalidade),
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, _TAMANHO_FILTRO_TEXTO if texto else 10), 50)),
    }
    if uf:
        params["uf"] = uf
    if cnpj_orgao:
        params["cnpj"] = cnpj_orgao
    if modo_disputa:
        params["codigoModoDisputa"] = str(modo_disputa)

    data = await _get(CONTRATACOES_ATUALIZACAO_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []
    examinados = len(items)
    items = _filtrar_por_texto(items, texto)
    contratacoes = [_parse_contratacao(item) for item in items]
    return ContratacaoResultado(
        total=len(contratacoes) if texto else data.get("totalRegistros", len(contratacoes)),
        examinados=examinados,
        total_fonte=data.get("totalRegistros", examinados),
        contratacoes=contratacoes,
    )


async def buscar_contratos_atualizados(
    data_inicial: str,
    data_final: str,
    *,
    texto: str | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> ContratoResultado:
    """Search contracts by global update date.

    API: GET /v1/contratos/atualizacao
    Required: dataInicial, dataFinal, pagina.
    """
    data_ini = normalizar_data(data_inicial)
    data_fim = normalizar_data(data_final)
    validar_periodo(data_ini, data_fim)

    params: dict[str, str] = {
        "dataInicial": data_ini,
        "dataFinal": data_fim,
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, _TAMANHO_FILTRO_TEXTO if texto else 10), 500)),
    }
    if cnpj_orgao:
        params["cnpjOrgao"] = cnpj_orgao

    data = await _get(CONTRATOS_ATUALIZACAO_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []
    examinados = len(items)
    items = _filtrar_por_texto(items, texto)
    contratos = [_parse_contrato(item) for item in items]
    return ContratoResultado(
        total=len(contratos) if texto else data.get("totalRegistros", len(contratos)),
        examinados=examinados,
        total_fonte=data.get("totalRegistros", examinados),
        contratos=contratos,
    )


async def buscar_atas_atualizadas(
    data_inicial: str,
    data_final: str,
    *,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> AtaResultado:
    """Search price record minutes by global update date.

    API: GET /v1/atas/atualizacao
    Required: dataInicial, dataFinal, pagina.
    """
    data_ini = normalizar_data(data_inicial)
    data_fim = normalizar_data(data_final)
    validar_periodo(data_ini, data_fim)

    params: dict[str, str] = {
        "dataInicial": data_ini,
        "dataFinal": data_fim,
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, 10), 500)),
    }
    if cnpj_orgao:
        params["cnpj"] = cnpj_orgao

    data = await _get(ATAS_ATUALIZACAO_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []

    atas = [_parse_ata(item) for item in items]
    return AtaResultado(
        total=data.get("totalRegistros", len(atas)),
        atas=atas,
    )


async def consultar_contratacao_detalhe(
    cnpj: str,
    ano: int,
    sequencial: int,
) -> Contratacao | None:
    """Fetch a specific procurement process detail.

    API: GET /api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}
    (a rota antiga em /api/pncp/v1 devolve 301). Retorna None no 404.
    """
    url = f"{CONTRATACAO_DETALHE_URL}/{cnpj}/compras/{ano}/{sequencial}"
    try:
        data = await _get(url)
    except HttpClientError as exc:
        if exc.status_code == 404:
            return None
        raise
    if not data:
        return None
    return _parse_contratacao(data)


def _parse_item_pca(item: dict[str, Any]) -> ItemPca:
    """Parse a PCA item from API response."""
    return ItemPca(
        numero_item=item.get("numeroItem"),
        descricao=item.get("descricaoItem"),
        quantidade_estimada=item.get("quantidadeEstimada"),
        valor_unitario=item.get("valorUnitario"),
        valor_total=item.get("valorTotal"),
        unidade_fornecimento=item.get("unidadeFornecimento"),
        categoria=item.get("categoriaItemPcaNome") or item.get("nomeClassificacaoCatalogo"),
        data_desejada=item.get("dataDesejada"),
    )


def _parse_pca(item: dict[str, Any]) -> Pca:
    """Parse a PCA from API response."""
    raw_itens = item.get("itens", [])
    return Pca(
        orgao_cnpj=item.get("orgaoEntidadeCnpj"),
        orgao_nome=item.get("orgaoEntidadeRazaoSocial"),
        ano=item.get("anoPca"),
        unidade_nome=item.get("nomeUnidade"),
        id_pca=item.get("idPcaPncp"),
        data_publicacao=item.get("dataPublicacaoPNCP"),
        itens=[_parse_item_pca(i) for i in raw_itens] if isinstance(raw_itens, list) else [],
    )


async def buscar_pca(
    ano: int,
    codigo_classificacao: str = "0",
    *,
    pagina: int = 1,
    tamanho: int = 10,
) -> PcaResultado:
    """Search Annual Procurement Plans (PCA) by year.

    API: GET /v1/pca/
    Required: anoPca, codigoClassificacaoSuperior, pagina.
    """
    params: dict[str, str] = {
        "anoPca": str(ano),
        "codigoClassificacaoSuperior": codigo_classificacao,
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, 10), 500)),
    }
    data = await _get(PCA_CONSULTA_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []
    pcas = [_parse_pca(item) for item in items]
    return PcaResultado(
        total=data.get("totalRegistros", len(pcas)),
        pcas=pcas,
    )


async def buscar_pca_atualizacao(
    data_inicio: str,
    data_fim: str,
    *,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> PcaResultado:
    """Search PCA by global update date.

    API: GET /v1/pca/atualizacao
    Required: dataInicio, dataFim, pagina.
    """
    dt_ini = normalizar_data(data_inicio)
    dt_fim = normalizar_data(data_fim)
    validar_periodo(dt_ini, dt_fim)

    params: dict[str, str] = {
        "dataInicio": dt_ini,
        "dataFim": dt_fim,
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, 10), 500)),
    }
    if cnpj_orgao:
        params["cnpj"] = cnpj_orgao

    # /pca/atualizacao costuma responder 500 só depois de ~50 s; sem retry
    # para não prender o usuário por minutos numa falha da fonte.
    data = await _get(f"{PCA_URL}/atualizacao", params=params, max_retries=0)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []
    pcas = [_parse_pca(item) for item in items]
    return PcaResultado(
        total=data.get("totalRegistros", len(pcas)),
        pcas=pcas,
    )


async def buscar_pca_usuario(
    ano: int,
    id_usuario: int,
    *,
    cnpj_orgao: str | None = None,
    codigo_classificacao: str | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> PcaResultado:
    """Search PCA items by year and user ID.

    API: GET /v1/pca/usuario
    Required: anoPca, idUsuario, pagina.
    """
    params: dict[str, str] = {
        "anoPca": str(ano),
        "idUsuario": str(id_usuario),
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, 10), 500)),
    }
    if cnpj_orgao:
        params["cnpj"] = cnpj_orgao
    if codigo_classificacao:
        params["codigoClassificacaoSuperior"] = codigo_classificacao

    # /pca/usuario costuma responder 500 só depois de ~50 s; sem retry
    # para não prender o usuário por minutos numa falha da fonte.
    data = await _get(f"{PCA_URL}/usuario", params=params, max_retries=0)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []
    pcas = [_parse_pca(item) for item in items]
    return PcaResultado(
        total=data.get("totalRegistros", len(pcas)),
        pcas=pcas,
    )


def _parse_instrumento_cobranca(item: dict[str, Any]) -> InstrumentoCobranca:
    """Parse an instrument of billing from API response."""
    contrato = item.get("recuperarContratoDTO", {}) or {}
    tipo = item.get("tipoInstrumentoCobranca", {}) or {}
    nfe = item.get("notaFiscalEletronica", {}) or {}
    return InstrumentoCobranca(
        cnpj_orgao=item.get("cnpj"),
        ano_contrato=contrato.get("anoContrato"),
        numero_instrumento=item.get("numeroInstrumentoCobranca"),
        tipo_nome=tipo.get("nome"),
        data_emissao=item.get("dataEmissaoDocumento"),
        objeto_contrato=contrato.get("objetoContrato"),
        fornecedor_nome=nfe.get("nomeEmitente") or contrato.get("nomeRazaoSocialFornecedor"),
        fornecedor_cnpj=nfe.get("niEmitente") or contrato.get("niFornecedor"),
        valor_nf=nfe.get("valorNotaFiscal"),
        chave_nfe=item.get("chaveNFe"),
    )


async def buscar_instrumentos_cobranca(
    data_inicial: str,
    data_final: str,
    *,
    tipo: int | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
    tamanho: int = 10,
) -> InstrumentoCobrancaResultado:
    """Search billing instruments (invoices) by inclusion date.

    API: GET /v1/instrumentoscobranca/inclusao
    Required: dataInicial, dataFinal, pagina.
    """
    data_ini = normalizar_data(data_inicial)
    data_fim = normalizar_data(data_final)
    validar_periodo(data_ini, data_fim)

    params: dict[str, str] = {
        "dataInicial": data_ini,
        "dataFinal": data_fim,
        "pagina": str(pagina),
        "tamanhoPagina": str(min(max(tamanho, 10), 100)),
    }
    if tipo:
        params["tipoInstrumentoCobranca"] = str(tipo)
    if cnpj_orgao:
        params["cnpjOrgao"] = cnpj_orgao

    data = await _get(INSTRUMENTOS_COBRANCA_URL, params=params)
    items = data.get("data", data.get("resultado", []))
    if not isinstance(items, list):
        items = []
    instrumentos = [_parse_instrumento_cobranca(item) for item in items]
    return InstrumentoCobrancaResultado(
        total=data.get("totalRegistros", len(instrumentos)),
        instrumentos=instrumentos,
    )
